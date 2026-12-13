"""Endpoints the web app needs (Milestone 5): deadline edits, .ics export, PDF links,
data download, account deletion, plus the dev/test-only fake AI and file email backends."""

import json
import uuid
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mypy_boto3_s3 import S3Client
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.ai_fakes import FakeAnswerer, FakeExtractor
from app.ask.retrieval import Source
from app.config import Settings
from app.email import FileEmailSender
from app.extraction.agent import DocChunk, ExtractionContext, ToolOutcome
from app.extraction.validation import Term
from app.models import Chunk, Deadline, Document, LoginCode, RefreshToken, User
from tests.test_extraction import ScriptedExtractor, call, extract, seed_document

Headers = Callable[[uuid.UUID], dict[str, str]]
BUCKET = "syllabi-uploads-test"


def seeded_deadlines(db: Session, user_id: uuid.UUID, course: str = "CS 2210") -> uuid.UUID:
    doc_id = seed_document(db, user_id, course=course)
    extract(
        user_id,
        doc_id,
        ScriptedExtractor(
            [
                call(),  # Midterm exam, 2027-03-03, 25%, page 2
                call("Final exam", "2027-04-28", 35, page=3, confidence=0.6),
            ]
        ),
    )
    return doc_id


def deadline_id(db: Session, title: str) -> uuid.UUID:
    return db.scalars(select(Deadline.id).where(Deadline.title == title)).one()


# --- PATCH / DELETE /deadlines/{id} ---


def test_confirm_a_deadline(
    client: TestClient, db: Session, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    seeded_deadlines(db, user_id)
    final = deadline_id(db, "Final exam")

    r = client.patch(
        f"/deadlines/{final}", headers=auth_headers(user_id), json={"status": "confirmed"}
    )

    assert r.status_code == 200
    body = r.json()
    assert (body["status"], body["needs_review"], body["course_name"]) == (
        "confirmed",
        False,
        "CS 2210",
    )


def test_edit_a_deadline(
    client: TestClient, db: Session, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    seeded_deadlines(db, user_id)
    midterm = deadline_id(db, "Midterm exam")

    r = client.patch(
        f"/deadlines/{midterm}",
        headers=auth_headers(user_id),
        json={
            "title": "  Midterm  exam (room 101) ",
            "due_date": "2027-03-04",
            "weight_percent": None,
        },
    )

    assert r.status_code == 200
    body = r.json()
    assert (body["title"], body["due_date"], body["weight_percent"]) == (
        "Midterm exam (room 101)",
        "2027-03-04",
        None,
    )
    assert body["status"] == "unconfirmed"  # editing alone doesn't confirm


@pytest.mark.parametrize(
    "bad",
    [
        {"title": ""},
        {"title": "x" * 121},
        {"weight_percent": 101},
        {"weight_percent": -5},
        {"due_date": "2027-02-30"},
        {"due_date": "1999-01-01"},
        {"status": "done"},
        {"page": 1},  # the source page can't be edited
    ],
)
def test_invalid_edits_are_rejected(
    client: TestClient,
    db: Session,
    user_id: uuid.UUID,
    auth_headers: Headers,
    bad: dict[str, object],
) -> None:
    seeded_deadlines(db, user_id)
    midterm = deadline_id(db, "Midterm exam")
    r = client.patch(f"/deadlines/{midterm}", headers=auth_headers(user_id), json=bad)
    assert r.status_code == 422


def test_edit_that_duplicates_another_deadline_is_a_conflict(
    client: TestClient, db: Session, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    seeded_deadlines(db, user_id)
    midterm = deadline_id(db, "Midterm exam")
    r = client.patch(
        f"/deadlines/{midterm}",
        headers=auth_headers(user_id),
        json={"title": "Final exam", "due_date": "2027-04-28"},
    )
    assert r.status_code == 409


def test_delete_a_deadline(
    client: TestClient, db: Session, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    seeded_deadlines(db, user_id)
    midterm = deadline_id(db, "Midterm exam")

    assert client.delete(f"/deadlines/{midterm}", headers=auth_headers(user_id)).status_code == 204

    titles = [
        i["title"] for i in client.get("/deadlines", headers=auth_headers(user_id)).json()["items"]
    ]
    assert titles == ["Final exam"]


def test_other_users_deadlines_cannot_be_changed(
    client: TestClient,
    db: Session,
    user_id: uuid.UUID,
    other_user_id: uuid.UUID,
    auth_headers: Headers,
) -> None:
    seeded_deadlines(db, user_id)
    midterm = deadline_id(db, "Midterm exam")
    h = auth_headers(other_user_id)

    assert (
        client.patch(f"/deadlines/{midterm}", headers=h, json={"status": "confirmed"}).status_code
        == 404
    )
    assert client.delete(f"/deadlines/{midterm}", headers=h).status_code == 404
    assert client.patch(f"/deadlines/{midterm}", json={"status": "confirmed"}).status_code == 401


# --- GET /deadlines/export.ics ---


def test_ics_export_has_one_all_day_event_per_deadline(
    client: TestClient,
    db: Session,
    user_id: uuid.UUID,
    other_user_id: uuid.UUID,
    auth_headers: Headers,
) -> None:
    seeded_deadlines(db, user_id)
    seeded_deadlines(db, other_user_id, course="SECRET 999")

    r = client.get("/deadlines/export.ics", headers=auth_headers(user_id))

    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/calendar")
    assert "attachment" in r.headers["content-disposition"]
    text = r.text
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert text.count("BEGIN:VEVENT") == 2
    assert "DTSTART;VALUE=DATE:20270303\r\n" in text
    assert "DTEND;VALUE=DATE:20270304\r\n" in text  # all-day events end the next day
    assert "SUMMARY:CS 2210: Midterm exam\r\n" in text
    assert "SECRET" not in text
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))  # RFC 5545 folding


def test_ics_escapes_special_characters(
    client: TestClient, db: Session, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    doc_id = seed_document(db, user_id, course="CS, 2210")
    extract(user_id, doc_id, ScriptedExtractor([call("Quiz; part 1, \\ review")]))

    text = client.get("/deadlines/export.ics", headers=auth_headers(user_id)).text

    assert "SUMMARY:CS\\, 2210: Quiz\\; part 1\\, \\\\ review\r\n" in text


# --- GET /documents/{id}/file ---


def test_pdf_link_is_a_short_lived_presigned_url(
    client: TestClient,
    db: Session,
    s3: S3Client,
    user_id: uuid.UUID,
    other_user_id: uuid.UUID,
    auth_headers: Headers,
) -> None:
    doc_id = seed_document(db, user_id)
    key = db.scalars(select(Document.s3_key).where(Document.id == doc_id)).one()
    s3.put_object(Bucket=BUCKET, Key=key, Body=b"%PDF-1.4 test")

    r = client.get(f"/documents/{doc_id}/file", headers=auth_headers(user_id))

    assert r.status_code == 200
    body = r.json()
    assert body["expires_in"] == 300
    import httpx2 as httpx

    fetched = httpx.get(body["url"])
    assert fetched.status_code == 200 and fetched.content == b"%PDF-1.4 test"
    assert (
        client.get(f"/documents/{doc_id}/file", headers=auth_headers(other_user_id)).status_code
        == 404
    )


def test_pdf_link_needs_a_ready_document(
    client: TestClient, db: Session, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    doc_id = seed_document(db, user_id, status="processing")
    assert client.get(f"/documents/{doc_id}/file", headers=auth_headers(user_id)).status_code == 409


# --- GET /me/export and DELETE /me ---


def test_data_export_contains_everything_and_only_mine(
    client: TestClient,
    db: Session,
    user_id: uuid.UUID,
    other_user_id: uuid.UUID,
    auth_headers: Headers,
) -> None:
    doc_id = seeded_deadlines(db, user_id)
    seeded_deadlines(db, other_user_id, course="SECRET 999")

    r = client.get("/me/export", headers=auth_headers(user_id))

    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert data["account"]["email"] == "maya@example.edu"
    [doc] = data["documents"]
    assert doc["id"] == str(doc_id) and doc["course_name"] == "CS 2210"
    assert [c["page"] for c in doc["chunks"]] == [1, 2, 3]
    assert "embedding" not in doc["chunks"][0]  # vectors aren't personal data, and are huge
    assert {d["title"] for d in doc["deadlines"]} == {"Midterm exam", "Final exam"}
    assert "SECRET" not in r.text


def test_data_export_is_rate_limited(
    client: TestClient, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    h = auth_headers(user_id)
    for _ in range(5):
        assert client.get("/me/export", headers=h).status_code == 200
    r = client.get("/me/export", headers=h)
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_account_deletion_removes_everything(
    client: TestClient,
    db: Session,
    s3: S3Client,
    user_id: uuid.UUID,
    other_user_id: uuid.UUID,
    auth_headers: Headers,
) -> None:
    doc_id = seeded_deadlines(db, user_id)
    seeded_deadlines(db, other_user_id, course="KEEP ME")
    prefix = f"users/{user_id}/"
    for key in (f"{prefix}documents/{doc_id}.pdf", f"{prefix}documents/{uuid.uuid4()}.pdf"):
        s3.put_object(Bucket=BUCKET, Key=key, Body=b"%PDF-1.4")
    db.execute(
        insert(LoginCode).values(
            email="maya@example.edu",
            code_hash="x" * 64,
            expires_at=func.now(),
        )
    )
    db.commit()

    r = client.delete("/me", headers=auth_headers(user_id))

    assert r.status_code == 204
    assert "syllabi_refresh" in r.headers.get("set-cookie", "")  # cookie cleared
    db.expire_all()
    assert db.get(User, user_id) is None
    for model in (Document, Chunk, Deadline, RefreshToken):
        assert (
            db.scalar(select(func.count()).select_from(model).where(model.user_id == user_id)) == 0
        )
    assert (
        db.scalar(
            select(func.count()).select_from(LoginCode).where(LoginCode.email == "maya@example.edu")
        )
        == 0
    )
    assert s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix).get("KeyCount") == 0
    # The other user is untouched.
    assert (
        db.scalar(
            select(func.count()).select_from(Deadline).where(Deadline.user_id == other_user_id)
        )
        == 2
    )
    # The old access token no longer works.
    assert client.get("/auth/me", headers=auth_headers(user_id)).status_code == 401


# --- dev/test-only backends ---


def test_file_email_sender_writes_masked_codes(tmp_path: Path) -> None:
    outbox = tmp_path / "outbox.jsonl"
    sender = FileEmailSender(outbox)
    sender.send_login_code("maya@example.edu", "123456")
    sender.send_login_code("sam@example.edu", "654321")

    lines = [json.loads(line) for line in outbox.read_text().splitlines()]
    assert lines == [
        {"to": "m***@example.edu", "code": "123456"},
        {"to": "s***@example.edu", "code": "654321"},
    ]


def test_fake_ai_and_file_email_are_refused_in_production() -> None:
    base = {"app_env": "prod", "jwt_secret": "p" * 40}
    with pytest.raises(ValueError, match="AI_BACKEND"):
        Settings(**base, ai_backend="fake")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="EMAIL_BACKEND"):
        Settings(**base, email_backend="file")  # type: ignore[arg-type]


def test_pasted_api_keys_are_trimmed() -> None:
    settings = Settings(
        jwt_secret="p" * 40,
        anthropic_api_key="  sk-ant-example\n",
        voyage_api_key=" \n",
    )
    assert settings.anthropic_api_key is not None
    assert settings.anthropic_api_key.get_secret_value() == "sk-ant-example"
    assert settings.voyage_api_key is None  # blank counts as not set


def test_fake_answerer_quotes_and_cites_the_best_sentence() -> None:
    sources = [
        Source(1, uuid.uuid4(), "CS 2210", "cs.pdf", 1, "Office hours are on Tuesdays.", 0.1),
        Source(
            2,
            uuid.uuid4(),
            "CS 2210",
            "cs.pdf",
            3,
            "Grading is listed elsewhere. The midterm exam is on March 3.",
            0.2,
        ),
    ]
    result = FakeAnswerer().answer("When is the midterm exam?", sources)
    [segment] = result.segments
    assert segment.text == "The midterm exam is on March 3."
    assert [(c.index, c.cited_text) for c in segment.citations] == [
        (1, "The midterm exam is on March 3.")
    ]

    nothing = FakeAnswerer().answer("Who won the world cup?", sources)
    assert [s.citations for s in nothing.segments] == [[]]


def test_fake_extractor_saves_each_dated_item() -> None:
    chunks = [
        DocChunk(1, "Assignment 1 is due on February 5, 2027. Office hours are on Tuesdays."),
        DocChunk(2, "The midterm exam is on March 3, 2027 in the gym."),
    ]
    context = ExtractionContext("CS 2210", "cs.pdf", 2, Term(date(2027, 1, 1), date(2027, 5, 1)))
    seen: list[dict[str, object]] = []

    def handle(raw: object) -> ToolOutcome:
        seen.append(dict(raw))  # type: ignore[call-overload]
        return ToolOutcome(True, "Saved.")

    FakeExtractor().run(chunks, context, handle)

    assert [(s["title"], s["due_date"], s["page"]) for s in seen] == [
        ("Assignment 1", "2027-02-05", 1),
        ("The midterm exam", "2027-03-03", 2),
    ]
