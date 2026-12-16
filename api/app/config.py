"""Typed application settings, loaded once from environment variables / .env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# The single .env file lives at the repo root, shared by docker-compose and the API.
_REPO_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_REPO_ROOT_ENV, extra="ignore")

    app_env: Literal["dev", "test", "prod"] = "dev"

    # Local defaults match docker-compose.yml; production values come from Secrets Manager.
    database_url: str = "postgresql://syllabi:syllabi@localhost:5432/syllabi"
    redis_url: str = "redis://localhost:6379/0"

    # LocalStack endpoint in dev; empty in prod so boto3 talks to real AWS.
    aws_endpoint_url: str | None = "http://localhost:4566"
    aws_region: str = "us-east-1"
    s3_bucket: str = "syllabi-uploads-dev"
    ses_sender: str = "no-reply@syllabi.local"

    # --- auth ---
    # Required, no default: a missing secret should stop the app at startup, not at first login.
    jwt_secret: SecretStr
    access_token_ttl_seconds: int = 15 * 60
    refresh_token_ttl_days: int = 30
    login_code_ttl_seconds: int = 10 * 60
    login_code_max_attempts: int = 5

    # --- pluggable backends ---
    # console/file are for development and tests only; production must use ses.
    email_backend: Literal["console", "file", "ses"] = "console"
    email_outbox_path: Path = Path("/tmp/syllabi-outbox.jsonl")  # noqa: S108  (dev/test only)
    rate_limit_backend: Literal["redis", "dynamodb"] = "redis"
    dynamodb_rate_limit_table: str = "syllabi-rate-limits-dev"
    # The 10-minute answer cache. Lambda has no Redis, so on AWS it lives in DynamoDB.
    answer_cache_backend: Literal["redis", "dynamodb"] = "redis"
    dynamodb_answer_cache_table: str = "syllabi-answer-cache-dev"

    # --- running behind CloudFront (AWS) ---
    # CloudFront adds this secret as an `x-origin-verify` header. When it is set, requests
    # without it are refused, so nobody can skip CloudFront by calling API Gateway directly,
    # and the client IP can be taken from CloudFront's viewer-address header.
    origin_verify_secret: SecretStr | None = None

    # --- ingestion ---
    # "fake" gives deterministic offline vectors (tests, or dev without a key).
    embedding_backend: Literal["voyage", "fake"] = "voyage"
    voyage_api_key: SecretStr | None = None
    voyage_model: str = "voyage-3.5"
    # Local only: LocalStack S3 sends upload events to this SQS queue for the dev worker.
    # On AWS, S3 invokes the ingestion Lambda directly instead.
    ingest_queue_name: str = "syllabi-ingest-dev"

    # --- answering ---
    # Optional at startup so tests and ingestion-only processes run without it; /ask returns
    # 503 if it's missing. Create a key at https://platform.claude.com.
    anthropic_api_key: SecretStr | None = None
    # Sonnet 5.5: half Opus 5.5's price per token, and strong enough for cited answers
    # and deadline extraction. Every setting the app sends (adaptive thinking, effort,
    # server-side fallbacks, search-result citations, auto tool use) works on it.
    anthropic_model: str = "claude-sonnet-5-5"
    # "fake" swaps Claude for simple offline stand-ins (dev without a key, browser tests).
    ai_backend: Literal["claude", "fake"] = "claude"

    @field_validator("anthropic_api_key", "voyage_api_key", mode="before")
    @classmethod
    def _strip_key(cls, value: object) -> object:
        # Keys pasted into CI secrets or .env often pick up a trailing newline or space,
        # which makes every request fail with a confusing error. Empty means "not set".
        if isinstance(value, str):
            return value.strip() or None
        return value

    @model_validator(mode="after")
    def _check_secrets(self) -> Self:
        # HS256 needs a long random key; 32+ chars (e.g. `openssl rand -hex 32`) blocks guessing.
        if len(self.jwt_secret.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        if self.app_env == "prod":
            # Dev conveniences that would be unsafe or meaningless in production.
            if self.ai_backend != "claude":
                raise ValueError("AI_BACKEND must be 'claude' in production")
            if self.email_backend == "file":
                raise ValueError("EMAIL_BACKEND=file is not allowed in production")
            # LocalStack is a dev tool; production always talks to real AWS with its role.
            self.aws_endpoint_url = None
        return self

    @property
    def sqlalchemy_url(self) -> str:
        # Hosts like Neon hand out postgresql:// URLs; SQLAlchemy needs the psycopg 3 driver named.
        if self.database_url.startswith("postgresql://"):
            return "postgresql+psycopg://" + self.database_url.removeprefix("postgresql://")
        return self.database_url


@lru_cache
def get_settings() -> Settings:
    # Cached: parse env once per process, O(1) on every later call.
    return Settings()  # required fields (JWT_SECRET) come from the environment
