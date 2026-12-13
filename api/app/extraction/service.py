"""Run one extraction: claim the document, (copy | ask the agent), validate, save atomically.

Every call the agent makes is validated immediately (so it can fix mistakes), but nothing is
written until the run succeeds: then old unconfirmed deadlines are replaced in a single
transaction. A failed run leaves the calendar exactly as it was.
"""

import logging
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Uuid, and_, delete, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import user_session
from app.extraction.agent import (
    DocChunk,
    ExtractionContext,
    ExtractionModel,
    ExtractionUnavailable,
    ToolOutcome,
)
from app.extraction.validation import Rejection, Term, ValidDeadline, dedupe_key, validate_call
from app.models import Chunk, Deadline, Document

logger = logging.getLogger("syllabi.extraction")

# A run still "running" after this long crashed (worker killed, deploy); it may be retried.
STALE_AFTER = timedelta(minutes=15)

BUSY = "Finding deadlines is busy right now. Try again in a few minutes."
REFUSED = "We couldn't read deadlines from this document. You can add them by hand."
GENERIC = "Something went wrong while finding deadlines. Try again."


@dataclass(frozen=True, slots=True)
class _Claimed:
    page_count: int
    created_at: datetime
    course_name: str
    filename: str
    sha256: str | None


class _Collector:
    """The tool handler: validates and de-duplicates calls in memory, O(1) per call."""

    def __init__(self, document_id: uuid.UUID, context: ExtractionContext) -> None:
        self._document_id = document_id
        self._context = context
        self.accepted: dict[tuple[str, Any], ValidDeadline] = {}
        self.rejected = 0
        self.duplicates = 0

    def handle(self, raw: Mapping[str, Any]) -> ToolOutcome:
        result = validate_call(raw, page_count=self._context.page_count, term=self._context.term)
        if isinstance(result, Rejection):
            self.rejected += 1
            # The field name only: values come from the document and are never logged.
            logger.info(
                "rejected deadline document_id=%s field=%s", self._document_id, result.field
            )
            return ToolOutcome(False, f"Rejected, not saved: {result.message}.")
        key = dedupe_key(result)
        if key in self.accepted:
            self.duplicates += 1
            return ToolOutcome(True, "Already saved; no need to save it again.")
        self.accepted[key] = result
        return ToolOutcome(True, "Saved.")


def run_extraction(
    user_id: uuid.UUID,
    document_id: uuid.UUID,
    *,
    model: ExtractionModel,
    automatic: bool,
    term: Term | None = None,
) -> None:
    """Safe to call repeatedly: only a run that wins the claim does any work."""
    started = time.perf_counter()
    # user_session: RLS limits every statement to this user's rows, so a forged job naming
    # someone else's document finds nothing to claim.
    with user_session(user_id) as db:
        claimed = _claim(db, user_id, document_id, automatic=automatic)
        db.commit()
        if claimed is None:
            return

        if automatic and _copy_from_duplicate(db, user_id, document_id, claimed):
            _finish(db, document_id)
            db.commit()
            logger.info("extracted document_id=%s copied=true model_calls=0", document_id)
            return

        # One ordered read on the (document_id, chunk_index) unique index: O(c).
        rows = db.execute(
            select(Chunk.page, Chunk.text)
            .where(Chunk.document_id == document_id, Chunk.user_id == user_id)
            .order_by(Chunk.chunk_index)
        ).all()
        chunks = [DocChunk(page=page, text=text) for page, text in rows]
        # End the transaction so no pooled connection is held during the long model run.
        db.commit()

        context = ExtractionContext(
            course_name=claimed.course_name,
            filename=claimed.filename,
            page_count=claimed.page_count,
            term=term or Term.around(claimed.created_at),
        )
        collector = _Collector(document_id, context)
        try:
            report = model.run(chunks, context, collector.handle)
        except ExtractionUnavailable as exc:
            logger.warning("extraction unavailable document_id=%s error=%s", document_id, exc)
            _fail(db, document_id, BUSY)
            return
        except Exception:
            # Unexpected bug: record it, show a retryable error, and don't crash the worker.
            logger.exception("extraction crashed document_id=%s", document_id)
            _fail(db, document_id, GENERIC)
            return
        if report.refused:
            logger.warning("extraction refused document_id=%s", document_id)
            _fail(db, document_id, REFUSED)
            return

        try:
            saved = _save(db, user_id, document_id, list(collector.accepted.values()))
        except IntegrityError:
            # The student deleted the document while the agent was reading it.
            db.rollback()
            logger.info("extraction discarded document_id=%s reason=deleted", document_id)
            return
        logger.info(
            "extracted document_id=%s saved=%d rejected=%d duplicates=%d tool_calls=%d "
            "turns=%d turn_limit=%s ms=%d",
            document_id,
            saved,
            collector.rejected,
            collector.duplicates,
            report.tool_calls,
            report.turns,
            report.hit_turn_limit,
            (time.perf_counter() - started) * 1000,
        )


def _claim(
    db: Session, user_id: uuid.UUID, document_id: uuid.UUID, *, automatic: bool
) -> _Claimed | None:
    """Atomically mark the document running. One UPDATE ... RETURNING on the primary key.

    Automatic runs need status 'pending' (so each upload gets exactly one); manual runs
    need 'queued' (set by the API). Either may take over a run that went stale.
    """
    wanted = "pending" if automatic else "queued"
    row = db.execute(
        update(Document)
        .where(
            Document.id == document_id,
            Document.user_id == user_id,
            Document.status == "ready",
            or_(
                Document.extraction_status == wanted,
                and_(
                    Document.extraction_status == "running",
                    Document.extraction_started_at < func.now() - STALE_AFTER,
                ),
            ),
        )
        .values(
            extraction_status="running", extraction_started_at=func.now(), extraction_error=None
        )
        .returning(
            Document.page_count,
            Document.created_at,
            Document.course_name,
            Document.filename,
            Document.sha256,
        )
        .execution_options(synchronize_session=False)
    ).one_or_none()
    if row is None or row[0] is None:
        return None
    return _Claimed(
        page_count=row[0], created_at=row[1], course_name=row[2], filename=row[3], sha256=row[4]
    )


def _copy_from_duplicate(
    db: Session, user_id: uuid.UUID, document_id: uuid.UUID, claimed: _Claimed
) -> bool:
    """Same file already extracted for this user? Copy its deadlines: zero model calls."""
    if claimed.sha256 is None:
        return False
    source_id = db.scalar(  # (user_id, sha256) index
        select(Document.id)
        .where(
            Document.user_id == user_id,
            Document.sha256 == claimed.sha256,
            Document.id != document_id,
            Document.extraction_status == "done",
        )
        .order_by(Document.created_at.desc())
        .limit(1)
    )
    if source_id is None:
        return False
    # INSERT ... SELECT: one statement, O(d). Copies start unconfirmed for this course.
    db.execute(
        pg_insert(Deadline)
        .from_select(
            ["user_id", "document_id", "title", "due_date", "weight_percent", "page", "confidence"],
            select(
                Deadline.user_id,
                literal(document_id, Uuid),
                Deadline.title,
                Deadline.due_date,
                Deadline.weight_percent,
                Deadline.page,
                Deadline.confidence,
            ).where(Deadline.document_id == source_id, Deadline.user_id == user_id),
        )
        .on_conflict_do_nothing(index_elements=["document_id", "title", "due_date"])
    )
    return True


def _save(
    db: Session, user_id: uuid.UUID, document_id: uuid.UUID, accepted: list[ValidDeadline]
) -> int:
    """Replace unconfirmed deadlines with this run's, keeping anything the student confirmed.

    Three statements in one transaction, O(d) in the document's deadlines.
    """
    confirmed = {
        (title.casefold(), due)
        for title, due in db.execute(
            select(Deadline.title, Deadline.due_date).where(
                Deadline.document_id == document_id,
                Deadline.user_id == user_id,
                Deadline.status == "confirmed",
            )
        )
    }
    db.execute(
        delete(Deadline).where(
            Deadline.document_id == document_id,
            Deadline.user_id == user_id,
            Deadline.status == "unconfirmed",
        )
    )
    fresh = [d for d in accepted if dedupe_key(d) not in confirmed]
    if fresh:
        # One multi-row INSERT for every deadline in the run.
        db.execute(
            pg_insert(Deadline)
            .values(
                [
                    {
                        "user_id": user_id,
                        "document_id": document_id,
                        "title": d.title,
                        "due_date": d.due_date,
                        "weight_percent": d.weight_percent,
                        "page": d.page,
                        "confidence": d.confidence,
                    }
                    for d in fresh
                ]
            )
            .on_conflict_do_nothing(index_elements=["document_id", "title", "due_date"])
        )
    _finish(db, document_id)
    db.commit()  # old and new deadlines swap together, or not at all
    return len(fresh)


def _finish(db: Session, document_id: uuid.UUID) -> None:
    db.execute(
        update(Document)
        .where(Document.id == document_id)
        .values(extraction_status="done", extraction_error=None)
        .execution_options(synchronize_session=False)
    )


def _fail(db: Session, document_id: uuid.UUID, reason: str) -> None:
    db.rollback()
    db.execute(
        update(Document)
        .where(Document.id == document_id)
        .values(extraction_status="failed", extraction_error=reason)
        .execution_options(synchronize_session=False)
    )
    db.commit()
