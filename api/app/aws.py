"""boto3 clients, pointed at LocalStack in dev and at real AWS in production."""

from functools import lru_cache
from typing import Any

import boto3
from botocore.config import Config
from mypy_boto3_dynamodb import DynamoDBClient
from mypy_boto3_s3 import S3Client
from mypy_boto3_ses import SESClient
from mypy_boto3_sqs import SQSClient

from app.config import get_settings


def _client_kwargs() -> dict[str, Any]:
    s = get_settings()
    endpoint = s.aws_endpoint_url or None
    # LocalStack accepts any keys. In production the keys are None, so boto3 uses the Lambda
    # execution role: no long-lived AWS keys ever live in code or config.
    local_key = "test" if endpoint else None
    return {
        "region_name": s.aws_region,
        "endpoint_url": endpoint,
        "aws_access_key_id": local_key,
        "aws_secret_access_key": local_key,
    }


# Clients are thread-safe and costly to build, so each is created once per process.
@lru_cache
def dynamodb_client() -> DynamoDBClient:
    return boto3.client("dynamodb", **_client_kwargs())


@lru_cache
def ses_client() -> SESClient:
    return boto3.client("ses", **_client_kwargs())


@lru_cache
def sqs_client() -> SQSClient:
    return boto3.client("sqs", **_client_kwargs())


@lru_cache
def s3_client() -> S3Client:
    # LocalStack serves buckets by path (localhost:4566/bucket); real S3 uses bucket subdomains.
    config = Config(
        signature_version="s3v4",
        s3={"addressing_style": "path" if get_settings().aws_endpoint_url else "virtual"},
    )
    return boto3.client("s3", config=config, **_client_kwargs())
