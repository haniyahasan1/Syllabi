"""Load secrets from AWS Secrets Manager into the environment, once per Lambda cold start.

Lambda environment variables are visible to anyone who can read the function's
configuration, so real secrets live in Secrets Manager. `SECRET_IDS` lists the secrets
(names or ARNs, comma-separated); each is a JSON object of setting names to values.

This module must not import app.config or app.aws: it runs *before* settings are read,
because JWT_SECRET (a required setting) only exists once the secrets are loaded.
"""

import json
import os
from collections.abc import MutableMapping
from typing import Any, Protocol

import boto3

# Only these settings may come from a secret. A stray or misspelt key fails loudly instead
# of silently changing behaviour (e.g. a secret can never switch APP_ENV or a backend).
ALLOWED_KEYS = frozenset(
    {
        "DATABASE_URL",
        "JWT_SECRET",
        "ANTHROPIC_API_KEY",
        "VOYAGE_API_KEY",
        "ORIGIN_VERIFY_SECRET",
    }
)


class SecretsClient(Protocol):
    def get_secret_value(self, SecretId: str) -> Any: ...  # noqa: N803 (boto3's name)


def load_secrets_into_env(
    env: MutableMapping[str, str] | None = None, client: SecretsClient | None = None
) -> None:
    """Copy each secret's keys into `env` (default: os.environ). O(secrets x keys).

    A variable that is already set wins, so a value can be overridden when debugging.
    """
    target = os.environ if env is None else env
    ids = [part.strip() for part in target.get("SECRET_IDS", "").split(",") if part.strip()]
    if not ids:
        return
    sm = client or boto3.client("secretsmanager")  # region and credentials from Lambda
    for secret_id in ids:
        values = json.loads(sm.get_secret_value(SecretId=secret_id)["SecretString"])
        unexpected = sorted(set(values) - ALLOWED_KEYS)
        if unexpected:
            # Names only, never values: this message ends up in CloudWatch logs.
            raise ValueError(f"unexpected keys in secret: {', '.join(unexpected)}")
        for key, value in values.items():
            target.setdefault(key, str(value))
