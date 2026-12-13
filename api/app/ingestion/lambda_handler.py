"""AWS Lambda entry point: S3 upload events and queued extract jobs (Milestone 8)."""

from typing import Any

from app.aws import s3_client
from app.config import get_settings
from app.embeddings import get_embedder
from app.extraction.agent import build_claude_extraction_model
from app.ingestion.worker import process_event


def handler(event: dict[str, Any], _context: Any) -> None:
    process_event(
        event,
        s3=s3_client(),
        bucket=get_settings().s3_bucket,
        embedder=get_embedder(),
        extractor=build_claude_extraction_model(),  # on AWS the key is always configured
    )
