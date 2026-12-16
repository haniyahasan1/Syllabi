"""AWS Lambda entry point for the worker: S3 upload events and queued extraction jobs.

Two triggers invoke this one function:
- S3 calls it directly when a PDF is uploaded (the event is handled as a whole; if it
  raises, Lambda retries the asynchronous invocation).
- SQS delivers {"type": "extract"} jobs queued by a manual re-run. Each record is handled
  on its own, and only the ones that crashed are reported back, so SQS retries just those
  (then moves them to the dead-letter queue) instead of re-running the whole batch.

Both paths call process_event(), exactly like the local worker in worker.py.
"""

from app.aws_secrets import load_secrets_into_env

load_secrets_into_env()

import json  # noqa: E402
import logging  # noqa: E402
from functools import cache  # noqa: E402
from typing import Any  # noqa: E402

from app.aws import s3_client  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.embeddings import get_embedder  # noqa: E402
from app.extraction.agent import build_claude_extraction_model  # noqa: E402
from app.ingestion.worker import process_event  # noqa: E402

logger = logging.getLogger("syllabi.ingestion")


@cache
def _dependencies() -> dict[str, Any]:
    # Built once per warm Lambda instance and reused by every later invocation.
    return {
        "s3": s3_client(),
        "bucket": get_settings().s3_bucket,
        "embedder": get_embedder(),
        "extractor": build_claude_extraction_model(),  # on AWS the key is always configured
    }


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any] | None:
    records = event.get("Records", [])
    if not records or records[0].get("eventSource") != "aws:sqs":
        process_event(event, **_dependencies())
        return None

    failures: list[dict[str, str]] = []
    for record in records:  # O(batch); the queue is configured with small batches
        try:
            job = json.loads(record["body"])
        except (KeyError, json.JSONDecodeError):
            # Retrying can't fix a malformed message, so drop it rather than loop forever.
            logger.warning("dropped unreadable queue message id=%s", record.get("messageId"))
            continue
        try:
            process_event(job, **_dependencies())
        except Exception:
            # Logged by id and exception type only: job bodies hold user ids, never content.
            logger.exception("queued job failed id=%s", record.get("messageId"))
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
