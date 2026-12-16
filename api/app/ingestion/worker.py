"""Local worker: indexes uploaded PDFs, then extracts their deadlines.

Two kinds of SQS message arrive: S3 upload events (index the PDF, then run the one
automatic extraction) and {"type": "extract"} jobs queued by a manual re-run.

On AWS, S3 invokes the ingestion Lambda directly (lambda_handler.py). Locally and on
Kubernetes there's no Lambda, so LocalStack S3 sends the same events to an SQS queue and
this process long-polls it. Both paths call process_event(), so behaviour is identical.

Run with: uv run python -m app.ingestion.worker   (make dev starts it for you)
"""

import json
import logging
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from mypy_boto3_s3 import S3Client
from mypy_boto3_sqs import SQSClient

from app.ai_fakes import FakeExtractor
from app.anthropic_client import AnthropicNotConfigured
from app.aws import s3_client, sqs_client
from app.config import get_settings
from app.embeddings import Embedder, get_embedder
from app.extraction.agent import ExtractionModel, build_claude_extraction_model
from app.extraction.queue import parse_job
from app.extraction.service import run_extraction
from app.ingestion.events import document_ids_from_event
from app.ingestion.pipeline import ingest_document

logger = logging.getLogger("syllabi.ingestion")


def process_event(
    event: Mapping[str, Any],
    *,
    s3: S3Client,
    bucket: str,
    embedder: Embedder,
    extractor: ExtractionModel | None = None,
) -> None:
    """Handle one message. `extractor=None` skips extraction (e.g. no Claude key in dev)."""
    if event.get("type") == "extract":
        job = parse_job(event)
        if job is None:
            logger.warning("ignored malformed extract message")
            return
        if extractor is not None:
            run_extraction(
                job.user_id, job.document_id, model=extractor, automatic=False, term=job.term
            )
        return
    for user_id, document_id in document_ids_from_event(event):
        ingest_document(user_id, document_id, s3=s3, bucket=bucket, embedder=embedder)
        if extractor is not None:
            # The one automatic run; a no-op unless the document just became Ready.
            run_extraction(user_id, document_id, model=extractor, automatic=True)


def poll_once(
    sqs: SQSClient,
    queue_url: str,
    handle: Callable[[dict[str, Any]], None],
    wait_seconds: int = 20,
) -> int:
    """Receive up to 10 messages and handle each one. Returns how many were received.

    Long polling (wait_seconds) means an idle worker makes one request per 20 seconds
    instead of spinning. A message is deleted only after it was handled; if handling
    crashes, SQS redelivers it after the visibility timeout.
    """
    response = sqs.receive_message(
        QueueUrl=queue_url, MaxNumberOfMessages=10, WaitTimeSeconds=wait_seconds
    )
    messages = response.get("Messages", [])
    for message in messages:
        handle(json.loads(message["Body"]))
        sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=message["ReceiptHandle"])
    return len(messages)


# Kubernetes' probes check this file's age (deploy/helm/syllabi/templates/worker.yaml) with
# a one-line `python -c`, so a probe never imports the app. Long polls return at least every
# 20 s, so a file older than a few minutes means the loop is stuck, not just idle.
HEARTBEAT_PATH = Path("/tmp/syllabi-worker-heartbeat")  # noqa: S108  (a liveness marker, no data)


def beat(path: Path) -> None:
    path.touch()  # O(1): updates the file's modified time


def run_forever(
    poll: Callable[[], object],
    *,
    heartbeat: Path = HEARTBEAT_PATH,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Poll forever. A failed poll is logged and retried; either way the heartbeat moves,
    because the probe asks "is the loop running?", not "is SQS healthy?"."""
    beat(heartbeat)  # connected to the queue: ready (the readiness probe sees the file)
    while True:
        try:
            poll()
        except Exception:
            logger.exception("worker loop error; retrying shortly")
            sleep(2)
        beat(heartbeat)


def wait_for_queue(
    sqs: SQSClient,
    name: str,
    *,
    attempts: int = 60,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """The queue's URL, retrying while SQS (LocalStack in a cluster) is still starting.

    At most `attempts` tries, 2 s apart (2 minutes by default); then the last error is
    raised and the container restarts, which Kubernetes reports as a crash to look at.
    """
    for attempt in range(1, attempts + 1):
        try:
            return sqs.get_queue_url(QueueName=name)["QueueUrl"]
        except (BotoCoreError, ClientError) as exc:
            if attempt == attempts:
                raise
            logger.info("queue not reachable yet (%s); retrying", type(exc).__name__)
            sleep(2)
    raise AssertionError("unreachable")  # the loop always returns or raises


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = get_settings()
    sqs, s3, embedder = sqs_client(), s3_client(), get_embedder()
    extractor: ExtractionModel | None
    try:
        extractor = (
            FakeExtractor() if settings.ai_backend == "fake" else build_claude_extraction_model()
        )
    except AnthropicNotConfigured:
        extractor = None
        logger.warning("ANTHROPIC_API_KEY is not set: deadlines will not be extracted")
    queue_url = wait_for_queue(sqs, settings.ingest_queue_name)

    def handle(event: dict[str, Any]) -> None:
        process_event(
            event, s3=s3, bucket=settings.s3_bucket, embedder=embedder, extractor=extractor
        )

    logger.info("ingestion worker listening on %s", settings.ingest_queue_name)
    run_forever(lambda: poll_once(sqs, queue_url, handle))


if __name__ == "__main__":
    main()
