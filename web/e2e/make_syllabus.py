"""Write a fictional one-page syllabus whose deadlines are always in the near future.

Dates are relative to today, so the browser test never goes stale (fixed dates would
eventually fall outside the extraction window). Run with the API's environment:
    cd api && uv run python ../web/e2e/make_syllabus.py <output.pdf>
"""

import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api"))
from tests.pdfs import make_pdf  # noqa: E402


def spoken(day: date) -> str:
    return f"{day:%B} {day.day}, {day.year}"


essay, midterm = date.today() + timedelta(days=20), date.today() + timedelta(days=40)
text = (
    "PSYC 1010 Introduction to Psychology. This fictional course surveys memory, learning "
    "and perception. Weekly readings are posted online. "
    f"Essay 1 is due on {spoken(essay)}. "
    f"The midterm exam is on {spoken(midterm)} in the main lecture hall. "
    "Office hours are held on Tuesdays in room 204."
)
out = Path(sys.argv[1])
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(make_pdf([text]))
