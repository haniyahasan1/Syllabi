"""Acceptance: a user cannot read (or write) another user's rows.

These queries deliberately omit `WHERE user_id = ...`: they prove row-level security
blocks access on its own, as the second layer behind the app's own filters.
"""

import uuid
from dataclasses import dataclass
from datetime import date

import pytest
from alembic import command
from sqlalchemy import insert, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.db import get_sessionmaker, user_session
from app.models import Chunk, Deadline, Document, User
from tests.conftest import alembic_config

RLS_TABLES = ["documents", "chunks", "deadlines"]


@dataclass
class Seed:
    user_a: uuid.UUID
    user_b: uuid.UUID
    doc_a: uuid.UUID
    doc_b: uuid.UUID


def _add_user_with_data(s: Session, email: str) -> tuple[uuid.UUID, uuid.UUID]:
    user_id = s.execute(insert(User).values(email=email).returning(User.id)).scalar_one()
    doc_id = s.execute(
        insert(Document)
        .values(user_id=user_id, course_name="CS 2210", filename="s.pdf", s3_key=f"{user_id}/s")
        .returning(Document.id)
    ).scalar_one()
    s.execute(
        insert(Chunk).values(
            user_id=user_id,
            document_id=doc_id,
            chunk_index=0,
            page=1,
            text="Midterm",
            token_count=1,
        )
    )
    s.execute(
        insert(Deadline).values(
            user_id=user_id,
            document_id=doc_id,
            title="Midterm",
            due_date=date(2027, 3, 1),
            page=1,
            confidence=0.9,
        )
    )
    return user_id, doc_id


@pytest.fixture
def seed(db: Session) -> Seed:
    """Users A and B, each with one document, chunk and deadline (created as admin)."""
    user_a, doc_a = _add_user_with_data(db, "a@example.edu")
    user_b, doc_b = _add_user_with_data(db, "b@example.edu")
    db.commit()
    return Seed(user_a, user_b, doc_a, doc_b)


@pytest.mark.parametrize("table", RLS_TABLES)
def test_user_sees_only_their_own_rows(seed: Seed, table: str) -> None:
    with user_session(seed.user_a) as s:
        owners = s.execute(text(f"SELECT user_id FROM {table}")).scalars().all()  # noqa: S608
    assert owners == [seed.user_a]


@pytest.mark.parametrize("table", RLS_TABLES)
def test_app_role_without_a_user_sees_nothing(seed: Seed, table: str) -> None:
    # Fail closed: if code forgets to set the user, it gets zero rows, not everyone's rows.
    with get_sessionmaker()() as s:
        s.execute(text("SET LOCAL ROLE syllabi_app"))
        count = s.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()  # noqa: S608
    assert count == 0


def test_cannot_insert_rows_owned_by_another_user(seed: Seed) -> None:
    with user_session(seed.user_a) as s, pytest.raises(DBAPIError, match="row-level security"):
        s.execute(
            insert(Document).values(
                user_id=seed.user_b, course_name="x", filename="x.pdf", s3_key="x"
            )
        )


def test_cannot_update_or_delete_another_users_rows(seed: Seed, db: Session) -> None:
    with user_session(seed.user_a) as s:
        s.execute(update(Document).where(Document.id == seed.doc_b).values(course_name="hacked"))
        s.execute(text("DELETE FROM deadlines WHERE document_id = :d"), {"d": seed.doc_b})
        s.commit()
    # Check as admin that B's data is untouched.
    assert db.scalar(select(Document.course_name).where(Document.id == seed.doc_b)) == "CS 2210"
    assert db.scalar(select(Deadline.id).where(Deadline.document_id == seed.doc_b)) is not None


def test_user_scope_survives_commit(seed: Seed) -> None:
    # The scope is per transaction; it must be re-applied to the next one automatically.
    with user_session(seed.user_a) as s:
        s.execute(select(Document.id)).all()
        s.commit()
        owners = s.scalars(select(Document.user_id)).all()
    assert owners == [seed.user_a]


def test_chunk_cannot_point_at_another_users_document(seed: Seed, db: Session) -> None:
    # Even the admin role can't link A's chunk to B's document: the composite FK forbids it.
    with pytest.raises(IntegrityError):
        db.execute(
            insert(Chunk).values(
                user_id=seed.user_a,
                document_id=seed.doc_b,
                chunk_index=1,
                page=1,
                text="x",
                token_count=1,
            )
        )


def test_models_match_migrations() -> None:
    # Fails if the SQLAlchemy models and the Alembic migrations ever drift apart.
    command.check(alembic_config())
