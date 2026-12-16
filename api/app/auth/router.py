"""/auth endpoints: passwordless sign-in with a 6-digit email code."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.auth.schemas import MeOut, MessageOut, RequestCodeIn, TokenOut, VerifyIn
from app.auth.service import (
    InvalidCodeError,
    InvalidRefreshTokenError,
    create_refresh_token,
    issue_login_code,
    revoke_refresh_token,
    rotate_refresh_token,
    verify_login_code,
)
from app.config import Settings, get_settings
from app.db import get_db
from app.deps import CurrentUserId, EmailSenderDep, RateLimiterDep, client_ip
from app.email import EmailDeliveryError
from app.models import User
from app.ratelimit import enforce
from app.ratelimit.rules import SIGNIN_CODE_PER_EMAIL, SIGNIN_CODE_PER_IP
from app.security import create_access_token

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "syllabi_refresh"

DbDep = Annotated[Session, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def _issue_tokens(response: Response, user_id: uuid.UUID, refresh: str, s: Settings) -> TokenOut:
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        max_age=s.refresh_token_ttl_days * 24 * 3600,
        httponly=True,  # JavaScript can't read it, so an XSS bug can't steal the session
        secure=True,  # HTTPS only (browsers treat http://localhost as secure too)
        samesite="strict",  # never sent on cross-site requests, which blocks CSRF
    )
    return TokenOut(
        access_token=create_access_token(user_id, s), expires_in=s.access_token_ttl_seconds
    )


@router.post("/request-code", status_code=status.HTTP_202_ACCEPTED)
def request_code(
    body: RequestCodeIn,
    request: Request,
    db: DbDep,
    limiter: RateLimiterDep,
    sender: EmailSenderDep,
    settings: SettingsDep,
) -> MessageOut:
    # Rate limits come first, before any database write or email is sent.
    enforce(limiter, SIGNIN_CODE_PER_IP, client_ip(request))
    enforce(limiter, SIGNIN_CODE_PER_EMAIL, body.email)

    code = issue_login_code(db, body.email, settings)
    try:
        sender.send_login_code(body.email, code)
    except EmailDeliveryError:
        # Usually a temporary SES problem; the error carries no address, so nothing leaks.
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "We couldn't send the code right now. Please try again in a minute.",
            headers={"Retry-After": "60"},
        ) from None
    # Same reply for every address, so this endpoint can't reveal who has an account.
    return MessageOut(detail="If that address can receive email, a code is on its way.")


@router.post("/verify")
def verify(body: VerifyIn, response: Response, db: DbDep, settings: SettingsDep) -> TokenOut:
    try:
        user_id = verify_login_code(db, body.email, body.code, settings)
    except InvalidCodeError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired code") from exc
    refresh = create_refresh_token(db, user_id, settings)
    db.commit()  # user + refresh token saved together, or not at all
    return _issue_tokens(response, user_id, refresh, settings)


@router.post("/refresh")
def refresh(
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    syllabi_refresh: Annotated[str | None, Cookie()] = None,
) -> TokenOut:
    if not syllabi_refresh:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "No session")
    try:
        user_id, new_refresh = rotate_refresh_token(db, syllabi_refresh, settings)
    except InvalidRefreshTokenError as exc:
        response.delete_cookie(REFRESH_COOKIE)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired") from exc
    return _issue_tokens(response, user_id, new_refresh, settings)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    db: DbDep,
    syllabi_refresh: Annotated[str | None, Cookie()] = None,
) -> None:
    if syllabi_refresh:
        revoke_refresh_token(db, syllabi_refresh)
    response.delete_cookie(REFRESH_COOKIE)


@router.get("/me")
def me(user_id: CurrentUserId, db: DbDep) -> MeOut:
    user = db.get(User, user_id)  # primary-key lookup, O(log n)
    if user is None:  # token is valid but the account was deleted
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not found")
    return MeOut(id=user.id, email=user.email)
