"""FastAPI dependencies: which backend to use, and who the current user is.

Tests swap these out via app.dependency_overrides.
"""

import uuid
from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

import anthropic
import jwt
import redis
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from mypy_boto3_s3 import S3Client
from sqlalchemy.orm import Session

from app.ask.answerer import Answerer, ClaudeAnswerer
from app.ask.cache import AnswerCache, RedisAnswerCache
from app.aws import dynamodb_client, s3_client, ses_client
from app.config import get_settings
from app.db import user_session
from app.email import ConsoleEmailSender, EmailSender, SesEmailSender
from app.embeddings import Embedder, get_embedder
from app.ratelimit import RateLimiter
from app.ratelimit.dynamodb_backend import DynamoDBRateLimiter
from app.ratelimit.redis_backend import RedisRateLimiter
from app.security import decode_access_token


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
    """One SDK client per process (it holds a connection pool)."""
    s = get_settings()
    if s.anthropic_api_key is None:
        raise RuntimeError("ANTHROPIC_API_KEY is not set")
    client = anthropic.Anthropic(
        api_key=s.anthropic_api_key.get_secret_value(),
        timeout=60.0,  # a stuck call must not hold a worker thread forever
        max_retries=2,  # SDK retries 429/5xx with backoff before we report "busy"
    )
    return ClaudeAnswerer(client, s.anthropic_model)


def get_answerer() -> Answerer:
    try:
        return build_claude_answerer()
    except RuntimeError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Answering is not configured on this server."
        ) from exc


def get_answer_cache() -> AnswerCache:
    return RedisAnswerCache(get_redis())


RateLimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]
EmailSenderDep = Annotated[EmailSender, Depends(get_email_sender)]
CurrentUserId = Annotated[uuid.UUID, Depends(get_current_user_id)]
S3Dep = Annotated[S3Client, Depends(get_s3)]
UserDbDep = Annotated[Session, Depends(get_user_db)]
EmbedderDep = Annotated[Embedder, Depends(get_embedder_dep)]
AnswererDep = Annotated[Answerer, Depends(get_answerer)]
AnswerCacheDep = Annotated[AnswerCache, Depends(get_answer_cache)]
