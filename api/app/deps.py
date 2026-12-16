"""FastAPI dependencies: which backend to use, and who the current user is.

Tests swap these out via app.dependency_overrides.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Annotated

import jwt
import redis
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from mypy_boto3_s3 import S3Client
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ai_fakes import FakeAnswerer
from app.anthropic_client import AnthropicNotConfigured, get_anthropic_client
from app.ask.answerer import Answerer, ClaudeAnswerer
from app.ask.cache import AnswerCache, DynamoDBAnswerCache, RedisAnswerCache
from app.aws import dynamodb_client, s3_client, ses_client, sqs_client
from app.config import get_settings
from app.db import get_db, user_session
from app.email import ConsoleEmailSender, EmailSender, FileEmailSender, SesEmailSender
from app.embeddings import Embedder, get_embedder
from app.extraction.queue import ExtractionQueue, SqsExtractionQueue
from app.models import AccessToken
from app.ratelimit import RateLimiter
from app.ratelimit.dynamodb_backend import DynamoDBRateLimiter
from app.ratelimit.redis_backend import RedisRateLimiter
from app.security import ACCESS_TOKEN_PREFIX, decode_access_token, hash_refresh_token


@lru_cache
def get_redis() -> redis.Redis:
    # One connection pool per process, shared by the rate limiter and the answer cache.
    return redis.Redis.from_url(get_settings().redis_url)


@lru_cache
def get_rate_limiter() -> RateLimiter:
    # Built once per process: Redis connection pools and boto3 clients are reusable.
    s = get_settings()
    if s.rate_limit_backend == "dynamodb":
        return DynamoDBRateLimiter(dynamodb_client(), s.dynamodb_rate_limit_table)
    return RedisRateLimiter(get_redis())


def get_email_sender() -> EmailSender:
    s = get_settings()
    if s.email_backend == "ses":
        return SesEmailSender(ses_client(), s.ses_sender)
    if s.email_backend == "file":
        return FileEmailSender(s.email_outbox_path)
    if s.app_env == "prod":
        # Printing codes to logs in production would leak sign-in codes.
        raise RuntimeError("EMAIL_BACKEND=console is not allowed in production")
    return ConsoleEmailSender()


_bearer = HTTPBearer(auto_error=False)

_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not signed in or session expired",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_current_user_id(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> uuid.UUID:
    """The user id from the `Authorization: Bearer <jwt>` header. O(1), no database call."""
    if creds is None:
        raise _UNAUTHORIZED
    try:
        return decode_access_token(creds.credentials, get_settings())
    except jwt.InvalidTokenError as exc:
        raise _UNAUTHORIZED from exc


# --- personal access tokens: accepted ONLY by the read-only /mcp endpoints ---

_BAD_PERSONAL_TOKEN = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="This access token is invalid, expired or was revoked. Create a new one in Settings.",
    headers={"WWW-Authenticate": "Bearer"},
)
# Recording every use would turn each MCP read into a write; once a minute is plenty for
# the "last used" column in Settings.
_LAST_USED_GRANULARITY = timedelta(minutes=1)


def get_token_user_id(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> uuid.UUID:
    """The owner of the `Authorization: Bearer syl_...` token.

    Checked against the database on every request (unlike the 15-minute JWTs), so revoking
    a token takes effect immediately. One unique-index lookup, O(log n); at most one small
    UPDATE a minute per token.
    """
    if creds is None or not creds.credentials.startswith(ACCESS_TOKEN_PREFIX):
        raise _BAD_PERSONAL_TOKEN  # includes web-app JWTs: sessions can't call /mcp
    now = datetime.now(UTC)
    row = db.execute(
        select(AccessToken.id, AccessToken.user_id, AccessToken.last_used_at).where(
            AccessToken.token_hash == hash_refresh_token(creds.credentials),
            AccessToken.expires_at > now,
        )
    ).first()
    if row is None:
        raise _BAD_PERSONAL_TOKEN  # unknown, revoked (deleted) or expired: same answer
    token_id, user_id, last_used = row
    if last_used is None or now - last_used >= _LAST_USED_GRANULARITY:
        db.execute(update(AccessToken).where(AccessToken.id == token_id).values(last_used_at=now))
    db.commit()  # ends the transaction, so the connection isn't held for the whole request
    return user_id


def get_token_user_db(
    user_id: Annotated[uuid.UUID, Depends(get_token_user_id)],
) -> Iterator[Session]:
    """Like get_user_db, for token requests: row-level security scoped to the token's owner."""
    with user_session(user_id) as session:
        yield session


def get_s3() -> S3Client:
    return s3_client()


def get_user_db(user_id: Annotated[uuid.UUID, Depends(get_current_user_id)]) -> Iterator[Session]:
    """A session that can only see the signed-in user's rows (row-level security)."""
    with user_session(user_id) as session:
        yield session


def get_embedder_dep() -> Embedder:
    return get_embedder()


@lru_cache
def build_claude_answerer() -> ClaudeAnswerer:
    return ClaudeAnswerer(get_anthropic_client(), get_settings().anthropic_model)


def get_answerer() -> Answerer:
    if get_settings().ai_backend == "fake":
        return FakeAnswerer()
    try:
        return build_claude_answerer()
    except AnthropicNotConfigured as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Answering is not configured on this server."
        ) from exc


@lru_cache
def get_answer_cache() -> AnswerCache:
    # Built once per process, like the rate limiter.
    s = get_settings()
    if s.answer_cache_backend == "dynamodb":
        return DynamoDBAnswerCache(dynamodb_client(), s.dynamodb_answer_cache_table)
    return RedisAnswerCache(get_redis())


def client_ip(request: Request) -> str:
    """The caller's IP address, for per-IP rate limits.

    Behind CloudFront (origin secret set), every request that reaches us passed the origin
    check in main.py, so it came through CloudFront, whose viewer-request function always
    overwrites `x-viewer-ip` with the address it saw (infra/syllabi_infra/functions/). A value
    the client sent itself never survives. Otherwise we use the socket address and ignore
    headers like X-Forwarded-For, which any client can forge.
    """
    if get_settings().origin_verify_secret is not None:
        viewer = request.headers.get("x-viewer-ip")
        if viewer:
            return viewer
    return request.client.host if request.client else "unknown"


@lru_cache
def get_extraction_queue() -> ExtractionQueue:
    return SqsExtractionQueue(sqs_client(), get_settings().ingest_queue_name)


RateLimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]
EmailSenderDep = Annotated[EmailSender, Depends(get_email_sender)]
CurrentUserId = Annotated[uuid.UUID, Depends(get_current_user_id)]
S3Dep = Annotated[S3Client, Depends(get_s3)]
UserDbDep = Annotated[Session, Depends(get_user_db)]
EmbedderDep = Annotated[Embedder, Depends(get_embedder_dep)]
AnswererDep = Annotated[Answerer, Depends(get_answerer)]
AnswerCacheDep = Annotated[AnswerCache, Depends(get_answer_cache)]
ExtractionQueueDep = Annotated[ExtractionQueue, Depends(get_extraction_queue)]
TokenUserId = Annotated[uuid.UUID, Depends(get_token_user_id)]
TokenUserDbDep = Annotated[Session, Depends(get_token_user_db)]
