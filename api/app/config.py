"""Typed application settings, loaded once from environment variables / .env."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# The single .env file lives at the repo root, shared by docker-compose and the API.
_REPO_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_REPO_ROOT_ENV, extra="ignore")

    app_env: str = "dev"  # dev | test | prod

    # Local defaults match docker-compose.yml; production values come from Secrets Manager.
    database_url: str = "postgresql://syllabi:syllabi@localhost:5432/syllabi"
    redis_url: str = "redis://localhost:6379/0"

    # LocalStack endpoint in dev; left empty in prod so boto3 talks to real AWS.
    aws_endpoint_url: str | None = "http://localhost:4566"
    aws_region: str = "us-east-1"
    s3_bucket: str = "syllabi-uploads-dev"
    ses_sender: str = "no-reply@syllabi.local"


@lru_cache
def get_settings() -> Settings:
    # Cached: parse env once per process, O(1) on every later call.
    return Settings()
