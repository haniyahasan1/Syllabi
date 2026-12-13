"""Build an iCalendar (.ics, RFC 5545) file of deadlines, for Google Calendar and others."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class IcsDeadline:
    id: str
    course_name: str
    title: str
    due_date: date
    weight_percent: Decimal | None
    filename: str
    page: int
    confirmed: bool


def _escape(text: str) -> str:
    # RFC 5545 §3.3.11: backslash first, then the separators, then line breaks.
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _fold(line: str) -> str:
    """Split lines longer than 75 octets; continuation lines start with one space.

    Splits only between UTF-8 characters, never inside one. O(len(line)).
    """
    out: list[str] = []
    current, size, limit = "", 0, 75
    for char in line:
        width = len(char.encode())
        if size + width > limit:
            out.append(current)
            current, size, limit = " ", 1, 75
        current += char
        size += width
    out.append(current)
    return "\r\n".join(out)


def build_ics(deadlines: Iterable[IcsDeadline], now: datetime) -> str:
    """One all-day event per deadline. O(total text)."""
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Syllabi//Deadlines//EN",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:Syllabi deadlines",
    ]
    for d in deadlines:
        details = []
        if d.weight_percent is not None:
            details.append(f"{d.weight_percent.normalize():f}% of the final grade.")
        details.append(f"Source: {d.filename}, page {d.page}.")
        if not d.confirmed:
            details.append("Not yet confirmed in Syllabi.")
        lines += [
            "BEGIN:VEVENT",
            f"UID:{d.id}@syllabi",  # stable, so re-importing updates instead of duplicating
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{d.due_date:%Y%m%d}",
            # All-day events end (exclusively) on the next day.
            f"DTEND;VALUE=DATE:{d.due_date + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{_escape(f'{d.course_name}: {d.title}')}",
            f"DESCRIPTION:{_escape(' '.join(details))}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "".join(_fold(line) + "\r\n" for line in lines)
