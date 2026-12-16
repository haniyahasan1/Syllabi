"""Milestone 8: the pieces that only matter on AWS Lambda.

- the DynamoDB answer cache (Lambda has no Redis),
- requests must come through CloudFront (secret header), and the real client IP,
- the API entry point (Mangum, /api prefix), the worker entry point (S3 + SQS events),
- secrets loaded from Secrets Manager at cold start, and the migration entry point.
"""

import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.ask.cache import DynamoDBAnswerCache
from app.ask.schemas import AskOut, CitationOut
from app.aws import dynamodb_client
from app.aws_secrets import load_secrets_into_env
from app.config import Settings, get_settings
from app.deps import client_ip
from app.ingestion import lambda_handler

# --- DynamoDB answer cache ---

CACHE_TABLE = "syllabi-answer-cache-test"


@pytest.fixture(scope="module")
def cache_table() -> str:
    """Create the table once if LocalStack doesn't have it yet (e.g. an older container)."""
    client = dynamodb_client()
    if CACHE_TABLE not in client.list_tables()["TableNames"]:
        client.create_table(
            TableName=CACHE_TABLE,
            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
            BillingMode="PAY_PER_REQUEST",
        )
    return CACHE_TABLE


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now


def _answer() -> AskOut:
    return AskOut(
        answer="The midterm is on October 14 [1].",
        found=True,
        citations=[
            CitationOut(
                number=1,
                chunk_id=7,
                document_id=uuid.uuid4(),
                course_name="CHEM 1100",
                filename="chem.pdf",
                page=2,
                quote="Midterm: October 14",
            )
        ],
    )


def test_dynamodb_cache_round_trips_an_answer(cache_table: str) -> None:
    cache = DynamoDBAnswerCache(dynamodb_client(), cache_table)
    key = f"ask:{uuid.uuid4().hex}"
    answer = _answer()
    assert cache.get(key) is None
    cache.set(key, answer)
    assert cache.get(key) == answer


def test_dynamodb_cache_ignores_expired_items(cache_table: str) -> None:
    # DynamoDB deletes expired items lazily (up to days later), so reads must check expiry.
    clock = FakeClock()
    cache = DynamoDBAnswerCache(dynamodb_client(), cache_table, ttl_seconds=600, clock=clock)
    key = f"ask:{uuid.uuid4().hex}"
    cache.set(key, _answer())
    clock.now += 599
    assert cache.get(key) is not None
    clock.now += 2
    assert cache.get(key) is None


def test_dynamodb_cache_outage_is_a_miss_not_an_error() -> None:
    # A missing table stands in for any DynamoDB failure: /ask must keep working.
    cache = DynamoDBAnswerCache(dynamodb_client(), "no-such-table")
    cache.set("ask:x", _answer())
    assert cache.get("ask:x") is None


# --- requests must come through CloudFront ---


@pytest.fixture
def behind_cloudfront() -> Iterator[str]:
    """Turn on the CloudFront origin check for one test."""
    settings = get_settings()
    secret = "origin-secret-for-tests-0123456789"  # noqa: S105 (test value)
    settings.origin_verify_secret = SecretStr(secret)
    yield secret
    settings.origin_verify_secret = None


def test_without_origin_secret_every_request_is_allowed(client: TestClient) -> None:
    assert client.get("/health").status_code == 200


def test_requests_that_skip_cloudfront_are_refused(
    client: TestClient, behind_cloudfront: str
) -> None:
    assert client.get("/health").status_code == 403
    assert client.get("/health", headers={"x-origin-verify": "wrong"}).status_code == 403
    assert client.get("/health", headers={"x-origin-verify": behind_cloudfront}).status_code == 200


class _Req:
    """Just enough of a Request for client_ip()."""

    def __init__(self, headers: dict[str, str], host: str = "10.0.0.1") -> None:
        self.headers = headers
        self.client = type("Client", (), {"host": host})()


def test_client_ip_uses_the_socket_address_by_default() -> None:
    # Without CloudFront in front, a client could forge any header: ignore them all.
    req = _Req({"x-viewer-ip": "203.0.113.9", "x-forwarded-for": "1.2.3.4"})
    assert client_ip(req) == "10.0.0.1"  # type: ignore[arg-type]


@pytest.mark.parametrize("address", ["203.0.113.9", "2001:db8::1"])
def test_client_ip_behind_cloudfront_is_the_viewer_ip(behind_cloudfront: str, address: str) -> None:
    # Every request reaching the app passed the origin check, so CloudFront set this header.
    req = _Req({"x-viewer-ip": address})
    assert client_ip(req) == address  # type: ignore[arg-type]


# --- API entry point ---


def _http_api_event(path: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
    """A minimal API Gateway HTTP API (payload v2.0) event, as CloudFront forwards it."""
    return {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "rawQueryString": "",
        "headers": {"host": "example.cloudfront.net", **(headers or {})},
        "requestContext": {
            "http": {"method": "GET", "path": path, "sourceIp": "198.51.100.7"},
            "requestId": "req-1",
            "stage": "$default",
        },
        "isBase64Encoded": False,
    }


def test_lambda_api_strips_the_api_prefix() -> None:
    from app.lambda_api import handler

    context: Any = _LambdaContext()  # Mangum only reads a few attributes
    response = handler(_http_api_event("/api/health"), context)
    assert response["statusCode"] == 200
    assert json.loads(response["body"]) == {"status": "ok"}


class _LambdaContext:
    function_name = "test"
    aws_request_id = "req-1"

    def get_remaining_time_in_millis(self) -> int:
        return 30_000


# --- worker entry point ---


@pytest.fixture
def handled(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Record what the worker would process instead of touching S3, Voyage or Claude."""
    seen: list[dict[str, Any]] = []

    def fake_process(event: dict[str, Any], **_: Any) -> None:
        if event.get("fail"):
            raise RuntimeError("boom")
        seen.append(event)

    monkeypatch.setattr(lambda_handler, "process_event", fake_process)
    monkeypatch.setattr(lambda_handler, "_dependencies", lambda: {})
    return seen


def test_worker_handles_s3_upload_events_directly(handled: list[dict[str, Any]]) -> None:
    event = {"Records": [{"eventSource": "aws:s3", "eventName": "ObjectCreated:Post"}]}
    assert lambda_handler.handler(event, None) is None
    assert handled == [event]


def test_worker_handles_each_queued_job_and_reports_only_failures(
    handled: list[dict[str, Any]],
) -> None:
    ok = {"type": "extract", "user_id": "u", "document_id": "d"}
    event = {
        "Records": [
            {"eventSource": "aws:sqs", "messageId": "m1", "body": json.dumps(ok)},
            {"eventSource": "aws:sqs", "messageId": "m2", "body": json.dumps({"fail": True})},
            {"eventSource": "aws:sqs", "messageId": "m3", "body": "not json"},
        ]
    }
    result = lambda_handler.handler(event, None)
    assert handled == [ok]
    # Only the crashed job is retried; unparseable messages are dropped, never retried forever.
    assert result == {"batchItemFailures": [{"itemIdentifier": "m2"}]}


# --- secrets ---


class _FakeSecrets:
    def __init__(self, values: dict[str, dict[str, str]]) -> None:
        self.values = values
        self.calls = 0

    def get_secret_value(self, SecretId: str) -> dict[str, str]:  # noqa: N803 (boto3's name)
        self.calls += 1
        return {"SecretString": json.dumps(self.values[SecretId])}


def test_secrets_are_loaded_into_the_environment() -> None:
    env: dict[str, str] = {"SECRET_IDS": "arn:app,arn:origin", "JWT_SECRET": "already-set"}
    fake = _FakeSecrets(
        {
            "arn:app": {"DATABASE_URL": "postgresql://x", "JWT_SECRET": "from-secret"},
            "arn:origin": {"ORIGIN_VERIFY_SECRET": "abc"},
        }
    )
    load_secrets_into_env(env, client=fake)
    assert env["DATABASE_URL"] == "postgresql://x"
    assert env["ORIGIN_VERIFY_SECRET"] == "abc"  # noqa: S105 (test value)
    # An explicit env var wins, so a value can be overridden when debugging.
    assert env["JWT_SECRET"] == "already-set"  # noqa: S105 (test value)
    assert fake.calls == 2


def test_unexpected_secret_keys_are_refused() -> None:
    # Only known settings may come from a secret: a typo or stray key can't set e.g. APP_ENV.
    fake = _FakeSecrets({"arn:app": {"APP_ENV": "dev"}})
    with pytest.raises(ValueError, match="APP_ENV"):
        load_secrets_into_env({"SECRET_IDS": "arn:app"}, client=fake)


def test_no_secret_arns_means_nothing_to_load() -> None:
    fake = _FakeSecrets({})
    env: dict[str, str] = {}
    load_secrets_into_env(env, client=fake)
    assert env == {} and fake.calls == 0


# --- production settings ---


def test_production_never_talks_to_localstack() -> None:
    s = Settings(
        app_env="prod",
        jwt_secret=SecretStr("x" * 32),
        aws_endpoint_url="http://localhost:4566",
        email_backend="ses",
    )
    assert s.aws_endpoint_url is None


def test_production_uses_sonnet_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    # Production sets no ANTHROPIC_MODEL, so this default is what answers and extracts.
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    s = Settings(
        app_env="prod", jwt_secret=SecretStr("x" * 32), email_backend="ses", _env_file=None
    )
    assert s.anthropic_model == "claude-sonnet-5-5"


# --- migrations ---


def test_migration_entry_point_upgrades_to_head() -> None:
    from app.migrate_handler import handler

    # The test database is already at head, so this is a safe no-op that proves the wiring.
    assert handler({}, None) == {"status": "ok"}
