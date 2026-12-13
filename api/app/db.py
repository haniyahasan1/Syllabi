"""Database engine, sessions, and the per-user scope that row-level security relies on.

Two kinds of session:
- `get_db()`: unscoped, for auth tables (users, login_codes, refresh_tokens) that are used
  before we know who the user is. Queries there still filter by email / user id.
- `user_session(user_id)`: every transaction switches to the restricted `syllabi_app` role and
  sets `app.user_id`, so PostgreSQL RLS only exposes that user's documents, chunks, deadlines.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, SessionTransaction, sessionmaker

from app.config import get_settings

APP_ROLE = "syllabi_app"  # created by the initial migration; RLS applies to it
_USER_ID_KEY = "user_id"


@lru_cache
def get_engine() -> Engine:
    # pool_pre_ping drops connections the server closed (common after Lambda sits idle).
    # Small pool: each Lambda instance handles one request at a time.
    return create_engine(
        get_settings().sqlalchemy_url, pool_pre_ping=True, pool_size=5, max_overflow=5
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    # expire_on_commit=False lets handlers read ORM objects after commit without a reload query.
    return sessionmaker(get_engine(), expire_on_commit=False)


@event.listens_for(Session, "after_begin")
def _apply_user_scope(session: Session, _tx: SessionTransaction, conn: Connection) -> None:
    """Runs at the start of EVERY transaction of a user-scoped session.

    SET LOCAL / set_config(..., true) last only until the transaction ends, so a pooled
    connection can never carry one user's identity into another user's request. Re-applying
    on each begin keeps the scope after commit() too.
    """
    user_id: Any = session.info.get(_USER_ID_KEY)
    if user_id is None:
        return
    conn.execute(text(f"SET LOCAL ROLE {APP_ROLE}"))
    conn.execute(text("SELECT set_config('app.user_id', :uid, true)"), {"uid": str(user_id)})


def get_db() -> Iterator[Session]:
    """FastAPI dependency: an unscoped session, closed after the request."""
    with get_sessionmaker()() as session:
        yield session


@contextmanager
def user_session(user_id: uuid.UUID) -> Iterator[Session]:
    """A session that can only see and write rows belonging to `user_id`."""
    with get_sessionmaker()(info={_USER_ID_KEY: user_id}) as session:
        yield session
