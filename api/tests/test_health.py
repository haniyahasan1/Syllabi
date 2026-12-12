"""Milestone 0 acceptance test: GET /health returns 200."""

from fastapi.testclient import TestClient

from app.main import app

# TestClient runs the app in-process: no server or Docker needed for unit tests.
client = TestClient(app)


def test_health_returns_200() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_has_request_id_header() -> None:
    # Every response carries a request id so logs can be correlated
    # without ever logging request content (privacy rule).
    response = client.get("/health")
    assert response.headers.get("x-request-id")


def test_unknown_route_returns_404() -> None:
    assert client.get("/does-not-exist").status_code == 404
