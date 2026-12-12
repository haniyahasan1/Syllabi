"""FastAPI entry point. Auth, documents, ask and extract routers arrive in later milestones."""

import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response

app = FastAPI(title="Syllabi API", version="0.1.0")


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


@app.get("/health")
def health() -> dict[str, str]:
    # Liveness only: no DB call, so it stays fast and never fails because of a dependency.
    return {"status": "ok"}
