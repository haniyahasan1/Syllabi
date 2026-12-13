"""Local ingestion worker: reads S3 upload events from SQS and indexes the PDFs.

On AWS, S3 invokes the ingestion Lambda directly (lambda_handler.py). Locally and on
Kubernetes there's no Lambda, so LocalStack S3 sends the same events to an SQS queue and
this process long-polls it. Both paths call process_event(), so behaviour is identical.

Run with: uv run python -m app.ingestion.worker   (make dev starts it for you)
"""

import json
import logging
import time
from collections.abc import Callable, Mapping
from typing import Any

from mypy_boto3_s3 import S3Client
from mypy_boto3_sqs import SQSClient

from app.aws import s3_client, sqs_client
from app.config import get_settings
from app.embeddings import Embedder, get_embedder
from app.ingestion.events import document_ids_from_event
from app.ingestion.pipeline import ingest_document

logger = logging.getLogger("syllabi.ingestion")


def process_event(
    event: Mapping[str, Any], *, s3: S3Client, bucket: str, embedder: Embedder
) -> None:
    for user_id, document_id in document_ids_from_event(event):
        ingest_document(user_id, document_id, s3=s3, bucket=bucket, embedder=embedder)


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


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = get_settings()
    sqs, s3, embedder = sqs_client(), s3_client(), get_embedder()
    queue_url = sqs.get_queue_url(QueueName=settings.ingest_queue_name)["QueueUrl"]

    def handle(event: dict[str, Any]) -> None:
        process_event(event, s3=s3, bucket=settings.s3_bucket, embedder=embedder)

    logger.info("ingestion worker listening on %s", settings.ingest_queue_name)
    while True:
        try:
            poll_once(sqs, queue_url, handle)
        except Exception:
            logger.exception("worker loop error; retrying shortly")
            time.sleep(2)


if __name__ == "__main__":
    main()
