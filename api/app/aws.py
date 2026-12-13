"""boto3 clients, pointed at LocalStack in dev and at real AWS in production."""

from functools import lru_cache

import boto3
from mypy_boto3_dynamodb import DynamoDBClient
from mypy_boto3_ses import SESClient

from app.config import get_settings


def _local_credentials() -> str | None:
    # LocalStack accepts any keys. In production this returns None, so boto3 uses the Lambda
    # execution role: no long-lived AWS keys ever live in code or config.
    return "test" if get_settings().aws_endpoint_url else None


# Clients are thread-safe and costly to build, so each is created once per process.
@lru_cache
def dynamodb_client() -> DynamoDBClient:
    s = get_settings()
    return boto3.client(
        "dynamodb",
        region_name=s.aws_region,
        endpoint_url=s.aws_endpoint_url or None,
        aws_access_key_id=_local_credentials(),
        aws_secret_access_key=_local_credentials(),
    )


@lru_cache
def ses_client() -> SESClient:
    s = get_settings()
    return boto3.client(
        "ses",
        region_name=s.aws_region,
        endpoint_url=s.aws_endpoint_url or None,
        aws_access_key_id=_local_credentials(),
        aws_secret_access_key=_local_credentials(),
    )
