"""POST /documents/{id}/extract: queue a manual re-run of deadline extraction."""

import uuid
from datetime import date
from typing import Literal, Self

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, model_validator
from sqlalchemy import and_, func, or_, select, update

from app.deps import CurrentUserId, ExtractionQueueDep, RateLimiterDep, UserDbDep
from app.extraction.queue import term_problem
from app.extraction.service import STALE_AFTER
from app.extraction.validation import Term
from app.models import Document
from app.ratelimit import enforce
from app.ratelimit.rules import EXTRACT_RERUNS_PER_DOCUMENT

router = APIRouter(prefix="/documents", tags=["extraction"])


class ExtractIn(BaseModel):
    """Optional exact term dates; without them a wide window around the upload is used."""

    term_start: date | None = None
    term_end: date | None = None

    @model_validator(mode="after")
    def _check_term(self) -> Self:
        if (self.term_start is None) != (self.term_end is None):
            raise ValueError("give both term_start and term_end, or neither")
        if self.term_start and self.term_end:
            problem = term_problem(self.term_start, self.term_end)
            if problem:
                raise ValueError(problem)
        return self

    def term(self) -> Term | None:
        if self.term_start and self.term_end:
            return Term(self.term_start, self.term_end)
        return None


class ExtractOut(BaseModel):
    document_id: uuid.UUID
    extraction_status: Literal["queued"]


@router.post("/{document_id}/extract", status_code=status.HTTP_202_ACCEPTED)
def extract_deadlines(
    document_id: uuid.UUID,
    user_id: CurrentUserId,
    db: UserDbDep,
    limiter: RateLimiterDep,
    queue: ExtractionQueueDep,
    body: ExtractIn | None = None,
) -> ExtractOut:
    # The most expensive AI call: 3 manual re-runs per document per day, checked first, O(1).
    enforce(limiter, EXTRACT_RERUNS_PER_DOCUMENT, f"{user_id}:{document_id}")

    # Atomic claim on the primary key: only a Ready document that isn't mid-run is queued.
    queued = db.execute(
        update(Document)
        .where(
            Document.id == document_id,
            Document.user_id == user_id,
            Document.status == "ready",
            or_(
                Document.extraction_status != "running",
                and_(
                    Document.extraction_status == "running",
                    Document.extraction_started_at < func.now() - STALE_AFTER,
                ),
            ),
        )
        .values(extraction_status="queued", extraction_error=None)
        .returning(Document.id)
        .execution_options(synchronize_session=False)
    ).scalar_one_or_none()
    if queued is None:
        current = db.scalar(
            select(Document.status).where(Document.id == document_id, Document.user_id == user_id)
        )
        if current is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
        detail = (
            "This document is still being processed."
            if current != "ready"
            else "Deadlines are already being extracted for this document."
        )
        raise HTTPException(status.HTTP_409_CONFLICT, detail)
    # Commit before enqueueing, so the worker never sees the job before the 'queued' state.
    db.commit()

    try:
        queue.enqueue(user_id, document_id, body.term() if body else None)
    except Exception as exc:
        db.execute(
            update(Document)
            .where(Document.id == document_id, Document.user_id == user_id)
            .values(
                extraction_status="failed",
                extraction_error="Couldn't start finding deadlines. Try again.",
            )
            .execution_options(synchronize_session=False)
        )
        db.commit()
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Couldn't queue the extraction. Try again."
        ) from exc
    return ExtractOut(document_id=document_id, extraction_status="queued")
