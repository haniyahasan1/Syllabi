"""Sign-in logic, kept free of HTTP concerns. Every function is O(1) indexed queries."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import LoginCode, RefreshToken, User
from app.security import (
    generate_login_code,
    hash_login_code,
    hash_refresh_token,
    hashes_match,
    new_refresh_token,
)


class InvalidCodeError(Exception):
    """Wrong, expired, used up, or never requested: callers can't tell which (on purpose)."""


class InvalidRefreshTokenError(Exception):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def issue_login_code(db: Session, email: str, settings: Settings) -> str:
    """Create a new code for `email`, cancel older ones, and return the plain code to send."""
    now = _now()
    code = generate_login_code()
    # Only one active code per email: otherwise an attacker could request several codes and
    # get 5 guesses at EACH. Uses the (email, created_at) index.
    db.execute(
        update(LoginCode)
        .where(LoginCode.email == email, LoginCode.consumed_at.is_(None))
        .values(consumed_at=now)
    )
    db.add(
        LoginCode(
            email=email,
            code_hash=hash_login_code(email, code, settings),
            expires_at=now + timedelta(seconds=settings.login_code_ttl_seconds),
        )
    )
    db.commit()
    return code


def verify_login_code(db: Session, email: str, code: str, settings: Settings) -> uuid.UUID:
    """Check the code. On success return the user id (creating the user on first sign-in)
    WITHOUT committing, so the caller can add the refresh token in the same transaction."""
    now = _now()
    row = db.scalars(
        select(LoginCode)
        .where(
            LoginCode.email == email,
            LoginCode.consumed_at.is_(None),
            LoginCode.expires_at > now,
        )
        .order_by(LoginCode.created_at.desc())
        .limit(1)
        # Row lock: two simultaneous guesses are processed one after the other, so neither
        # can skip the attempt counter.
        .with_for_update()
    ).first()
    if row is None:
        raise InvalidCodeError

    row.attempts += 1
    matched = hashes_match(hash_login_code(email, code, settings), row.code_hash)
    if matched or row.attempts >= settings.login_code_max_attempts:
        row.consumed_at = now  # used successfully, or out of attempts: burn the code
    if not matched:
        db.commit()  # persist the failed attempt BEFORE rejecting, or the count would roll back
        raise InvalidCodeError

    # Find-or-create in one statement. DO UPDATE (a no-op) instead of DO NOTHING so
    # RETURNING also yields the id when the user already exists.
    return db.execute(
        pg_insert(User)
        .values(email=email)
        .on_conflict_do_update(index_elements=[User.email], set_={"email": email})
        .returning(User.id)
    ).scalar_one()


def create_refresh_token(db: Session, user_id: uuid.UUID, settings: Settings) -> str:
    """Store a new refresh token's hash and return the token itself. Caller commits."""
    token, token_hash = new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=_now() + timedelta(days=settings.refresh_token_ttl_days),
        )
    )
    return token


def rotate_refresh_token(db: Session, token: str, settings: Settings) -> tuple[uuid.UUID, str]:
    """Swap a valid refresh token for a new one. Each token works exactly once."""
    now = _now()
    row = db.scalars(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(token))  # unique index: O(log n)
        .with_for_update()
    ).first()
    if row is None or row.expires_at <= now:
        raise InvalidRefreshTokenError

    if row.revoked_at is not None:
        # A token that was already swapped came back. Either the user or a thief holds a
        # copy, and we can't tell which, so end every session for this user.
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == row.user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        db.commit()
        raise InvalidRefreshTokenError

    row.revoked_at = now
    new_token = create_refresh_token(db, row.user_id, settings)
    db.commit()
    return row.user_id, new_token


def revoke_refresh_token(db: Session, token: str) -> None:
    db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.token_hash == hash_refresh_token(token),
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=_now())
    )
    db.commit()
