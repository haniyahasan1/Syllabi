"""SQLAlchemy models. Alembic migrations (migrations/versions/) create the actual schema,
and tests/test_rls.py::test_models_match_migrations keeps the two in sync."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.embeddings import EMBEDDING_DIMENSIONS

_UUID_DEFAULT = text("gen_random_uuid()")


class Base(DeclarativeBase):
    # Deterministic constraint names, so models and migrations always agree on them.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=_UUID_DEFAULT)
    # Minimal data: the email is the only personal field we store. Always lower-cased.
    email: Mapped[str] = mapped_column(String(254), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LoginCode(Base):
    __tablename__ = "login_codes"
    # Verify looks up "newest active code for this email": one index range scan, O(log n).
    __table_args__ = (Index("ix_login_codes_email_created_at", "email", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=_UUID_DEFAULT)
    email: Mapped[str] = mapped_column(String(254))
    # HMAC-SHA256 hex digest; the code itself is never stored.
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (Index("ix_refresh_tokens_user_id", "user_id"),)  # revoke-all-sessions

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=_UUID_DEFAULT)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)  # SHA-256; O(1) lookup
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AccessToken(Base):
    """Personal access tokens for the MCP server (Milestone 6). Read-only by design: they
    are accepted only by the /mcp endpoints, never by the web app's endpoints."""

    __tablename__ = "access_tokens"
    # Settings lists a user's tokens newest first: one index range scan.
    __table_args__ = (Index("ix_access_tokens_user_id_created_at", "user_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=_UUID_DEFAULT)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(60))  # e.g. "Claude Desktop on my laptop"
    # SHA-256 of the token; the token itself is shown once and never stored. Unique index:
    # every MCP request finds its token in O(log n).
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prefix: Mapped[str] = mapped_column(String(16))  # first characters, to recognise it in a list
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        # (id, user_id) is unique so chunks and deadlines can reference BOTH columns:
        # a child row can then never point at a document owned by someone else.
        UniqueConstraint("id", "user_id"),
        CheckConstraint("status IN ('processing', 'ready', 'failed')", name="status_valid"),
        CheckConstraint(
            "extraction_status IN ('pending', 'queued', 'running', 'done', 'failed')",
            name="extraction_status_valid",
        ),
        CheckConstraint(
            "page_count IS NULL OR page_count BETWEEN 1 AND 50", name="page_count_range"
        ),
        Index("ix_documents_user_id_created_at", "user_id", "created_at"),  # paginated course list
        Index("ix_documents_user_id_sha256", "user_id", "sha256"),  # duplicate-upload check (M2)
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=_UUID_DEFAULT)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    course_name: Mapped[str] = mapped_column(String(200))
    filename: Mapped[str] = mapped_column(String(255))
    s3_key: Mapped[str] = mapped_column(String(512))
    sha256: Mapped[str | None] = mapped_column(String(64))  # set by ingestion once the file is read
    page_count: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), server_default=text("'processing'"))
    failure_reason: Mapped[str | None] = mapped_column(String(255))
    # Deadline extraction (M4): pending -> queued (manual re-run) -> running -> done | failed.
    extraction_status: Mapped[str] = mapped_column(String(16), server_default=text("'pending'"))
    # When the current run started; a run "running" for too long is treated as crashed.
    extraction_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    extraction_error: Mapped[str | None] = mapped_column(String(255))  # shown to the student
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "user_id"], ["documents.id", "documents.user_id"], ondelete="CASCADE"
        ),
        # Chunks in reading order; also the index for "all chunks of a document" (extraction, M4).
        UniqueConstraint("document_id", "chunk_index"),
        Index("ix_chunks_user_id", "user_id"),
        # HNSW: an approximate nearest-neighbour graph. Finding the closest chunks takes about
        # O(log n) hops instead of comparing the question with every chunk (O(n)).
        # Cosine distance, because Voyage vectors are normalised.
        Index(
            "ix_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        CheckConstraint("page >= 1", name="page_positive"),
    )

    # bigint identity, not UUID: chunks are the largest table, and 8-byte keys keep indexes small.
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    chunk_index: Mapped[int] = mapped_column(Integer)
    page: Mapped[int] = mapped_column(Integer)  # chunks never span pages, so this is exact
    text: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int] = mapped_column(Integer)
    # pgvector returns numpy arrays, hence Any.
    embedding: Mapped[Any | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))


class Deadline(Base):
    __tablename__ = "deadlines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "user_id"], ["documents.id", "documents.user_id"], ondelete="CASCADE"
        ),
        UniqueConstraint("document_id", "title", "due_date"),  # de-duplicates re-extractions (M4)
        # Calendar view: one index range scan per user, O(log n + d) for d deadlines.
        Index("ix_deadlines_user_id_due_date", "user_id", "due_date"),
        CheckConstraint(
            "weight_percent IS NULL OR weight_percent BETWEEN 0 AND 100", name="weight_range"
        ),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="confidence_range"),
        CheckConstraint("page >= 1", name="page_positive"),
        CheckConstraint("status IN ('unconfirmed', 'confirmed')", name="status_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=_UUID_DEFAULT)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    title: Mapped[str] = mapped_column(String(120))
    due_date: Mapped[date] = mapped_column(Date)
    weight_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    page: Mapped[int] = mapped_column(Integer)
    confidence: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16), server_default=text("'unconfirmed'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
