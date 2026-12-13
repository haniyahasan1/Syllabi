"""Unit tests for the scoring rules and for the dataset itself (no database, no model)."""

import re
from datetime import date

from dataset import QUESTIONS, SYLLABI, ExpectedDeadline, Question
from metrics import (
    AnswerResult,
    CitedPage,
    Extracted,
    citation_accuracy,
    not_found_accuracy,
    score_extraction,
    total,
)

Q = Question("When is the midterm?", "CS 1300", (2, 3))
NONE = Question("What is the parking policy?")


def result(
    q: Question, found: bool, *cites: tuple[str, int], error: str | None = None
) -> AnswerResult:
    return AnswerResult(q, found, tuple(CitedPage(c, p) for c, p in cites), error)


# --- answers ---


def test_answer_is_correct_when_any_citation_is_on_an_expected_page() -> None:
    assert result(Q, True, ("CS 1300", 3)).correct
    assert result(Q, True, ("CS 1300", 1), ("CS 1300", 2)).correct


def test_answer_is_wrong_for_wrong_page_wrong_course_no_citation_or_not_found() -> None:
    assert not result(Q, True, ("CS 1300", 1)).correct
    assert not result(Q, True, ("ECON 2100", 2)).correct
    assert not result(Q, True).correct
    assert not result(Q, False).correct


def test_unanswerable_is_correct_only_when_not_found() -> None:
    assert result(NONE, False).correct
    assert not result(NONE, True, ("CS 1300", 1)).correct


def test_pipeline_errors_count_as_wrong() -> None:
    assert not result(NONE, False, error="busy").correct
    assert not result(Q, True, ("CS 1300", 2), error="busy").correct


def test_accuracies_count_each_kind_separately() -> None:
    results = [
        result(Q, True, ("CS 1300", 2)),
        result(Q, True, ("CS 1300", 9)),
        result(NONE, False),
        result(NONE, True, ("CS 1300", 1)),
        result(NONE, False),
    ]
    assert (citation_accuracy(results).hits, citation_accuracy(results).total) == (1, 2)
    assert str(not_found_accuracy(results)) == "66.7% (2/3)"


# --- extraction ---

EXPECTED = (
    ExpectedDeadline(("assignment", "1"), date(2027, 9, 17), 5),
    ExpectedDeadline(("midterm",), date(2027, 10, 13), 20),
    ExpectedDeadline(("assignment", "2"), date(2027, 10, 1), None),
)


def test_extraction_matches_by_date_and_keywords() -> None:
    score = score_extraction(
        "CS 1300",
        EXPECTED,
        [
            Extracted("Assignment 1 (Python basics)", date(2027, 9, 17), 5),
            Extracted("MIDTERM exam", date(2027, 10, 13), 25),  # weight wrong
            Extracted("Assignment 2", date(2027, 10, 2), None),  # date wrong: no match
        ],
    )
    assert (score.matched, score.expected, score.extracted) == (2, 3, 3)
    assert [m.keywords for m in score.missed] == [("assignment", "2")]
    assert [e.title for e in score.extra] == ["Assignment 2"]
    assert (score.weights_right, score.weights_known) == (1, 2)


def test_a_duplicate_counts_against_precision_not_twice_for_recall() -> None:
    score = score_extraction(
        "CS 1300",
        EXPECTED[:1],
        [
            Extracted("Assignment 1", date(2027, 9, 17), 5),
            Extracted("Assignment 1 submission", date(2027, 9, 17), 5),
        ],
    )
    assert str(score.recall) == "100.0% (1/1)"
    assert str(score.precision) == "50.0% (1/2)"


def test_totals_add_up_across_syllabi() -> None:
    a = score_extraction("A", EXPECTED, [Extracted("Assignment 1", date(2027, 9, 17), 5)])
    b = score_extraction("B", EXPECTED[1:2], [Extracted("Midterm", date(2027, 10, 13), 20)])
    recall, precision, weights = total([a, b])
    assert (recall.hits, recall.total) == (2, 4)
    assert (precision.hits, precision.total) == (2, 2)
    assert (weights.hits, weights.total) == (2, 2)


# --- the dataset matches the spec and is internally consistent ---


def test_dataset_size_matches_the_spec() -> None:
    assert len(SYLLABI) == 5
    assert len(QUESTIONS) == 40
    assert sum(not q.answerable for q in QUESTIONS) == 8


def test_every_answerable_question_points_at_a_real_page_of_a_real_course() -> None:
    pages = {s.course: len(s.pages) for s in SYLLABI}
    for q in QUESTIONS:
        if q.answerable:
            assert q.course in pages, q.text
            assert q.pages and all(1 <= p <= pages[q.course] for p in q.pages), q.text


def test_expected_deadlines_fall_inside_the_term_and_weekdays_are_right() -> None:
    weekday = re.compile(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,? (\w+) (\d{1,2})\b")
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    months = {m: i for i, m in enumerate(names, start=1)}
    for s in SYLLABI:
        start, end = s.term
        assert all(start <= d.due <= end for d in s.deadlines), s.course
        # Every "Friday, March 3" / "Fri Sep 24" in the text names the right weekday.
        for text in s.pages:
            for day, month, num in weekday.findall(text):
                if month[:3] not in months:
                    continue
                year = start.year if months[month[:3]] >= start.month else end.year
                actual = date(year, months[month[:3]], int(num)).strftime("%a")
                assert actual == day[:3], f"{s.course}: {day} {month} {num} is a {actual}"
