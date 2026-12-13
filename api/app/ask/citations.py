"""Turn the model's raw output into a grounded answer, or "not found".

A citation survives only if it points at a chunk we actually retrieved AND its quoted text
really appears in that chunk. An answer with no surviving citation is treated as not found:
an unsupported claim (or one planted by an injected instruction) is never shown as fact.
"""

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from app.ask.answerer import NOT_FOUND_MARKER, ModelAnswer
from app.ask.retrieval import Source

NOT_FOUND_ANSWER = "Not found in your documents."

_SPACE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class GroundedCitation:
    number: int  # the [n] shown in the answer, numbered in order of first use
    chunk_id: int
    document_id: uuid.UUID
    course_name: str
    filename: str
    page: int
    quote: str


@dataclass(frozen=True, slots=True)
class GroundedAnswer:
    answer: str
    found: bool
    citations: list[GroundedCitation]
    rejected: int  # citations dropped by validation; logged as a count, never as text


def _normalise(text: str) -> str:
    # PDF text and model quotes can differ in spacing and line breaks, not in words.
    return _SPACE.sub(" ", text).strip().casefold()


def _not_found(rejected: int) -> GroundedAnswer:
    return GroundedAnswer(NOT_FOUND_ANSWER, found=False, citations=[], rejected=rejected)


def ground(result: ModelAnswer, sources: Sequence[Source]) -> GroundedAnswer:
    """Validate citations and add [n] markers. O(total answer length + total source length)."""
    total = sum(len(seg.citations) for seg in result.segments)
    if result.refused:
        return _not_found(total)

    normalised: dict[int, str] = {}  # each source normalised at most once (k <= 5)
    numbers: dict[int, int] = {}  # source index -> citation number, in order of first use
    citations: list[GroundedCitation] = []
    parts: list[str] = []
    valid = 0
    for seg in result.segments:
        markers: list[int] = []
        for cite in seg.citations:
            if not 0 <= cite.index < len(sources):
                continue  # points at a chunk we never sent
            quote = _normalise(cite.cited_text)
            if cite.index not in normalised:
                normalised[cite.index] = _normalise(sources[cite.index].text)
            if not quote or quote not in normalised[cite.index]:
                continue  # quote isn't in the chunk it claims to come from
            valid += 1
            if cite.index not in numbers:
                src = sources[cite.index]
                numbers[cite.index] = len(numbers) + 1
                citations.append(
                    GroundedCitation(
                        numbers[cite.index],
                        src.chunk_id,
                        src.document_id,
                        src.course_name,
                        src.filename,
                        src.page,
                        cite.cited_text.strip(),
                    )
                )
            if numbers[cite.index] not in markers:
                markers.append(numbers[cite.index])
        parts.append(seg.text + (" " + "".join(f"[{n}]" for n in markers) if markers else ""))

    answer = "".join(parts).strip()
    if not citations or answer == NOT_FOUND_MARKER:
        return _not_found(total - valid)
    return GroundedAnswer(answer, found=True, citations=citations, rejected=total - valid)
