"""Scoring: citation accuracy, not-found accuracy, extraction precision and recall.

Pure functions over plain data, so they're unit-tested without a database or a model.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from dataset import ExpectedDeadline, Question

# Quality bars, shared by run.py (in-process) and cluster.py (over HTTP).
CITATION_THRESHOLD = 0.85
RECALL_THRESHOLD = 0.90

# --- answers ---


@dataclass(frozen=True, slots=True)
class CitedPage:
    course: str
    page: int


@dataclass(frozen=True, slots=True)
class AnswerResult:
    question: Question
    found: bool
    citations: tuple[CitedPage, ...]
    error: str | None = None  # the pipeline failed (busy, timeout): scored as wrong

    @property
    def correct(self) -> bool:
        """Answerable: found, with at least one citation on an expected page of the expected
        course. Unanswerable: reported as not found."""
        if self.error is not None:
            return False
        q = self.question
        if not q.answerable:
            return not self.found
        return self.found and any(
            c.course == q.course and c.page in q.pages for c in self.citations
        )


@dataclass(frozen=True, slots=True)
class Ratio:
    hits: int
    total: int

    @property
    def value(self) -> float:
        return self.hits / self.total if self.total else 1.0

    def __str__(self) -> str:
        if not self.total:
            return "n/a (nothing to score)"
        return f"{self.value:.1%} ({self.hits}/{self.total})"


def citation_accuracy(results: Iterable[AnswerResult]) -> Ratio:
    answerable = [r for r in results if r.question.answerable]
    return Ratio(sum(r.correct for r in answerable), len(answerable))


def not_found_accuracy(results: Iterable[AnswerResult]) -> Ratio:
    unanswerable = [r for r in results if not r.question.answerable]
    return Ratio(sum(r.correct for r in unanswerable), len(unanswerable))


# --- extraction ---


@dataclass(frozen=True, slots=True)
class Extracted:
    title: str
    due: date
    weight: float | None


@dataclass(frozen=True, slots=True)
class ExtractionScore:
    course: str
    matched: int  # expected deadlines found (true positives)
    expected: int
    extracted: int
    weights_right: int  # matched deadlines whose weight is right, of those with a known weight
    weights_known: int
    missed: tuple[ExpectedDeadline, ...]
    extra: tuple[Extracted, ...]  # extracted but not expected (false positives)

    @property
    def recall(self) -> Ratio:
        return Ratio(self.matched, self.expected)

    @property
    def precision(self) -> Ratio:
        return Ratio(self.matched, self.extracted)


def _matches(expected: ExpectedDeadline, got: Extracted) -> bool:
    title = got.title.casefold()
    return all(k.casefold() in title for k in expected.keywords)


def score_extraction(
    course: str, expected: Sequence[ExpectedDeadline], extracted: Sequence[Extracted]
) -> ExtractionScore:
    """One-to-one matching: an extracted deadline can satisfy one expected deadline, so a
    duplicate counts against precision. Extracted deadlines are bucketed by date, and each
    expected deadline only scans its own date's bucket: O(E + X) for typical syllabi."""
    by_date: defaultdict[date, list[Extracted]] = defaultdict(list)
    for got in extracted:
        by_date[got.due].append(got)

    used: set[int] = set()  # id() of matched extracted items
    missed: list[ExpectedDeadline] = []
    weights_right = weights_known = 0
    for want in expected:
        hit = next(
            (g for g in by_date.get(want.due, []) if id(g) not in used and _matches(want, g)),
            None,
        )
        if hit is None:
            missed.append(want)
            continue
        used.add(id(hit))
        if want.weight is not None:
            weights_known += 1
            weights_right += hit.weight is not None and abs(hit.weight - want.weight) < 0.01

    return ExtractionScore(
        course=course,
        matched=len(expected) - len(missed),
        expected=len(expected),
        extracted=len(extracted),
        weights_right=weights_right,
        weights_known=weights_known,
        missed=tuple(missed),
        extra=tuple(g for g in extracted if id(g) not in used),
    )


def total(scores: Iterable[ExtractionScore]) -> tuple[Ratio, Ratio, Ratio]:
    """(recall, precision, weight accuracy) across every syllabus."""
    scores = list(scores)
    return (
        Ratio(sum(s.matched for s in scores), sum(s.expected for s in scores)),
        Ratio(sum(s.matched for s in scores), sum(s.extracted for s in scores)),
        Ratio(sum(s.weights_right for s in scores), sum(s.weights_known for s in scores)),
    )
