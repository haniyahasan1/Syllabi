"""/mcp: the read-only endpoints behind the MCP server's two tools.

Authenticated only by personal access tokens (see deps.get_token_user_id), and only read
data: nothing here can change or delete anything. The `api_` package name avoids clashing
with the `mcp` SDK package used by the server in mcp/.
"""

import logging
import time
import uuid
from datetime import date
from typing import Annotated, Self

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field, model_validator

from app.ask.cache import document_set_fingerprint
from app.ask.retrieval import retrieve
from app.deadlines.router import page_of_deadlines
from app.deadlines.schemas import DeadlinePage
from app.deps import EmbedderDep, RateLimiterDep, TokenUserDbDep, TokenUserId
from app.embeddings import EmbeddingError
from app.ratelimit import enforce
from app.ratelimit.rules import ASK_PER_USER, MCP_READS_PER_USER

logger = logging.getLogger("syllabi.mcp")

router = APIRouter(prefix="/mcp", tags=["mcp"])


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=1000)  # same bounds as /ask questions
    course: str | None = Field(default=None, max_length=200)


class Passage(BaseModel):
    number: int  # 1-based rank, so the client can cite "[1]"
    document_id: uuid.UUID
    course_name: str
    filename: str
    page: int
    text: str


class SearchOut(BaseModel):
    passages: list[Passage]


@router.post("/search")
def search_documents(
    body: SearchIn,
    user_id: TokenUserId,
    db: TokenUserDbDep,
    limiter: RateLimiterDep,
    embedder: EmbedderDep,
) -> SearchOut:
    """The top 5 passages for a query: the same embedding + retrieval code as /ask.

    No Claude call here: the MCP client's own model reads the passages.
    """
    started = time.perf_counter()
    # Same bucket as /ask (each search costs an embedding), checked first, O(1).
    enforce(limiter, ASK_PER_USER, str(user_id))
    if document_set_fingerprint(db, user_id) is None:
        return SearchOut(passages=[])  # nothing processed yet: skip the embedding call
    try:
        vector = embedder.embed_query(body.query)
    except EmbeddingError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Search is busy. Please try again in a moment.",
            headers={"Retry-After": "10"},
        ) from exc
    sources = retrieve(db, user_id, vector, course=body.course)  # HNSW, k = 5
    # Counts and timings only: never the query or the passages.
    logger.info("mcp search passages=%d ms=%d", len(sources), _ms(started))
    return SearchOut(
        passages=[
            Passage(
                number=i,
                document_id=s.document_id,
                course_name=s.course_name,
                filename=s.filename,
                page=s.page,
                text=s.text,
            )
            for i, s in enumerate(sources, start=1)
        ]
    )


class _Range(BaseModel):
    from_date: date
    to_date: date

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.from_date > self.to_date:
            raise ValueError("from_date must be on or before to_date")
        return self


@router.get("/deadlines")
def list_deadlines(
    user_id: TokenUserId,
    db: TokenUserDbDep,
    limiter: RateLimiterDep,
    from_date: date,
    to_date: date,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: str | None = None,
) -> DeadlinePage:
    """Deadlines between two dates (inclusive), paginated: the calendar's own query."""
    try:
        _Range(from_date=from_date, to_date=to_date)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    enforce(limiter, MCP_READS_PER_USER, str(user_id))
    return page_of_deadlines(
        db, user_id, from_date=from_date, to_date=to_date, limit=limit, cursor=cursor
    )


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
