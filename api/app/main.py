"""FastAPI entry point."""

import hmac
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.account.router import router as account_router
from app.ask.router import router as ask_router
from app.auth.router import router as auth_router
from app.config import get_settings
from app.db import get_db
from app.deadlines.router import router as deadlines_router
from app.documents.router import router as documents_router
from app.extraction.router import router as extraction_router
from app.mcp_api.router import router as mcp_router
from app.ratelimit import RateLimitExceeded
from app.tokens.router import router as tokens_router

logger = logging.getLogger("syllabi.api")

app = FastAPI(title="Syllabi API", version="0.1.0")
app.include_router(auth_router)
app.include_router(documents_router)
app.include_router(ask_router)
app.include_router(extraction_router)
app.include_router(deadlines_router)
app.include_router(account_router)
app.include_router(tokens_router)
app.include_router(mcp_router)


@app.middleware("http")
async def require_cloudfront(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    # On AWS, only CloudFront knows this secret. Refusing everything else means API Gateway's
    # own URL is useless to an attacker: they can't skip CloudFront's protections or forge
    # the viewer-address header we use for per-IP rate limits. Off when no secret is set.
    secret = get_settings().origin_verify_secret
    if secret is not None:
        sent = request.headers.get("x-origin-verify", "")
        # compare_digest takes the same time whatever matches, so timing can't leak the secret.
        if not hmac.compare_digest(sent.encode(), secret.get_secret_value().encode()):
            return JSONResponse(status_code=403, content={"detail": "Forbidden"})
    return await call_next(request)


@app.middleware("http")
async def add_request_id(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    # Reuse the caller's id (e.g. from API Gateway) or mint one. Logs will key on this id
    # instead of request content, so we can trace a request without storing what was asked.
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    response = await call_next(request)
    response.headers["x-request-id"] = request_id
    return response


@app.exception_handler(RateLimitExceeded)
async def rate_limited(_request: Request, exc: RateLimitExceeded) -> JSONResponse:
    # Retry-After tells the web app exactly how long to wait ("Try again in 12 minutes").
    return JSONResponse(
        status_code=429,
        content={
            "detail": "Too many requests. Please try again later.",
            "retry_after": exc.retry_after_seconds,
        },
        headers={"Retry-After": str(exc.retry_after_seconds)},
    )


@app.get("/health")
def health() -> dict[str, str]:
    # Liveness only: no DB call, so it stays fast and never fails because of a dependency.
    return {"status": "ok"}


@app.get("/ready")
def ready(db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    """Readiness (Kubernetes readinessProbe): can this instance serve real requests?

    One indexed single-row read, O(1). It touches no user data, only Alembic's version
    table, so it also fails until migrations have run: a pod never takes traffic early.
    """
    try:
        db.execute(text("SELECT version_num FROM alembic_version LIMIT 1"))
    except SQLAlchemyError as exc:
        logger.warning("not ready: %s", type(exc).__name__)  # the type only, no details
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Not ready") from None
    return {"status": "ready"}
