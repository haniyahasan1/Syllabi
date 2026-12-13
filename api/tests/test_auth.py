"""Passwordless sign-in: request a code by email, verify it, use and refresh tokens."""

from datetime import UTC, datetime, timedelta

import httpx2 as httpx
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import LoginCode
from app.security import create_access_token
from tests.conftest import FakeEmailSender

EMAIL = "maya@example.edu"
COOKIE = "syllabi_refresh"  # noqa: S105  (cookie name, not a secret)


def request_code(client: TestClient, email: str = EMAIL) -> httpx.Response:
    return client.post("/auth/request-code", json={"email": email})


def verify(client: TestClient, code: str, email: str = EMAIL) -> httpx.Response:
    return client.post("/auth/verify", json={"email": email, "code": code})


def sign_in(client: TestClient, sender: FakeEmailSender) -> httpx.Response:
    assert request_code(client).status_code == 202
    response = verify(client, sender.last_code(EMAIL))
    assert response.status_code == 200
    return response


def refresh(client: TestClient, token: str) -> httpx.Response:
    # Send exactly this token, not whatever the client's cookie jar holds.
    client.cookies.clear()
    return client.post("/auth/refresh", headers={"Cookie": f"{COOKIE}={token}"})


def wrong_code(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


# --- requesting a code ---


def test_request_code_sends_a_six_digit_code(
    client: TestClient, email_sender: FakeEmailSender
) -> None:
    assert request_code(client).status_code == 202
    code = email_sender.last_code(EMAIL)
    assert len(code) == 6 and code.isdigit()


def test_only_a_hash_of_the_code_is_stored(
    client: TestClient, email_sender: FakeEmailSender, db: Session
) -> None:
    request_code(client)
    stored = db.scalars(select(LoginCode.code_hash)).one()
    assert email_sender.last_code(EMAIL) not in stored
    assert len(stored) == 64


def test_email_is_normalised(client: TestClient, email_sender: FakeEmailSender) -> None:
    request_code(client, "  Maya@Example.EDU ")
    assert email_sender.sent[-1][0] == EMAIL


def test_invalid_email_is_rejected(client: TestClient) -> None:
    assert request_code(client, "not-an-email").status_code == 422


# --- verifying a code ---


def test_correct_code_issues_tokens(client: TestClient, email_sender: FakeEmailSender) -> None:
    response = sign_in(client, email_sender)
    body = response.json()
    assert body["token_type"] == "bearer"  # noqa: S105  (token type, not a secret)
    assert body["expires_in"] == 15 * 60

    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie

    me = client.get("/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == EMAIL


def test_wrong_code_is_rejected(client: TestClient, email_sender: FakeEmailSender) -> None:
    request_code(client)
    assert verify(client, wrong_code(email_sender.last_code(EMAIL))).status_code == 400


def test_code_works_only_once(client: TestClient, email_sender: FakeEmailSender) -> None:
    sign_in(client, email_sender)
    assert verify(client, email_sender.last_code(EMAIL)).status_code == 400


def test_sixth_attempt_is_rejected_even_with_the_right_code(
    client: TestClient, email_sender: FakeEmailSender
) -> None:
    request_code(client)
    code = email_sender.last_code(EMAIL)
    for _ in range(5):
        assert verify(client, wrong_code(code)).status_code == 400
    # Five wrong guesses expired the code, so even the correct one now fails.
    assert verify(client, code).status_code == 400


def test_expired_code_is_rejected(
    client: TestClient, email_sender: FakeEmailSender, db: Session
) -> None:
    request_code(client)
    db.execute(update(LoginCode).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    db.commit()
    assert verify(client, email_sender.last_code(EMAIL)).status_code == 400


def test_new_code_cancels_the_previous_one(
    client: TestClient, email_sender: FakeEmailSender
) -> None:
    request_code(client)
    first = email_sender.last_code(EMAIL)
    request_code(client)
    second = email_sender.last_code(EMAIL)
    if first != second:  # 1-in-a-million chance they're equal
        assert verify(client, first).status_code == 400
    assert verify(client, second).status_code == 200


# --- rate limits ---


def test_sixth_code_request_in_15_minutes_returns_429(client: TestClient) -> None:
    for _ in range(5):
        assert request_code(client).status_code == 202
    response = request_code(client)
    assert response.status_code == 429
    assert 0 < int(response.headers["retry-after"]) <= 15 * 60


def test_ip_limit_stops_spraying_many_addresses(client: TestClient) -> None:
    for i in range(20):
        assert request_code(client, f"student{i}@example.edu").status_code == 202
    assert request_code(client, "student20@example.edu").status_code == 429


# --- access and refresh tokens ---


def test_me_requires_a_valid_token(client: TestClient) -> None:
    assert client.get("/auth/me").status_code == 401
    bad = client.get("/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert bad.status_code == 401

    expired = create_access_token(
        "00000000-0000-0000-0000-000000000000",
        get_settings(),
        now=datetime.now(UTC) - timedelta(hours=1),
    )
    old = client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert old.status_code == 401


def test_refresh_rotates_the_token(client: TestClient, email_sender: FakeEmailSender) -> None:
    old = sign_in(client, email_sender).cookies[COOKIE]
    response = refresh(client, old)
    assert response.status_code == 200 and response.json()["access_token"]
    assert response.cookies[COOKIE] != old


def test_reused_refresh_token_revokes_all_sessions(
    client: TestClient, email_sender: FakeEmailSender
) -> None:
    old = sign_in(client, email_sender).cookies[COOKIE]
    new = refresh(client, old).cookies[COOKIE]
    # Replaying the old token looks like theft: reject it AND kill the newer session.
    assert refresh(client, old).status_code == 401
    assert refresh(client, new).status_code == 401


def test_logout_revokes_the_refresh_token(
    client: TestClient, email_sender: FakeEmailSender
) -> None:
    token = sign_in(client, email_sender).cookies[COOKIE]
    client.cookies.clear()
    response = client.post("/auth/logout", headers={"Cookie": f"{COOKIE}={token}"})
    assert response.status_code == 204
    assert refresh(client, token).status_code == 401
