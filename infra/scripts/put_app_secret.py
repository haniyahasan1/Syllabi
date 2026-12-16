"""Create or update the `syllabi/app` secret in AWS Secrets Manager. Prints no values.

Sources, so nothing secret is ever typed into a chat, a terminal history or the repo:
- DATABASE_URL: from the environment, e.g. piped from the Neon CLI:
      DATABASE_URL="$(neon connection-string --pooled)" uv run python scripts/put_app_secret.py
- ANTHROPIC_API_KEY, VOYAGE_API_KEY: from the environment, else from the repo's .env file.
- JWT_SECRET: kept if the secret already has one (rotating it signs everyone out),
  otherwise freshly generated. Nobody ever needs to see it.

Run with the AWS profile for the target account (AWS_PROFILE=syllabi-dev).
"""

import json
import os
import secrets
import sys
from pathlib import Path

import boto3

SECRET_NAME = "syllabi/app"  # noqa: S105 (a name, not a value)
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def read_env_file(path: Path) -> dict[str, str]:
    """Minimal KEY=value parser for the repo's .env (no export, no multi-line values)."""
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.lstrip().startswith("#"):
                values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def main() -> None:
    file_values = read_env_file(ENV_FILE)

    def pick(name: str) -> str:
        return (os.environ.get(name) or file_values.get(name) or "").strip()

    database_url = os.environ.get("DATABASE_URL", "").strip()
    if not database_url.startswith(("postgresql://", "postgres://")):
        sys.exit("DATABASE_URL must be set to the Neon connection string (see the docstring).")
    if "localhost" in database_url:
        sys.exit("DATABASE_URL points at localhost: use the Neon connection string instead.")

    sm = boto3.client("secretsmanager", region_name="us-east-1")
    try:
        current = json.loads(sm.get_secret_value(SecretId=SECRET_NAME)["SecretString"])
    except sm.exceptions.ResourceNotFoundException:
        current = None

    values = {
        "DATABASE_URL": database_url,
        "ANTHROPIC_API_KEY": pick("ANTHROPIC_API_KEY"),
        "VOYAGE_API_KEY": pick("VOYAGE_API_KEY"),
        "JWT_SECRET": (current or {}).get("JWT_SECRET") or secrets.token_hex(32),
    }
    missing = [key for key, value in values.items() if not value]
    if missing:
        sys.exit(f"Missing values for: {', '.join(missing)}")

    body = json.dumps(values)
    if current is None:
        sm.create_secret(
            Name=SECRET_NAME,
            Description="Syllabi production settings: database URL, API keys, JWT secret",
            SecretString=body,
        )
        print(f"Created {SECRET_NAME} with: {', '.join(sorted(values))}")
    else:
        sm.put_secret_value(SecretId=SECRET_NAME, SecretString=body)
        print(f"Updated {SECRET_NAME} with: {', '.join(sorted(values))}")


if __name__ == "__main__":
    main()
