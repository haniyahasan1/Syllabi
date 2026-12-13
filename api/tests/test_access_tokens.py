"""Milestone 6 (API side): personal access tokens and the read-only /mcp endpoints the MCP
server calls. The MCP server itself is tested in mcp/tests."""

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.deps import get_embedder_dep
from app.embeddings import FakeEmbedder
from app.main import app
from app.models import AccessToken, User
from tests.test_ask import CS2210, seed
from tests.test_frontend_api import seeded_deadlines

Headers = Callable[[uuid.UUID], dict[str, str]]


@pytest.fixture
def mcp_client(client: TestClient, embedder: FakeEmbedder) -> Iterator[TestClient]:
    app.dependency_overrides[get_embedder_dep] = lambda: embedder
    yield client


def create_token(
    client: TestClient, headers: dict[str, str], name: str = "Claude Desktop"
) -> dict[str, Any]:
    r = client.post("/tokens", headers=headers, json={"name": name})
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def deadlines(client: TestClient, token: str, **params: str) -> Any:
    query = {"from_date": "2027-01-01", "to_date": "2027-12-31", **params}
    return client.get("/mcp/deadlines", headers=bearer(token), params=query)


def search(client: TestClient, token: str, query: str, **extra: Any) -> Any:
    return client.post("/mcp/search", headers=bearer(token), json={"query": query, **extra})


# --- creating, listing and revoking tokens (from Settings, signed in to the web app) ---


def test_create_token_shows_it_once_and_stores_only_a_hash(
    client: TestClient, db: Session, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    created = create_token(client, auth_headers(user_id))

    token = created["token"]
    assert token.startswith("syl_") and len(token) > 40
    assert created["name"] == "Claude Desktop"
    assert token.startswith(created["prefix"])
    # Expires in about 90 days.
    expires = datetime.fromisoformat(created["expires_at"])
    assert timedelta(days=89) < expires - datetime.now(UTC) <= timedelta(days=90)

    row = db.scalars(select(AccessToken)).one()
    assert row.token_hash != token and token not in row.token_hash  # never stored in clear

    listed = client.get("/tokens", headers=auth_headers(user_id)).json()
    assert [t["name"] for t in listed["items"]] == ["Claude Desktop"]
    assert "token" not in listed["items"][0]  # the full token is never shown again
    assert listed["items"][0]["last_used_at"] is None
    assert listed["next_cursor"] is None


def test_token_list_is_paginated_and_newest_first(
    client: TestClient, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    headers = auth_headers(user_id)
    for name in ("first", "second", "third"):
        create_token(client, headers, name)

    page1 = client.get("/tokens", headers=headers, params={"limit": 2}).json()
    page2 = client.get(
        "/tokens", headers=headers, params={"limit": 2, "cursor": page1["next_cursor"]}
    ).json()

    assert [t["name"] for t in page1["items"]] == ["third", "second"]
    assert [t["name"] for t in page2["items"]] == ["first"]
    assert page2["next_cursor"] is None


@pytest.mark.parametrize("name", ["", "   ", "x" * 61])
def test_token_name_is_validated(
    client: TestClient, user_id: uuid.UUID, auth_headers: Headers, name: str
) -> None:
    r = client.post("/tokens", headers=auth_headers(user_id), json={"name": name})
    assert r.status_code == 422


def test_revoked_token_is_refused(
    mcp_client: TestClient, db: Session, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    """The milestone's acceptance criterion: a revoked token is refused."""
    seeded_deadlines(db, user_id)
    created = create_token(mcp_client, auth_headers(user_id))
    assert deadlines(mcp_client, created["token"]).status_code == 200

    r = mcp_client.delete(f"/tokens/{created['id']}", headers=auth_headers(user_id))
    assert r.status_code == 204

    for response in (
        deadlines(mcp_client, created["token"]),
        search(mcp_client, created["token"], "midterm"),
    ):
        assert response.status_code == 401
        assert "revoked" in response.json()["detail"]
    assert client_tokens(mcp_client, auth_headers(user_id)) == []


def client_tokens(client: TestClient, headers: dict[str, str]) -> list[str]:
    return [t["name"] for t in client.get("/tokens", headers=headers).json()["items"]]


def test_expired_token_is_refused(
    mcp_client: TestClient, db: Session, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    created = create_token(mcp_client, auth_headers(user_id))
    db.execute(update(AccessToken).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    db.commit()

    assert deadlines(mcp_client, created["token"]).status_code == 401


@pytest.mark.parametrize(
    "header",
    [
        None,
        "Bearer syl_not-a-real-token",
        "Bearer not-even-the-right-shape",
        "Basic dXNlcjpwYXNz",
    ],
)
def test_missing_or_unknown_tokens_are_refused(mcp_client: TestClient, header: str | None) -> None:
    headers = {"Authorization": header} if header else {}
    r = mcp_client.get(
        "/mcp/deadlines",
        headers=headers,
        params={"from_date": "2027-01-01", "to_date": "2027-01-31"},
    )
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"] == "Bearer"


def test_cannot_revoke_someone_elses_token(
    client: TestClient, user_id: uuid.UUID, other_user_id: uuid.UUID, auth_headers: Headers
) -> None:
    theirs = create_token(client, auth_headers(other_user_id))

    r = client.delete(f"/tokens/{theirs['id']}", headers=auth_headers(user_id))

    assert r.status_code == 404
    assert client_tokens(client, auth_headers(other_user_id)) == ["Claude Desktop"]
    assert client_tokens(client, auth_headers(user_id)) == []


def test_at_most_ten_active_tokens(
    client: TestClient, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    headers = auth_headers(user_id)
    for i in range(10):
        create_token(client, headers, f"token {i}")

    r = client.post("/tokens", headers=headers, json={"name": "eleventh"})

    assert r.status_code == 409


def test_token_creation_is_rate_limited(
    client: TestClient, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    headers = auth_headers(user_id)
    for i in range(20):
        created = create_token(client, headers, f"token {i}")
        client.delete(f"/tokens/{created['id']}", headers=headers)  # stay under the cap

    r = client.post("/tokens", headers=headers, json={"name": "21st today"})

    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) > 0


# --- tokens are read-only: they open the /mcp endpoints and nothing else ---


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/deadlines"),
        ("GET", "/documents"),
        ("GET", "/tokens"),
        ("POST", "/tokens"),
        ("GET", "/me/export"),
        ("DELETE", "/me"),
    ],
)
def test_token_cannot_reach_web_app_endpoints(
    client: TestClient,
    db: Session,
    user_id: uuid.UUID,
    auth_headers: Headers,
    method: str,
    path: str,
) -> None:
    token = create_token(client, auth_headers(user_id))["token"]

    r = client.request(method, path, headers=bearer(token), json={"name": "sneaky"})

    assert r.status_code == 401
    assert db.get(User, user_id) is not None  # in particular, DELETE /me did nothing


def test_web_session_cannot_call_mcp_endpoints(
    client: TestClient, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    r = client.get(
        "/mcp/deadlines",
        headers=auth_headers(user_id),  # a valid web-app JWT
        params={"from_date": "2027-01-01", "to_date": "2027-01-31"},
    )
    assert r.status_code == 401


# --- GET /mcp/deadlines ---


def test_deadlines_in_range_for_the_token_owner_only(
    mcp_client: TestClient,
    db: Session,
    user_id: uuid.UUID,
    other_user_id: uuid.UUID,
    auth_headers: Headers,
) -> None:
    seeded_deadlines(db, user_id)  # Midterm exam 2027-03-03, Final exam 2027-04-28
    seeded_deadlines(db, other_user_id, course="SECRET 101")
    token = create_token(mcp_client, auth_headers(user_id))["token"]

    r = deadlines(mcp_client, token, from_date="2027-03-01", to_date="2027-03-31")

    assert r.status_code == 200
    items = r.json()["items"]
    assert [(d["title"], d["course_name"], d["due_date"]) for d in items] == [
        ("Midterm exam", "CS 2210", "2027-03-03")
    ]
    assert items[0]["status"] == "unconfirmed"


def test_deadlines_are_paginated(
    mcp_client: TestClient, db: Session, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    seeded_deadlines(db, user_id)
    token = create_token(mcp_client, auth_headers(user_id))["token"]

    first = deadlines(mcp_client, token, limit="1").json()
    second = deadlines(mcp_client, token, limit="1", cursor=first["next_cursor"]).json()

    assert [d["title"] for d in first["items"] + second["items"]] == ["Midterm exam", "Final exam"]
    assert second["next_cursor"] is None


def test_deadline_range_must_be_in_order(
    mcp_client: TestClient, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    token = create_token(mcp_client, auth_headers(user_id))["token"]
    r = deadlines(mcp_client, token, from_date="2027-03-31", to_date="2027-03-01")
    assert r.status_code == 422


def test_using_a_token_records_last_used(
    mcp_client: TestClient, db: Session, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    token = create_token(mcp_client, auth_headers(user_id))["token"]

    deadlines(mcp_client, token)

    listed = mcp_client.get("/tokens", headers=auth_headers(user_id)).json()["items"]
    assert listed[0]["last_used_at"] is not None


def test_mcp_reads_are_rate_limited(
    mcp_client: TestClient, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    token = create_token(mcp_client, auth_headers(user_id))["token"]
    for _ in range(120):
        assert deadlines(mcp_client, token).status_code == 200

    r = deadlines(mcp_client, token)

    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) > 0


# --- POST /mcp/search ---


def test_search_returns_cited_passages(
    mcp_client: TestClient, db: Session, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    doc_id = seed(db, user_id, "CS 2210", CS2210)
    token = create_token(mcp_client, auth_headers(user_id))["token"]

    r = search(mcp_client, token, "When is the midterm exam?")

    assert r.status_code == 200
    passages = r.json()["passages"]
    assert 1 <= len(passages) <= 5
    best = passages[0]
    assert best["number"] == 1
    assert best["document_id"] == str(doc_id)
    assert (best["course_name"], best["filename"]) == ("CS 2210", "CS 2210.pdf")
    assert "midterm" in best["text"].lower()
    assert best["page"] in CS2210


def test_search_is_scoped_to_the_token_owner_and_course(
    mcp_client: TestClient,
    db: Session,
    user_id: uuid.UUID,
    other_user_id: uuid.UUID,
    auth_headers: Headers,
) -> None:
    seed(db, user_id, "CS 2210", CS2210)
    seed(db, user_id, "BIO 1500", {1: "The midterm exam for ecology is on March 3."})
    seed(db, other_user_id, "SECRET 101", {1: "The midterm exam is a secret."})
    token = create_token(mcp_client, auth_headers(user_id))["token"]

    everything = search(mcp_client, token, "midterm exam").json()["passages"]
    bio_only = search(mcp_client, token, "midterm exam", course="BIO 1500").json()["passages"]

    assert "SECRET 101" not in {p["course_name"] for p in everything}
    assert {p["course_name"] for p in bio_only} == {"BIO 1500"}


def test_search_with_no_ready_documents_skips_the_embedding_call(
    mcp_client: TestClient, user_id: uuid.UUID, auth_headers: Headers, embedder: FakeEmbedder
) -> None:
    calls: list[str] = []

    def spy(text: str) -> list[float]:
        calls.append(text)
        return [0.0]

    embedder.embed_query = spy  # type: ignore[method-assign]
    token = create_token(mcp_client, auth_headers(user_id))["token"]

    r = search(mcp_client, token, "When is the midterm?")

    assert r.json() == {"passages": []}
    assert calls == []


def test_search_shares_the_ask_limit(
    mcp_client: TestClient, db: Session, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    """30 per hour in total across /ask and search, so MCP can't sidestep the AI-cost cap."""
    seed(db, user_id, "CS 2210", CS2210)
    token = create_token(mcp_client, auth_headers(user_id))["token"]
    for i in range(30):
        assert search(mcp_client, token, f"midterm exam {i}").status_code == 200

    over = search(mcp_client, token, "midterm exam again")
    ask = mcp_client.post(
        "/ask", headers=auth_headers(user_id), json={"question": "When is the midterm?"}
    )

    assert over.status_code == 429
    assert ask.status_code == 429  # the web app's bucket is the same one


@pytest.mark.parametrize("body", [{"query": ""}, {"query": "x" * 1001}, {}])
def test_search_query_is_validated(
    mcp_client: TestClient, user_id: uuid.UUID, auth_headers: Headers, body: dict[str, str]
) -> None:
    token = create_token(mcp_client, auth_headers(user_id))["token"]
    r = mcp_client.post("/mcp/search", headers=bearer(token), json=body)
    assert r.status_code == 422


def test_deleting_the_account_deletes_its_tokens(
    client: TestClient, db: Session, user_id: uuid.UUID, auth_headers: Headers
) -> None:
    token = create_token(client, auth_headers(user_id))["token"]

    assert client.delete("/me", headers=auth_headers(user_id)).status_code == 204

    assert db.scalars(select(AccessToken)).all() == []
    assert deadlines(client, token).status_code == 401
