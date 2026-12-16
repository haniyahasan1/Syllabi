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


# --- readiness (Kubernetes readinessProbe, Milestone 9) ---


def test_ready_when_the_database_is_migrated() -> None:
    # The test database is migrated by conftest, as the cluster's is by the migrate Job.
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_not_ready_without_a_migrated_database() -> None:
    from sqlalchemy.exc import OperationalError

    from app.db import get_db

    class Down:
        def execute(self, *_args: object) -> None:
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    app.dependency_overrides[get_db] = lambda: Down()
    try:
        response = client.get("/ready")
    finally:
        app.dependency_overrides.clear()
    # 503 takes the pod out of the Service until the database is back; the reason stays
    # in the server log, not in the response.
    assert response.status_code == 503
    assert "connection refused" not in response.text
