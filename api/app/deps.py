"""FastAPI dependencies: which backend to use, and who the current user is.

Tests swap these out via app.dependency_overrides.
"""

import uuid
from functools import lru_cache
from typing import Annotated

import jwt
import redis
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.aws import dynamodb_client, ses_client
from app.config import get_settings
from app.email import ConsoleEmailSender, EmailSender, SesEmailSender
from app.ratelimit import RateLimiter
from app.ratelimit.dynamodb_backend import DynamoDBRateLimiter
from app.ratelimit.redis_backend import RedisRateLimiter
from app.security import decode_access_token


@lru_cache
def get_rate_limiter() -> RateLimiter:
    # Built once per process: Redis connection pools and boto3 clients are reusable.
    s = get_settings()
    if s.rate_limit_backend == "dynamodb":
        return DynamoDBRateLimiter(dynamodb_client(), s.dynamodb_rate_limit_table)
    return RedisRateLimiter(redis.Redis.from_url(s.redis_url))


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


RateLimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]
EmailSenderDep = Annotated[EmailSender, Depends(get_email_sender)]
CurrentUserId = Annotated[uuid.UUID, Depends(get_current_user_id)]
