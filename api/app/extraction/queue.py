"""Manual re-runs are queued: extraction takes 20-60 s, far too long to hold an HTTP request.

Locally the job goes on the same SQS queue the ingestion worker already reads. Message:
{"type": "extract", "user_id", "document_id", "term_start"?, "term_end"?}
"""

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from typing import Any, Protocol

from mypy_boto3_sqs import SQSClient

from app.extraction.validation import Term

MAX_TERM_DAYS = 400  # a term (even a full academic year) fits; nonsense ranges don't


class ExtractionQueue(Protocol):
    def enqueue(self, user_id: uuid.UUID, document_id: uuid.UUID, term: Term | None) -> None: ...


@dataclass(frozen=True, slots=True)
class ExtractionJob:
    user_id: uuid.UUID
    document_id: uuid.UUID
    term: Term | None


def term_problem(start: date, end: date) -> str | None:
    if end < start:
        return "term_end must be on or after term_start"
    if (end - start).days > MAX_TERM_DAYS:
        return f"a term can be at most {MAX_TERM_DAYS} days long"
    return None


def parse_job(message: Mapping[str, Any]) -> ExtractionJob | None:
    """Strictly parse a queued job; anything malformed is rejected, never guessed at."""
    try:
        user_id = uuid.UUID(str(message["user_id"]))
        document_id = uuid.UUID(str(message["document_id"]))
        start, end = message.get("term_start"), message.get("term_end")
        term = None
        if start is not None or end is not None:
            term = Term(date.fromisoformat(str(start)), date.fromisoformat(str(end)))
            if term_problem(term.start, term.end):
                return None
    except (KeyError, ValueError):
        return None
    return ExtractionJob(user_id, document_id, term)


class SqsExtractionQueue:
    def __init__(self, sqs: SQSClient, queue_name: str) -> None:
        self._sqs = sqs
        self._queue_name = queue_name

    @cached_property
    def _url(self) -> str:
        # Looked up once per process, on first use.
        return self._sqs.get_queue_url(QueueName=self._queue_name)["QueueUrl"]

    def enqueue(self, user_id: uuid.UUID, document_id: uuid.UUID, term: Term | None) -> None:
        body: dict[str, str] = {
            "type": "extract",
            "user_id": str(user_id),
            "document_id": str(document_id),
        }
        if term is not None:
            body |= {"term_start": term.start.isoformat(), "term_end": term.end.isoformat()}
        self._sqs.send_message(QueueUrl=self._url, MessageBody=json.dumps(body))
