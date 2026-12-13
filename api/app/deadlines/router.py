"""/deadlines: the student's calendar. List, edit or confirm, delete, export to .ics."""

import base64
import binascii
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import Select, select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.deadlines.ics import IcsDeadline, build_ics
from app.deadlines.schemas import DeadlineOut, DeadlinePage, DeadlineUpdate
from app.deps import CurrentUserId, UserDbDep
from app.models import Deadline, Document

router = APIRouter(prefix="/deadlines", tags=["deadlines"])

_NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "Deadline not found")


def _joined() -> Select[Deadline, str]:
    # Course name comes from the parent document: one primary-key lookup per row.
    return select(Deadline, Document.course_name).join(
        Document, (Document.id == Deadline.document_id) & (Document.user_id == Deadline.user_id)
    )


# Keyset pagination on (due_date, id): each page is an index range scan, O(log n + limit).
def _encode_cursor(due: date, deadline_id: uuid.UUID) -> str:
    return base64.urlsafe_b64encode(f"{due.isoformat()}|{deadline_id}".encode()).decode()


def _decode_cursor(cursor: str) -> tuple[date, uuid.UUID]:
    try:
        due, deadline_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        return date.fromisoformat(due), uuid.UUID(deadline_id)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid cursor") from exc


def page_of_deadlines(
    db: Session,
    user_id: uuid.UUID,
    *,
    from_date: date | None,
    to_date: date | None,
    document_id: uuid.UUID | None = None,
    limit: int,
    cursor: str | None,
) -> DeadlinePage:
    """One page of the user's deadlines in date order. Shared by the calendar and MCP.

    Uses ix_deadlines_user_id_due_date: one range scan, O(log n + limit).
    """
    query = _joined().where(Deadline.user_id == user_id)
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
    last = page[-1][0] if page else None
    return DeadlinePage(
        items=[DeadlineOut.build(d, course) for d, course in page],
        next_cursor=_encode_cursor(last.due_date, last.id) if last and len(rows) > limit else None,
    )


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
    return page_of_deadlines(
        db,
        user_id,
        from_date=from_date,
        to_date=to_date,
        document_id=document_id,
        limit=limit,
        cursor=cursor,
    )


@router.get("/export.ics")
def export_ics(user_id: CurrentUserId, db: UserDbDep) -> Response:
    # A whole-calendar file rather than a list endpoint: one ordered index scan, O(d), and
    # d is bounded by the 20-document cap.
    rows = db.execute(
        select(Deadline, Document.course_name, Document.filename)
        .join(
            Document, (Document.id == Deadline.document_id) & (Document.user_id == Deadline.user_id)
        )
        .where(Deadline.user_id == user_id)
        .order_by(Deadline.due_date, Deadline.id)
    ).all()
    body = build_ics(
        (
            IcsDeadline(
                id=str(d.id),
                course_name=course,
                title=d.title,
                due_date=d.due_date,
                weight_percent=None if d.weight_percent is None else Decimal(d.weight_percent),
                filename=filename,
                page=d.page,
                confirmed=d.status == "confirmed",
            )
            for d, course, filename in rows
        ),
        now=datetime.now(UTC),
    )
    return Response(
        content=body,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="syllabi-deadlines.ics"'},
    )


def _get_owned(db: UserDbDep, user_id: uuid.UUID, deadline_id: uuid.UUID) -> tuple[Deadline, str]:
    row = db.execute(
        _joined().where(Deadline.id == deadline_id, Deadline.user_id == user_id)
    ).first()
    if row is None:
        raise _NOT_FOUND  # same answer for "missing" and "someone else's"
    return row[0], row[1]


@router.patch("/{deadline_id}")
def update_deadline(
    deadline_id: uuid.UUID, body: DeadlineUpdate, user_id: CurrentUserId, db: UserDbDep
) -> DeadlineOut:
    deadline, course = _get_owned(db, user_id, deadline_id)
    changes = body.model_dump(exclude_unset=True)
    if "weight_percent" in changes and changes["weight_percent"] is not None:
        changes["weight_percent"] = round(Decimal(str(changes["weight_percent"])), 2)
    for name, value in changes.items():
        setattr(deadline, name, value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This course already has a deadline with that title and date."
        ) from exc
    return DeadlineOut.build(deadline, course)


@router.delete("/{deadline_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_deadline(deadline_id: uuid.UUID, user_id: CurrentUserId, db: UserDbDep) -> None:
    deadline, _ = _get_owned(db, user_id, deadline_id)
    db.delete(deadline)
    db.commit()
