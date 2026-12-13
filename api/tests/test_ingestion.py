"""Ingestion pipeline: S3 object -> validated, page-tagged, embedded chunks."""

import json
import time
import uuid

import pytest
from mypy_boto3_s3 import S3Client
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.aws import sqs_client
from app.embeddings import FakeEmbedder
from app.ingestion.events import document_ids_from_event
from app.ingestion.pipeline import ingest_document
from app.ingestion.worker import poll_once, process_event
from app.models import Chunk, Document
from tests.pdfs import make_pdf, sample_syllabus

BUCKET = "syllabi-uploads-test"


def upload(db: Session, s3: S3Client, user_id: uuid.UUID, data: bytes) -> uuid.UUID:
    """Simulate what the browser does: a Document row, then the file in S3."""
    doc_id = uuid.uuid4()
    key = f"users/{user_id}/documents/{doc_id}.pdf"
    db.execute(
        insert(Document).values(
            id=doc_id, user_id=user_id, course_name="CS 2210", filename="s.pdf", s3_key=key
        )
    )
    db.commit()
    s3.put_object(Bucket=BUCKET, Key=key, Body=data)
    return doc_id


def ingest(user_id: uuid.UUID, doc_id: uuid.UUID, s3: S3Client, embedder: FakeEmbedder) -> None:
    ingest_document(user_id, doc_id, s3=s3, bucket=BUCKET, embedder=embedder)


def load(db: Session, doc_id: uuid.UUID) -> Document:
    db.expire_all()  # read fresh values written by the pipeline's own session
    return db.scalars(select(Document).where(Document.id == doc_id)).one()


def chunks_of(db: Session, doc_id: uuid.UUID) -> list[Chunk]:
    return list(
        db.scalars(select(Chunk).where(Chunk.document_id == doc_id).order_by(Chunk.chunk_index))
    )


def object_exists(s3: S3Client, key: str) -> bool:
    return s3.list_objects_v2(Bucket=BUCKET, Prefix=key).get("KeyCount", 0) > 0


# --- happy path and acceptance criteria ---


def test_twenty_page_syllabus_becomes_ready_quickly(
    db: Session, s3: S3Client, user_id: uuid.UUID, embedder: FakeEmbedder
) -> None:
    doc_id = upload(db, s3, user_id, sample_syllabus(20))
    started = time.perf_counter()
    ingest(user_id, doc_id, s3, embedder)
    assert time.perf_counter() - started < 60

    doc = load(db, doc_id)
    assert doc.status == "ready" and doc.failure_reason is None
    assert doc.page_count == 20 and doc.sha256 is not None and len(doc.sha256) == 64

    chunks = chunks_of(db, doc_id)
    assert {c.page for c in chunks} == set(range(1, 21))  # every page is represented
    assert all(c.embedding is not None and len(c.embedding) == 1024 for c in chunks)
    assert "Assignment 3 is due on October 03" in chunks_of(db, doc_id)[2].text
    assert all(size <= 64 for size in embedder.batch_sizes)


def test_duplicate_upload_makes_zero_embedding_calls(
    db: Session, s3: S3Client, user_id: uuid.UUID, caplog: pytest.LogCaptureFixture
) -> None:
    pdf = sample_syllabus(5)
    first = upload(db, s3, user_id, pdf)
    ingest(user_id, first, s3, FakeEmbedder())

    second_embedder = FakeEmbedder()
    second = upload(db, s3, user_id, pdf)
    with caplog.at_level("INFO", logger="syllabi.ingestion"):
        ingest(user_id, second, s3, second_embedder)
    assert "chunks=5 embed_calls=0 dedup=True" in caplog.text  # real count, not -1

    assert second_embedder.batch_sizes == []  # zero calls
    assert load(db, second).status == "ready"
    copied, original = chunks_of(db, second), chunks_of(db, first)
    assert [(c.page, c.text) for c in copied] == [(c.page, c.text) for c in original]


def test_same_file_from_another_user_is_embedded_separately(
    db: Session, s3: S3Client, user_id: uuid.UUID, other_user_id: uuid.UUID
) -> None:
    # Dedup is per user: we never copy data across accounts, even for identical files.
    pdf = sample_syllabus(2)
    ingest(user_id, upload(db, s3, user_id, pdf), s3, FakeEmbedder())
    other = FakeEmbedder()
    ingest(other_user_id, upload(db, s3, other_user_id, pdf), s3, other)
    assert other.batch_sizes != []


def test_ingestion_time_grows_linearly_with_pages(
    db: Session, s3: S3Client, user_id: uuid.UUID
) -> None:
    def best_time(pages: int) -> float:
        pdf = sample_syllabus(pages)
        times = []
        for i in range(3):  # best of 3 smooths out noise
            doc_id = upload(db, s3, user_id, pdf + f"\n%{i}{pages}".encode())  # unique hash
            started = time.perf_counter()
            ingest(user_id, doc_id, s3, FakeEmbedder())
            times.append(time.perf_counter() - started)
        return min(times)

    small, large = best_time(10), best_time(40)
    # 4x the pages: linear means ~4x the time; quadratic would be ~16x. Allow generous noise.
    assert large / small < 8, f"10 pages: {small:.3f}s, 40 pages: {large:.3f}s"


# --- validation failures ---


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"hello, I am not a PDF", "isn't a PDF"),
        (make_pdf(["x"] * 51), "50 pages"),
        (make_pdf(["", ""]), "no selectable text"),
        (b"%PDF-1.7\n this is a broken pdf", "couldn't be read"),
    ],
)
def test_invalid_files_fail_with_a_reason_and_are_deleted(
    db: Session, s3: S3Client, user_id: uuid.UUID, embedder: FakeEmbedder, data: bytes, reason: str
) -> None:
    doc_id = upload(db, s3, user_id, data)
    ingest(user_id, doc_id, s3, embedder)
    doc = load(db, doc_id)
    assert doc.status == "failed"
    assert doc.failure_reason is not None and reason in doc.failure_reason
    assert embedder.batch_sizes == []
    assert not object_exists(s3, doc.s3_key)  # we don't keep files we can't use


def test_missing_upload_fails(
    db: Session, s3: S3Client, user_id: uuid.UUID, embedder: FakeEmbedder
) -> None:
    doc_id = upload(db, s3, user_id, b"")
    s3.delete_object(Bucket=BUCKET, Key=load(db, doc_id).s3_key)
    ingest(user_id, doc_id, s3, embedder)
    assert load(db, doc_id).status == "failed"


def test_embedding_outage_marks_failed_without_partial_chunks(
    db: Session, s3: S3Client, user_id: uuid.UUID
) -> None:
    class BrokenEmbedder(FakeEmbedder):
        def embed_documents(self, texts: list[str]) -> list[list[float]]:
            raise RuntimeError("provider down")

    doc_id = upload(db, s3, user_id, sample_syllabus(3))
    ingest(user_id, doc_id, s3, BrokenEmbedder())
    doc = load(db, doc_id)
    assert doc.status == "failed" and doc.failure_reason is not None
    assert chunks_of(db, doc_id) == []


# --- idempotency and isolation ---


def test_running_twice_does_not_duplicate_work(
    db: Session, s3: S3Client, user_id: uuid.UUID, embedder: FakeEmbedder
) -> None:
    doc_id = upload(db, s3, user_id, sample_syllabus(2))
    ingest(user_id, doc_id, s3, embedder)
    calls = len(embedder.batch_sizes)
    ingest(user_id, doc_id, s3, embedder)  # e.g. the same S3 event delivered twice
    assert len(embedder.batch_sizes) == calls
    count = db.scalar(select(func.count()).select_from(Chunk).where(Chunk.document_id == doc_id))
    assert count == len(chunks_of(db, doc_id))


def test_wrong_user_in_event_cannot_touch_the_document(
    db: Session, s3: S3Client, user_id: uuid.UUID, other_user_id: uuid.UUID, embedder: FakeEmbedder
) -> None:
    # RLS: processing under another user's identity can't even see the row.
    doc_id = upload(db, s3, user_id, sample_syllabus(1))
    ingest(other_user_id, doc_id, s3, embedder)
    assert load(db, doc_id).status == "processing"
    assert embedder.batch_sizes == []


# --- S3 events and the local worker ---


def test_event_parsing_accepts_only_our_upload_keys() -> None:
    user, doc = uuid.uuid4(), uuid.uuid4()
    ours = f"users/{user}/documents/{doc}.pdf"

    def record(name: str, key: str) -> dict[str, object]:
        return {"eventName": name, "s3": {"object": {"key": key}}}

    event = {
        "Records": [
            record("ObjectCreated:Post", ours),
            record("ObjectCreated:Put", "users/../etc/passwd.pdf"),  # not our key format
            record("ObjectRemoved:Delete", ours),  # not an upload
        ]
    }
    assert document_ids_from_event(event) == [(user, doc)]
    assert document_ids_from_event({"Event": "s3:TestEvent"}) == []


def test_s3_upload_event_flows_through_queue_to_worker(
    db: Session, s3: S3Client, user_id: uuid.UUID, embedder: FakeEmbedder
) -> None:
    sqs = sqs_client()
    queue_url = sqs.get_queue_url(QueueName="syllabi-ingest-test")["QueueUrl"]
    sqs.purge_queue(QueueUrl=queue_url)  # drop events left over from other tests

    doc_id = upload(db, s3, user_id, sample_syllabus(2))  # LocalStack S3 -> SQS notification

    def handle(event: dict[str, object]) -> None:
        process_event(event, s3=s3, bucket=BUCKET, embedder=embedder)

    deadline = time.monotonic() + 20
    while load(db, doc_id).status == "processing" and time.monotonic() < deadline:
        poll_once(sqs, queue_url, handle, wait_seconds=2)
    assert load(db, doc_id).status == "ready"


def test_worker_handles_sqs_message_bodies() -> None:
    seen: list[dict[str, object]] = []
    body: dict[str, object] = {"Records": []}

    class FakeSqs:
        deleted: list[str] = []

        def receive_message(self, **_: object) -> dict[str, object]:
            return {"Messages": [{"Body": json.dumps(body), "ReceiptHandle": "r1"}]}

        def delete_message(self, QueueUrl: str, ReceiptHandle: str) -> None:  # noqa: N803
            self.deleted.append(ReceiptHandle)

    fake = FakeSqs()
    assert poll_once(fake, "q", seen.append, wait_seconds=0) == 1  # type: ignore[arg-type]
    assert seen == [body] and fake.deleted == ["r1"]
