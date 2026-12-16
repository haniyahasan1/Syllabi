"""AWS Lambda entry point that applies database migrations (`alembic upgrade head`).

The deploy runs it once, before the new API version goes live (a CDK Trigger), so the
database URL never has to leave AWS: GitHub Actions never connects to the database itself.
Migrations are idempotent: at head this is a no-op.
"""

from pathlib import Path
from typing import Any

from app.aws_secrets import load_secrets_into_env

load_secrets_into_env()

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

# alembic.ini and migrations/ sit next to app/, in the repo and in the container image.
_API_DIR = Path(__file__).resolve().parents[1]


def handler(_event: dict[str, Any], _context: Any) -> dict[str, str]:
    cfg = Config(str(_API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(_API_DIR / "migrations"))
    command.upgrade(cfg, "head")
    return {"status": "ok"}
