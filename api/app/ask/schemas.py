"""Request and response bodies for /ask."""

import uuid
from typing import Annotated

from pydantic import BaseModel, StringConstraints

# Long enough for any real question; short enough to bound embedding and prompt cost.
MAX_QUESTION_CHARS = 1000

Question = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_CHARS)
]
CourseName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class AskIn(BaseModel):
    question: Question
    course: CourseName | None = None  # limit the search to one course's documents


class CitationOut(BaseModel):
    number: int  # matches the [n] marker in the answer
    chunk_id: int
    document_id: uuid.UUID
    course_name: str
    filename: str
    page: int  # 1-based page, so the web app can open the PDF right there
    quote: str  # the exact passage, for highlighting


class AskOut(BaseModel):
    answer: str
    found: bool  # False means "not found in your documents"
    citations: list[CitationOut]
    cached: bool = False
