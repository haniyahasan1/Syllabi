"""Request and response bodies for /deadlines."""

import uuid
from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from app.extraction.validation import MAX_TITLE_CHARS, REVIEW_BELOW_CONFIDENCE, tidy_title
from app.models import Deadline

# Edits are made by the student, so any sensible date is allowed (not just the term).
EARLIEST, LATEST = date(2000, 1, 1), date(2100, 12, 31)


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

    @classmethod
    def build(cls, d: Deadline, course_name: str) -> "DeadlineOut":
        return cls(
            id=d.id,
            document_id=d.document_id,
            course_name=course_name,
            title=d.title,
            due_date=d.due_date,
            weight_percent=None if d.weight_percent is None else float(d.weight_percent),
            page=d.page,
            confidence=d.confidence,
            status="confirmed" if d.status == "confirmed" else "unconfirmed",
            needs_review=d.status == "unconfirmed" and d.confidence < REVIEW_BELOW_CONFIDENCE,
        )


class DeadlinePage(BaseModel):
    items: list[DeadlineOut]
    next_cursor: str | None


class DeadlineUpdate(BaseModel):
    """Only the fields sent are changed. weight_percent may be sent as null to clear it."""

    model_config = ConfigDict(extra="forbid")  # e.g. the source page can't be edited

    title: str | None = None
    due_date: date | None = None
    weight_percent: float | None = None
    status: Literal["unconfirmed", "confirmed"] | None = None

    @field_validator("title")
    @classmethod
    def _title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = tidy_title(value)
        if not 1 <= len(value) <= MAX_TITLE_CHARS:
            raise ValueError(f"title must be 1 to {MAX_TITLE_CHARS} characters")
        return value

    @field_validator("due_date")
    @classmethod
    def _date(cls, value: date | None) -> date | None:
        if value is not None and not EARLIEST <= value <= LATEST:
            raise ValueError("due_date is out of range")
        return value

    @field_validator("weight_percent")
    @classmethod
    def _weight(cls, value: float | None) -> float | None:
        if value is not None and not 0 <= value <= 100:
            raise ValueError("weight_percent must be between 0 and 100")
        return value

    @model_validator(mode="after")
    def _no_null_except_weight(self) -> Self:
        for name in ("title", "due_date", "status"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} can't be null")
        return self
