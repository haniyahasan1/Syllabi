"""Index one uploaded PDF: validate -> hash -> (copy duplicate | parse -> chunk -> embed) -> store.

Every step is a single pass, so total work is O(n) in the PDF's pages. The document row
moves Processing -> Ready, or Processing -> Failed with a reason the student can act on.
"""

import hashlib
import io
import logging
import time
import uuid
from dataclasses import dataclass

from mypy_boto3_s3 import S3Client
from pypdf import PasswordType, PdfReader
from sqlalchemy import Uuid, insert, literal, select, update
from sqlalchemy.orm import Session

from app.db import user_session
from app.embeddings import Embedder, embed_in_batches
from app.ingestion.chunking import chunk_pages
from app.limits import MAX_PAGES, MAX_UPLOAD_BYTES
from app.models import Chunk, Document

logger = logging.getLogger("syllabi.ingestion")

EMBED_BATCH_SIZE = 64
GENERIC_FAILURE = "Something went wrong while indexing this PDF. Delete it and try again."


class IngestionError(Exception):
    """A problem with the file itself. `reason` is shown on the course card."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class _Stats:
    chunks: int
    embed_calls: int
    deduplicated: bool


def ingest_document(
    user_id: uuid.UUID,
    document_id: uuid.UUID,
    *,
    s3: S3Client,
    bucket: str,
    embedder: Embedder,
) -> None:
    """Safe to call more than once for the same document (S3 and SQS may deliver twice)."""
    # user_session: RLS limits this transaction to the owner's rows, so a forged event
    # naming the wrong user simply finds nothing.
    with user_session(user_id) as db:
        doc = db.scalars(
            select(Document)
            .where(Document.id == document_id, Document.user_id == user_id)
            # Claim the row. A second worker handling a duplicate event skips it instead
            # of waiting, and the status check below makes repeats a no-op.
            .with_for_update(skip_locked=True)
        ).first()
        if doc is None or doc.status != "processing":
            return

        started = time.perf_counter()
        try:
            stats = _index(db, doc, s3, bucket, embedder)
        except IngestionError as exc:
            doc.status, doc.failure_reason = "failed", exc.reason
            db.commit()
            _delete_quietly(s3, bucket, doc.s3_key)  # don't keep files we can't use
            logger.info("ingestion rejected document_id=%s", document_id)
            return
        except Exception:
            # Unexpected (provider outage, bug). Roll back so no partial chunks survive,
            # then record the failure. The traceback has ids, never document text.
            logger.exception("ingestion crashed document_id=%s", document_id)
            db.rollback()
            db.execute(
                update(Document)
                .where(Document.id == document_id, Document.user_id == user_id)
                .values(status="failed", failure_reason=GENERIC_FAILURE)
            )
            db.commit()
            return

        doc.status, doc.failure_reason = "ready", None
        db.commit()  # chunks and the Ready status become visible together, or not at all
        logger.info(
            "ingested document_id=%s pages=%s chunks=%d embed_calls=%d dedup=%s ms=%d",
            document_id,
            doc.page_count,
            stats.chunks,
            stats.embed_calls,
            stats.deduplicated,
            (time.perf_counter() - started) * 1000,
        )


def _index(db: Session, doc: Document, s3: S3Client, bucket: str, embedder: Embedder) -> _Stats:
    """All validation happens before any chunk is written, so an IngestionError never
    leaves partial data behind."""
    data = _download(s3, bucket, doc.s3_key)

    # PDF signature ("magic bytes"). The spec allows it anywhere in the first 1 KB.
    if b"%PDF-" not in data[:1024]:
        raise IngestionError("This file isn't a PDF. Upload a .pdf file.")

    doc.sha256 = hashlib.sha256(data).hexdigest()  # one pass over the bytes
    reader = _open_pdf(data)
    page_count = len(reader.pages)  # read from the PDF's index: O(1), before any parsing
    if page_count == 0:
        raise IngestionError("This PDF couldn't be read (it has no pages).")
    if page_count > MAX_PAGES:
        raise IngestionError(f"This PDF has {page_count} pages; the limit is {MAX_PAGES} pages.")
    doc.page_count = page_count

    # Duplicate of a file this user already indexed? Copy its chunks and vectors in one
    # INSERT ... SELECT: zero embedding calls. Uses the (user_id, sha256) index.
    source_id = db.scalar(
        select(Document.id)
        .where(
            Document.user_id == doc.user_id,
            Document.sha256 == doc.sha256,
            Document.status == "ready",
            Document.id != doc.id,
        )
        .limit(1)
    )
    if source_id is not None:
        copied = db.execute(
            insert(Chunk)
            # SQLAlchemy only keeps an INSERT's row count when asked; used for the log line.
            .execution_options(preserve_rowcount=True)
            .from_select(
                [
                    "user_id",
                    "document_id",
                    "chunk_index",
                    "page",
                    "text",
                    "token_count",
                    "embedding",
                ],
                select(
                    Chunk.user_id,
                    literal(doc.id, Uuid),
                    Chunk.chunk_index,
                    Chunk.page,
                    Chunk.text,
                    Chunk.token_count,
                    Chunk.embedding,
                ).where(Chunk.document_id == source_id, Chunk.user_id == doc.user_id),
            )
        )
        return _Stats(chunks=copied.rowcount, embed_calls=0, deduplicated=True)  # type: ignore[attr-defined]

    try:
        pages = [page.extract_text() or "" for page in reader.pages]  # one pass over pages
    except Exception as exc:
        raise IngestionError(
            "This PDF couldn't be read. Try re-saving or re-exporting it."
        ) from exc

    chunks = chunk_pages(pages)
    if not chunks:
        raise IngestionError(
            "This PDF has no selectable text (it may be a scan). Upload a text-based version."
        )

    vectors = embed_in_batches(embedder, [c.text for c in chunks], EMBED_BATCH_SIZE)
    # One multi-row INSERT (SQLAlchemy batches the rows into a single statement).
    db.execute(
        insert(Chunk),
        [
            {
                "user_id": doc.user_id,
                "document_id": doc.id,
                "chunk_index": c.index,
                "page": c.page,
                "text": c.text,
                "token_count": c.token_count,
                "embedding": v,
            }
            for c, v in zip(chunks, vectors, strict=True)
        ],
    )
    return _Stats(
        chunks=len(chunks),
        embed_calls=-(-len(chunks) // EMBED_BATCH_SIZE),  # ceil division
        deduplicated=False,
    )


def _download(s3: S3Client, bucket: str, key: str) -> bytes:
    try:
        body = s3.get_object(Bucket=bucket, Key=key)["Body"]
    except s3.exceptions.NoSuchKey as exc:
        raise IngestionError("We couldn't find the uploaded file. Try uploading again.") from exc
    # Read at most one byte past the limit: enough to detect oversize without loading more.
    data = body.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise IngestionError("This file is larger than 10 MB.")
    return data


def _open_pdf(data: bytes) -> PdfReader:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and reader.decrypt("") == PasswordType.NOT_DECRYPTED:
            raise IngestionError("This PDF is password-protected. Upload an unlocked copy.")
        return reader
    except IngestionError:
        raise
    except Exception as exc:  # pypdf raises many types for malformed files
        raise IngestionError(
            "This PDF couldn't be read. Try re-saving or re-exporting it."
        ) from exc


def _delete_quietly(s3: S3Client, bucket: str, key: str) -> None:
    try:
        s3.delete_object(Bucket=bucket, Key=key)
    except Exception:
        logger.warning("could not delete rejected upload")
