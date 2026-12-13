"""GET /deadlines: the student's calendar, soonest first."""

import base64
import binascii
import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select, tuple_

from app.deps import CurrentUserId, UserDbDep
from app.extraction.validation import REVIEW_BELOW_CONFIDENCE
from app.models import Deadline, Document

router = APIRouter(prefix="/deadlines", tags=["deadlines"])


class DeadlineOut(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    course_name: str
    title: str
    due_date: date
    weight_percent: float | None
    page: int  # source page, so the calendar can link straight to it
    confidence: float
    status: Literal["unconfirmed", "confirmed"]
    needs_review: bool  # low confidence and not yet confirmed: shown in amber


class DeadlinePage(BaseModel):
    items: list[DeadlineOut]
    next_cursor: str | None


# Keyset pagination on (due_date, id): each page is an index range scan, O(log n + limit).
def _encode_cursor(due: date, deadline_id: uuid.UUID) -> str:
    return base64.urlsafe_b64encode(f"{due.isoformat()}|{deadline_id}".encode()).decode()


def _decode_cursor(cursor: str) -> tuple[date, uuid.UUID]:
    try:
        due, deadline_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        return date.fromisoformat(due), uuid.UUID(deadline_id)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid cursor") from exc


@router.get("")
def list_deadlines(
    user_id: CurrentUserId,
    db: UserDbDep,
    from_date: Annotated[date | None, Query(alias="from")] = None,
    to_date: Annotated[date | None, Query(alias="to")] = None,
    document_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: str | None = None,
) -> DeadlinePage:
    # Uses ix_deadlines_user_id_due_date: one range scan, plus a primary-key lookup per row
    # for the course name. O(log n + limit).
    query = (
        select(Deadline, Document.course_name)
        .join(
            Document, (Document.id == Deadline.document_id) & (Document.user_id == Deadline.user_id)
        )
        .where(Deadline.user_id == user_id)
    )
    if from_date:
        query = query.where(Deadline.due_date >= from_date)
    if to_date:
        query = query.where(Deadline.due_date <= to_date)
    if document_id:
        query = query.where(Deadline.document_id == document_id)
    if cursor:
        last_due, last_id = _decode_cursor(cursor)
        query = query.where(tuple_(Deadline.due_date, Deadline.id) > tuple_(last_due, last_id))
    # One extra row tells us whether another page exists, without a COUNT query.
    rows = db.execute(query.order_by(Deadline.due_date, Deadline.id).limit(limit + 1)).all()
    page = rows[:limit]
    items = [
        DeadlineOut(
            id=d.id,
            document_id=d.document_id,
            course_name=course,
            title=d.title,
            due_date=d.due_date,
            weight_percent=None if d.weight_percent is None else float(d.weight_percent),
            page=d.page,
            confidence=d.confidence,
            status=d.status,
            needs_review=d.status == "unconfirmed" and d.confidence < REVIEW_BELOW_CONFIDENCE,
        )
        for d, course in page
    ]
    last = page[-1][0] if page else None
    return DeadlinePage(
        items=items,
        next_cursor=_encode_cursor(last.due_date, last.id) if last and len(rows) > limit else None,
    )
