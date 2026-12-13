"""POST /ask: answer a question from the signed-in user's own documents, with citations."""

import logging
import time

from fastapi import APIRouter, HTTPException, status

from app.ask.answerer import AnswerUnavailable, ModelAnswer
from app.ask.cache import cache_key, document_set_fingerprint
from app.ask.citations import NOT_FOUND_ANSWER, ground
from app.ask.retrieval import retrieve
from app.ask.schemas import AskIn, AskOut, CitationOut
from app.deps import (
    AnswerCacheDep,
    AnswererDep,
    CurrentUserId,
    EmbedderDep,
    RateLimiterDep,
    UserDbDep,
)
from app.embeddings import EmbeddingError
from app.ratelimit import enforce
from app.ratelimit.rules import ASK_PER_USER

logger = logging.getLogger("syllabi.ask")

router = APIRouter(prefix="/ask", tags=["ask"])

_BUSY = HTTPException(
    status.HTTP_503_SERVICE_UNAVAILABLE,
    "The answer service is busy. Please try again in a moment.",
    headers={"Retry-After": "10"},
)


@router.post("")
def ask(
    body: AskIn,
    user_id: CurrentUserId,
    db: UserDbDep,
    limiter: RateLimiterDep,
    embedder: EmbedderDep,
    answerer: AnswererDep,
    cache: AnswerCacheDep,
) -> AskOut:
    started = time.perf_counter()
    # 1. Rate limit first, O(1): an over-limit request costs no DB, embedding or model call.
    enforce(limiter, ASK_PER_USER, str(user_id))

    # 2. Nothing processed yet? Then nothing can be found, and nothing needs embedding.
    fingerprint = document_set_fingerprint(db, user_id)
    if fingerprint is None:
        return AskOut(answer=NOT_FOUND_ANSWER, found=False, citations=[])

    # 3. Identical question on the same documents within 10 minutes: answer from cache.
    key = cache_key(user_id, body.question, body.course, fingerprint)
    if (hit := cache.get(key)) is not None:
        _log(
            started,
            sources=0,
            found=hit.found,
            citations=len(hit.citations),
            rejected=0,
            cached=True,
        )
        return hit.model_copy(update={"cached": True})

    # 4. Embed once, then one index search for the top 5 chunks.
    try:
        query_vector = embedder.embed_query(body.question)
    except EmbeddingError as exc:
        raise _BUSY from exc
    sources = retrieve(db, user_id, query_vector, course=body.course)
    # End the transaction now, so the pooled DB connection isn't held during the model call.
    db.commit()

    # 5. Ask Claude with only those chunks and the question, then validate its citations.
    try:
        result = answerer.answer(body.question, sources) if sources else ModelAnswer([])
    except AnswerUnavailable as exc:
        raise _BUSY from exc  # not cached, so the next try calls the model again
    grounded = ground(result, sources)

    out = AskOut(
        answer=grounded.answer,
        found=grounded.found,
        citations=[
            CitationOut(
                number=c.number,
                chunk_id=c.chunk_id,
                document_id=c.document_id,
                course_name=c.course_name,
                filename=c.filename,
                page=c.page,
                quote=c.quote,
            )
            for c in grounded.citations
        ],
    )
    cache.set(key, out)
    _log(
        started,
        sources=len(sources),
        found=out.found,
        citations=len(out.citations),
        rejected=grounded.rejected,
        cached=False,
    )
    return out


def _log(started: float, **counts: int | bool) -> None:
    # Counts and timings only: never the question, the chunks or the answer.
    fields = " ".join(f"{k}={v}" for k, v in counts.items())
    logger.info("ask %s ms=%d", fields, (time.perf_counter() - started) * 1000)
