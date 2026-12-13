"""/documents: create an upload, list and inspect documents, delete one with all its data."""

import base64
import binascii
import logging
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select, text, tuple_

from app.config import get_settings
from app.deps import CurrentUserId, RateLimiterDep, S3Dep, UserDbDep
from app.documents.schemas import (
    CreateDocumentIn,
    CreateDocumentOut,
    DocumentOut,
    DocumentPage,
    PdfLink,
    PresignedUpload,
)
from app.ingestion.events import upload_key
from app.limits import MAX_DOCUMENTS_PER_USER, MAX_UPLOAD_BYTES
from app.models import Document
from app.ratelimit import enforce
from app.ratelimit.rules import UPLOADS_PER_USER

logger = logging.getLogger("syllabi.documents")

router = APIRouter(prefix="/documents", tags=["documents"])

UPLOAD_URL_TTL_SECONDS = 5 * 60


@router.post("", status_code=status.HTTP_201_CREATED)
def create_document(
    body: CreateDocumentIn,
    user_id: CurrentUserId,
    db: UserDbDep,
    limiter: RateLimiterDep,
    s3: S3Dep,
) -> CreateDocumentOut:
    enforce(limiter, UPLOADS_PER_USER, str(user_id))  # cheapest check first, O(1)

    # Per-user lock for this transaction: two uploads sent at once are checked one after
    # the other, so they can't both see "19 documents" and end up at 21.
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"documents:{user_id}"},
    )
    # count(*) on the (user_id, created_at) index: O(log n + d), with d <= 20.
    count = db.scalar(select(func.count()).select_from(Document).where(Document.user_id == user_id))
    if (count or 0) >= MAX_DOCUMENTS_PER_USER:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"You can have at most {MAX_DOCUMENTS_PER_USER} documents. Delete one to add another.",
        )

    doc_id = uuid.uuid4()  # chosen here so the S3 key can be stored in the same INSERT
    doc = Document(
        id=doc_id,
        user_id=user_id,
        course_name=body.course_name,
        filename=body.filename,
        s3_key=upload_key(user_id, doc_id),
    )
    db.add(doc)
    db.commit()  # also releases the advisory lock
    db.refresh(doc)  # load server defaults (status, created_at)

    # Presigned POST (not PUT) because only POST policies can cap the size: S3 itself
    # rejects anything over 10 MB or with another content type, whatever the browser claims.
    post = s3.generate_presigned_post(
        Bucket=get_settings().s3_bucket,
        Key=doc.s3_key,
        Fields={"Content-Type": "application/pdf"},
        Conditions=[
            {"Content-Type": "application/pdf"},
            ["content-length-range", 1, MAX_UPLOAD_BYTES],
        ],
        ExpiresIn=UPLOAD_URL_TTL_SECONDS,
    )
    return CreateDocumentOut(
        document=DocumentOut.model_validate(doc),
        upload=PresignedUpload(
            url=post["url"], fields=post["fields"], expires_in=UPLOAD_URL_TTL_SECONDS
        ),
    )


# --- keyset pagination ---
# The cursor is the last row's (created_at, id). "Rows older than the cursor" is an index
# range scan, so every page costs O(log n + limit). OFFSET would re-scan skipped rows.


def _encode_cursor(doc: Document) -> str:
    raw = f"{doc.created_at.isoformat()}|{doc.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        created, doc_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        return datetime.fromisoformat(created), uuid.UUID(doc_id)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid cursor") from exc


@router.get("")
def list_documents(
    user_id: CurrentUserId,
    db: UserDbDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> DocumentPage:
    query = select(Document).where(Document.user_id == user_id)
    if cursor:
        created, last_id = _decode_cursor(cursor)
        query = query.where(tuple_(Document.created_at, Document.id) < tuple_(created, last_id))
    # Fetch one extra row to learn whether another page exists, without a COUNT query.
    rows = db.scalars(
        query.order_by(Document.created_at.desc(), Document.id.desc()).limit(limit + 1)
    ).all()
    page = rows[:limit]
    return DocumentPage(
        items=[DocumentOut.model_validate(d) for d in page],
        next_cursor=_encode_cursor(page[-1]) if len(rows) > limit else None,
    )


def _get_owned(db: UserDbDep, user_id: uuid.UUID, document_id: uuid.UUID) -> Document:
    doc = db.scalars(
        select(Document).where(Document.id == document_id, Document.user_id == user_id)
    ).first()
    if doc is None:
        # Same answer for "doesn't exist" and "belongs to someone else": no id probing.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return doc


@router.get("/{document_id}")
def get_document(document_id: uuid.UUID, user_id: CurrentUserId, db: UserDbDep) -> DocumentOut:
    # The web app polls this while a card shows "Processing". Primary-key lookup: O(log n).
    return DocumentOut.model_validate(_get_owned(db, user_id, document_id))


PDF_LINK_TTL_SECONDS = 5 * 60


@router.get("/{document_id}/file")
def get_document_file(
    document_id: uuid.UUID, user_id: CurrentUserId, db: UserDbDep, s3: S3Dep
) -> PdfLink:
    """A short-lived link the PDF viewer loads straight from S3 (no file bytes pass through
    the API). Anyone holding the link can read the file until it expires, hence 5 minutes."""
    doc = _get_owned(db, user_id, document_id)
    if doc.status != "ready":
        raise HTTPException(status.HTTP_409_CONFLICT, "This document isn't ready yet.")
    url = s3.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": get_settings().s3_bucket,
            "Key": doc.s3_key,
            "ResponseContentType": "application/pdf",
        },
        ExpiresIn=PDF_LINK_TTL_SECONDS,
    )
    return PdfLink(url=url, expires_in=PDF_LINK_TTL_SECONDS)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: uuid.UUID, user_id: CurrentUserId, db: UserDbDep, s3: S3Dep
) -> None:
    doc = _get_owned(db, user_id, document_id)
    key = doc.s3_key
    db.delete(doc)  # ON DELETE CASCADE removes its chunks, vectors and deadlines too
    db.commit()
    # S3 after the database: if this fails we have an orphaned file (logged, cleaned up
    # later), never a database row pointing at a missing file.
    try:
        s3.delete_object(Bucket=get_settings().s3_bucket, Key=key)
    except Exception:
        logger.exception("could not delete PDF from S3 document_id=%s", document_id)
