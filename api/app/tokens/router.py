"""/tokens: personal access tokens for the MCP server, managed from Settings.

These endpoints take the web app's session (JWT), never an access token: a leaked token
can't be used to mint more tokens or to keep itself alive.
"""

import base64
import binascii
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, insert, select, tuple_
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import CurrentUserId, RateLimiterDep
from app.models import AccessToken
from app.ratelimit import enforce
from app.ratelimit.rules import TOKENS_CREATED_PER_USER
from app.security import new_personal_token
from app.tokens.schemas import TokenCreate, TokenCreated, TokenOut, TokenPage

logger = logging.getLogger("syllabi.tokens")

router = APIRouter(prefix="/tokens", tags=["tokens"])

# An auth table without row-level security (like refresh_tokens): every query below
# filters by the signed-in user's id.
AdminDbDep = Annotated[Session, Depends(get_db)]

MAX_ACTIVE_TOKENS = 10
TOKEN_LIFETIME = timedelta(days=90)  # a forgotten token stops working by itself


def _out(t: AccessToken) -> TokenOut:
    return TokenOut(
        id=t.id,
        name=t.name,
        prefix=t.prefix,
        created_at=t.created_at,
        expires_at=t.expires_at,
        last_used_at=t.last_used_at,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def create_token(
    body: TokenCreate, user_id: CurrentUserId, db: AdminDbDep, limiter: RateLimiterDep
) -> TokenCreated:
    enforce(limiter, TOKENS_CREATED_PER_USER, str(user_id))  # O(1), before any DB work
    now = datetime.now(UTC)
    # Expired tokens don't count against the cap. Index range scan on (user_id, ...): O(log n + 10).
    active = db.scalar(
        select(func.count())
        .select_from(AccessToken)
        .where(AccessToken.user_id == user_id, AccessToken.expires_at > now)
    )
    if (active or 0) >= MAX_ACTIVE_TOKENS:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"You already have {MAX_ACTIVE_TOKENS} access tokens. Revoke one first.",
        )
    token, token_hash, prefix = new_personal_token()
    row = db.execute(
        insert(AccessToken)
        .values(
            user_id=user_id,
            name=body.name,
            token_hash=token_hash,
            prefix=prefix,
            expires_at=now + TOKEN_LIFETIME,
        )
        .returning(AccessToken)
    ).scalar_one()
    db.commit()
    logger.info("access token created")  # never the token or its name
    return TokenCreated(**_out(row).model_dump(), token=token)


# Keyset pagination on (created_at, id), newest first: O(log n + limit) per page.
def _encode_cursor(created: datetime, token_id: uuid.UUID) -> str:
    return base64.urlsafe_b64encode(f"{created.isoformat()}|{token_id}".encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        created, token_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        return datetime.fromisoformat(created), uuid.UUID(token_id)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid cursor") from exc


@router.get("")
def list_tokens(
    user_id: CurrentUserId,
    db: AdminDbDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    cursor: str | None = None,
) -> TokenPage:
    query = select(AccessToken).where(AccessToken.user_id == user_id)
    if cursor:
        created, token_id = _decode_cursor(cursor)
        query = query.where(
            tuple_(AccessToken.created_at, AccessToken.id) < tuple_(created, token_id)
        )
    rows = db.scalars(
        query.order_by(AccessToken.created_at.desc(), AccessToken.id.desc()).limit(limit + 1)
    ).all()
    page = rows[:limit]
    last = page[-1] if page else None
    return TokenPage(
        items=[_out(t) for t in page],
        next_cursor=_encode_cursor(last.created_at, last.id)
        if last and len(rows) > limit
        else None,
    )


@router.delete("/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_token(token_id: uuid.UUID, user_id: CurrentUserId, db: AdminDbDep) -> None:
    """Revoking deletes the row, so the very next request with that token gets 401."""
    deleted = db.execute(
        delete(AccessToken)
        .where(AccessToken.id == token_id, AccessToken.user_id == user_id)
        .returning(AccessToken.id)
    ).first()
    if deleted is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Token not found")  # or someone else's
    db.commit()
    logger.info("access token revoked")
