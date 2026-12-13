"""Shared fixtures.

Tests run against the real Docker services (`make test` starts them), but use a separate
`syllabi_test` database and Redis DB 15, so dev data is never touched.
"""

import os

# Must run before any app module reads settings (get_settings() is cached on first use).
# Real env vars beat values from .env, so these always win.
os.environ.update(
    {
        "APP_ENV": "test",
        "DATABASE_URL": "postgresql+psycopg://syllabi:syllabi@localhost:5432/syllabi_test",
        "REDIS_URL": "redis://localhost:6379/15",
        "JWT_SECRET": "test-only-secret-0123456789abcdef0123456789abcdef",
        "EMAIL_BACKEND": "console",
        "RATE_LIMIT_BACKEND": "redis",
        "AWS_ENDPOINT_URL": "http://localhost:4566",
        # Test bucket/queue are separate from dev's, so a running dev worker can't steal events.
        "S3_BUCKET": "syllabi-uploads-test",
        "INGEST_QUEUE_NAME": "syllabi-ingest-test",
        # Deterministic, offline embeddings: tests never call Voyage or spend tokens.
        "EMBEDDING_BACKEND": "fake",
    }
)

import uuid  # noqa: E402  (imports must follow the env setup above)
from collections.abc import Callable, Iterator  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
import redis  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from mypy_boto3_s3 import S3Client  # noqa: E402
from sqlalchemy import create_engine, insert, make_url, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.aws import s3_client  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import get_engine, get_sessionmaker  # noqa: E402
from app.deps import get_email_sender  # noqa: E402
from app.embeddings import FakeEmbedder  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.security import create_access_token  # noqa: E402

API_DIR = Path(__file__).resolve().parents[1]


def alembic_config() -> Config:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "migrations"))
    return cfg


def _ensure_test_database() -> None:
    url = make_url(get_settings().sqlalchemy_url)
    # CREATE DATABASE can't run inside a transaction, hence AUTOCOMMIT on the maintenance DB.
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": url.database}
        ).scalar()
        if not exists:
            # Name comes from our own test config above, never from user input.
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


@pytest.fixture(scope="session", autouse=True)
def migrated_db() -> None:
    """Create the test database once per run and apply all migrations."""
    _ensure_test_database()
    command.upgrade(alembic_config(), "head")


@pytest.fixture(autouse=True)
def clean_state(migrated_db: None) -> Iterator[None]:
    """Give every test empty tables and empty rate-limit buckets."""
    with get_engine().begin() as conn:
        # One statement; CASCADE follows foreign keys to documents, chunks, deadlines, tokens.
        conn.execute(text("TRUNCATE users, login_codes CASCADE"))
    redis.Redis.from_url(get_settings().redis_url).flushdb()
    yield


@pytest.fixture
def db() -> Iterator[Session]:
    """Admin session (superuser, so RLS doesn't apply): for test setup and inspection only."""
    with get_sessionmaker()() as session:
        yield session


class FakeEmailSender:
    """Captures sign-in codes instead of sending email."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def send_login_code(self, email: str, code: str) -> None:
        self.sent.append((email, code))

    def last_code(self, email: str) -> str:
        return next(code for to, code in reversed(self.sent) if to == email)


@pytest.fixture
def email_sender() -> FakeEmailSender:
    return FakeEmailSender()


@pytest.fixture
def client(email_sender: FakeEmailSender) -> Iterator[TestClient]:
    app.dependency_overrides[get_email_sender] = lambda: email_sender
    # https base URL so the Secure refresh cookie behaves like it does in a browser.
    with TestClient(app, base_url="https://testserver") as test_client:
        yield test_client
    app.dependency_overrides.clear()


# --- users and auth ---


def _create_user(email: str) -> uuid.UUID:
    with get_sessionmaker()() as s:
        user_id = s.execute(insert(User).values(email=email).returning(User.id)).scalar_one()
        s.commit()
    return user_id


@pytest.fixture
def user_id() -> uuid.UUID:
    return _create_user("maya@example.edu")


@pytest.fixture
def other_user_id() -> uuid.UUID:
    return _create_user("sam@example.edu")


@pytest.fixture
def auth_headers() -> Callable[[uuid.UUID], dict[str, str]]:
    """Build an Authorization header for any user id, skipping the email-code flow."""

    def build(uid: uuid.UUID) -> dict[str, str]:
        return {"Authorization": f"Bearer {create_access_token(uid, get_settings())}"}

    return build


# --- storage and embeddings ---


@pytest.fixture
def s3() -> S3Client:
    return s3_client()


@pytest.fixture
def embedder() -> FakeEmbedder:
    """A fresh fake per test, so call counts start at zero."""
    return FakeEmbedder()
