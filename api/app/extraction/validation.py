"""Check one save_deadline call. Pure function, O(1) per call (title length is capped).

The model's output is untrusted: strict tool use guarantees the JSON shape, but not that a
date is real, inside the term, or on a page that exists. Every call passes through here
before anything is saved.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

MAX_TITLE_CHARS = 120
REVIEW_BELOW_CONFIDENCE = 0.7  # deadlines the agent is unsure about are flagged for review

_FIELDS = frozenset({"title", "due_date", "weight_percent", "page", "confidence"})
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_SPACE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class Term:
    start: date
    end: date

    @classmethod
    def around(cls, uploaded: datetime) -> "Term":
        # No term dates given: accept a generous window around the upload, wide enough for
        # a syllabus uploaded months early, narrow enough to reject wrong-year dates.
        day = uploaded.date()
        return cls(day - timedelta(days=180), day + timedelta(days=365))


@dataclass(frozen=True, slots=True)
class ValidDeadline:
    title: str
    due_date: date
    weight_percent: Decimal | None
    page: int
    confidence: float


@dataclass(frozen=True, slots=True)
class Rejection:
    field: str  # logged: which check failed, never the value itself
    message: str  # sent back to the model so it can correct the call


def tidy_title(title: str) -> str:
    return _SPACE.sub(" ", title).strip()


def dedupe_key(deadline: ValidDeadline) -> tuple[str, date]:
    """Same title (ignoring case and spacing) on the same date = the same deadline."""
    return deadline.title.casefold(), deadline.due_date


def _number(value: Any) -> float | None:
    # bool is an int subclass in Python; "true" is never a valid weight or confidence.
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def validate_call(
    raw: Mapping[str, Any], *, page_count: int, term: Term
) -> ValidDeadline | Rejection:
    unexpected = set(raw) - _FIELDS
    if unexpected:
        return Rejection("unexpected", f"unexpected fields: {', '.join(sorted(unexpected))}")

    title = raw.get("title")
    if not isinstance(title, str) or not tidy_title(title):
        return Rejection("title", "title must be a non-empty string")
    title = tidy_title(title)
    if len(title) > MAX_TITLE_CHARS:
        return Rejection("title", f"title must be at most {MAX_TITLE_CHARS} characters")

    raw_date = raw.get("due_date")
    if not isinstance(raw_date, str) or not _ISO_DATE.fullmatch(raw_date):
        return Rejection("due_date", "due_date must be an ISO date, YYYY-MM-DD")
    try:
        due = date.fromisoformat(raw_date)
    except ValueError:
        return Rejection("due_date", "due_date is not a real calendar date")
    if not term.start <= due <= term.end:
        return Rejection(
            "due_date",
            f"due_date must fall within the term, {term.start} to {term.end}; check the year",
        )

    raw_weight = raw.get("weight_percent")
    weight = None if raw_weight is None else _number(raw_weight)
    if raw_weight is not None and (weight is None or not 0 <= weight <= 100):
        return Rejection("weight_percent", "weight_percent must be null or between 0 and 100")

    page = raw.get("page")
    if isinstance(page, bool) or not isinstance(page, int) or not 1 <= page <= page_count:
        return Rejection("page", f"page must be a whole number from 1 to {page_count}")

    confidence = _number(raw.get("confidence"))
    if confidence is None or not 0 <= confidence <= 1:
        return Rejection("confidence", "confidence must be a number between 0 and 1")

    return ValidDeadline(
        title=title,
        due_date=due,
        # Round like the NUMERIC(5,2) column will, via str() to avoid binary float noise.
        weight_percent=None if weight is None else round(Decimal(str(weight)), 2),
        page=page,
        confidence=confidence,
    )
