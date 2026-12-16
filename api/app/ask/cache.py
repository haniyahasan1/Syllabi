"""10-minute answer cache for identical (user, question, document set) requests.

Keys are SHA-256 hashes, so the cache never holds question text or email addresses, and
adding, finishing or deleting a document changes the key, so stale answers are never served.

Redis locally and on Kubernetes; DynamoDB on AWS Lambda, where there is no Redis.
"""

import hashlib
import logging
import re
import time
import uuid
from collections.abc import Callable
from typing import Protocol

import redis
from botocore.exceptions import BotoCoreError, ClientError
from mypy_boto3_dynamodb import DynamoDBClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ask.schemas import AskOut
from app.models import Document

logger = logging.getLogger("syllabi.ask")

ANSWER_TTL_SECONDS = 10 * 60

_SPACE = re.compile(r"\s+")


class AnswerCache(Protocol):
    def get(self, key: str) -> AskOut | None: ...
    def set(self, key: str, value: AskOut) -> None: ...


def normalise_question(question: str) -> str:
    """Same question, same key: ignore case, spacing and trailing ?/!/. — O(len)."""
    return _SPACE.sub(" ", question).strip().rstrip("?!. ").casefold()


def document_set_fingerprint(db: Session, user_id: uuid.UUID) -> str | None:
    """Hash of the user's ready documents and their versions; None if there are none.

    One query on the (user_id, ...) index: O(d) with d <= 20 documents per user.
    """
    rows = db.execute(
        select(Document.id, Document.updated_at)
        .where(Document.user_id == user_id, Document.status == "ready")
        .order_by(Document.id)
    ).all()
    if not rows:
        return None
    joined = ",".join(f"{doc_id}:{updated.isoformat()}" for doc_id, updated in rows)
    return hashlib.sha256(joined.encode()).hexdigest()


def cache_key(user_id: uuid.UUID, question: str, course: str | None, fingerprint: str) -> str:
    # \x1f (unit separator) can't appear in a normalised question, so fields can't collide.
    raw = "\x1f".join([str(user_id), course or "", fingerprint, normalise_question(question)])
    return "ask:" + hashlib.sha256(raw.encode()).hexdigest()


class RedisAnswerCache:
    def __init__(self, client: redis.Redis, ttl_seconds: int = ANSWER_TTL_SECONDS) -> None:
        self._client = client
        self._ttl = ttl_seconds

    # A cache outage must not take /ask down: errors count as a miss and are logged by type.
    def get(self, key: str) -> AskOut | None:
        try:
            raw = self._client.get(key)
        except redis.RedisError as exc:
            logger.warning("answer cache read failed error=%s", type(exc).__name__)
            return None
        return AskOut.model_validate_json(raw) if raw is not None else None

    def set(self, key: str, value: AskOut) -> None:
        try:
            self._client.set(key, value.model_dump_json(), ex=self._ttl)  # O(1), expires itself
        except redis.RedisError as exc:
            logger.warning("answer cache write failed error=%s", type(exc).__name__)


class DynamoDBAnswerCache:
    """One item per key: {pk, answer (JSON), expires_at}. Every call is O(1).

    DynamoDB's TTL deletes expired items in the background, but only eventually (it can take
    days), so reads also check `expires_at` themselves.
    """

    def __init__(
        self,
        client: DynamoDBClient,
        table: str,
        ttl_seconds: int = ANSWER_TTL_SECONDS,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._client = client
        self._table = table
        self._ttl = ttl_seconds
        self._clock = clock

    # Same rule as Redis: a cache outage counts as a miss and never takes /ask down.
    def get(self, key: str) -> AskOut | None:
        try:
            item = self._client.get_item(TableName=self._table, Key={"pk": {"S": key}}).get("Item")
        except (BotoCoreError, ClientError) as exc:
            logger.warning("answer cache read failed error=%s", type(exc).__name__)
            return None
        if item is None or int(item["expires_at"]["N"]) <= self._clock():
            return None
        return AskOut.model_validate_json(item["answer"]["S"])

    def set(self, key: str, value: AskOut) -> None:
        try:
            self._client.put_item(
                TableName=self._table,
                Item={
                    "pk": {"S": key},
                    "answer": {"S": value.model_dump_json()},
                    "expires_at": {"N": str(int(self._clock()) + self._ttl)},
                },
            )
        except (BotoCoreError, ClientError) as exc:
            logger.warning("answer cache write failed error=%s", type(exc).__name__)
