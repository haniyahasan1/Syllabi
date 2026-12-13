"""/documents API: create (presigned upload), list, get, delete."""

import uuid
from collections.abc import Callable

import httpx2 as httpx
from fastapi.testclient import TestClient
from mypy_boto3_s3 import S3Client
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.models import Chunk, Document
from tests.pdfs import sample_syllabus

Headers = Callable[[uuid.UUID], dict[str, str]]


def new_doc(
    client: TestClient, headers: dict[str, str], *, size: int = 50_000, **overrides: object
) -> httpx.Response:
    body = {
        "course_name": "CS 2210",
        "filename": "cs2210-syllabus.pdf",
        "size_bytes": size,
        "content_type": "application/pdf",
        **overrides,
    }
    return client.post("/documents", json=body, headers=headers)


def insert_docs(db: Session, user_id: uuid.UUID, n: int) -> None:
    db.execute(
        insert(Document),
        [
            {"user_id": user_id, "course_name": f"C{i}", "filename": "x.pdf", "s3_key": f"k{i}"}
            for i in range(n)
        ],
    )
    db.commit()


# --- create ---


def test_create_returns_presigned_upload(
    client: TestClient, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    response = new_doc(client, auth_headers(user_id))
    assert response.status_code == 201
    body = response.json()
    doc, upload = body["document"], body["upload"]
    assert doc["status"] == "processing" and doc["course_name"] == "CS 2210"
    # The key is built by the server from ids only: the filename never reaches S3 paths.
    assert upload["fields"]["key"] == f"users/{user_id}/documents/{doc['id']}.pdf"
    assert upload["fields"]["Content-Type"] == "application/pdf"


def test_presigned_upload_really_works(
    client: TestClient, user_id: uuid.UUID, auth_headers: Headers, s3: S3Client
) -> None:
    upload = new_doc(client, auth_headers(user_id)).json()["upload"]
    pdf = sample_syllabus(1)
    result = httpx.post(upload["url"], data=upload["fields"], files={"file": ("s.pdf", pdf)})
    assert result.status_code in (200, 204)
    stored = s3.get_object(Bucket="syllabi-uploads-test", Key=upload["fields"]["key"])
    assert stored["Body"].read() == pdf


def test_rejects_files_over_10_mb(
    client: TestClient, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    assert new_doc(client, auth_headers(user_id), size=10 * 1024 * 1024 + 1).status_code == 422


def test_rejects_non_pdf_uploads(
    client: TestClient, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    h = auth_headers(user_id)
    assert new_doc(client, h, filename="notes.docx").status_code == 422
    assert new_doc(client, h, content_type="image/png").status_code == 422
    assert new_doc(client, h, size=0).status_code == 422


def test_requires_sign_in(client: TestClient) -> None:
    assert new_doc(client, {}).status_code == 401


def test_twenty_document_cap(
    client: TestClient, user_id: uuid.UUID, auth_headers: Headers, db: Session
) -> None:
    insert_docs(db, user_id, 20)
    response = new_doc(client, auth_headers(user_id))
    assert response.status_code == 409
    assert "20" in response.json()["detail"]


def test_eleventh_upload_in_a_day_returns_429(
    client: TestClient, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    h = auth_headers(user_id)
    for _ in range(10):
        assert new_doc(client, h).status_code == 201
    response = new_doc(client, h)
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


# --- list / get ---


def test_list_is_paginated_newest_first(
    client: TestClient, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    h = auth_headers(user_id)
    for i in range(5):
        new_doc(client, h, course_name=f"Course {i}")

    page1 = client.get("/documents?limit=2", headers=h).json()
    page2 = client.get(f"/documents?limit=2&cursor={page1['next_cursor']}", headers=h).json()
    page3 = client.get(f"/documents?limit=2&cursor={page2['next_cursor']}", headers=h).json()

    names = [d["course_name"] for p in (page1, page2, page3) for d in p["items"]]
    assert names == ["Course 4", "Course 3", "Course 2", "Course 1", "Course 0"]
    assert page3["next_cursor"] is None


def test_users_only_see_their_own_documents(
    client: TestClient, user_id: uuid.UUID, other_user_id: uuid.UUID, auth_headers: Headers
) -> None:
    mine = new_doc(client, auth_headers(user_id)).json()["document"]["id"]
    theirs = client.get("/documents", headers=auth_headers(other_user_id)).json()
    assert theirs["items"] == []
    # Another user's document id looks exactly like a missing one: 404, not 403.
    assert client.get(f"/documents/{mine}", headers=auth_headers(other_user_id)).status_code == 404
    assert client.get(f"/documents/{mine}", headers=auth_headers(user_id)).status_code == 200


def test_bad_cursor_is_rejected(
    client: TestClient, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    assert client.get("/documents?cursor=garbage", headers=auth_headers(user_id)).status_code == 400


# --- delete ---


def test_delete_removes_row_chunks_and_pdf(
    client: TestClient, user_id: uuid.UUID, auth_headers: Headers, db: Session, s3: S3Client
) -> None:
    h = auth_headers(user_id)
    created = new_doc(client, h).json()
    doc_id, key = created["document"]["id"], created["upload"]["fields"]["key"]
    s3.put_object(Bucket="syllabi-uploads-test", Key=key, Body=b"%PDF-1.4 test")
    db.execute(
        insert(Chunk).values(
            user_id=user_id, document_id=doc_id, chunk_index=0, page=1, text="x", token_count=1
        )
    )
    db.commit()

    assert client.delete(f"/documents/{doc_id}", headers=h).status_code == 204
    assert db.scalar(select(Document.id).where(Document.id == doc_id)) is None
    assert db.scalar(select(Chunk.id).where(Chunk.document_id == doc_id)) is None
    assert s3.list_objects_v2(Bucket="syllabi-uploads-test", Prefix=key).get("KeyCount") == 0


def test_cannot_delete_another_users_document(
    client: TestClient, user_id: uuid.UUID, other_user_id: uuid.UUID, auth_headers: Headers
) -> None:
    doc_id = new_doc(client, auth_headers(user_id)).json()["document"]["id"]
    response = client.delete(f"/documents/{doc_id}", headers=auth_headers(other_user_id))
    assert response.status_code == 404
