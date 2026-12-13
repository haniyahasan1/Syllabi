#!/usr/bin/env bash
# Start the e2e API and worker (called by Playwright with the env from e2e/env.ts).
# Fresh state every run: database recreated, Redis DB flushed, outbox emptied, and a new
# SQS queue. (Reusing one queue is unreliable: a worker killed mid long-poll at the end of
# the previous run can leave a dead receive that swallows this run's first upload event.)
set -euo pipefail
cd "$(dirname "$0")/../../api"
export PATH="$HOME/.local/bin:$PATH"

mkdir -p "$(dirname "$EMAIL_OUTBOX_PATH")"
: > "$EMAIL_OUTBOX_PATH"
INGEST_QUEUE_NAME=$(uv run python - <<'PY'
import json
import os
import uuid

import boto3
import redis
from sqlalchemy import create_engine, make_url, text

url = make_url(os.environ["DATABASE_URL"])
admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
with admin.connect() as conn:
    # Name comes from our own e2e config, never from user input.
    conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
    conn.execute(text(f'CREATE DATABASE "{url.database}"'))
redis.Redis.from_url(os.environ["REDIS_URL"]).flushdb()

aws = {"endpoint_url": "http://localhost:4566", "region_name": "us-east-1",
       "aws_access_key_id": "test", "aws_secret_access_key": "test"}
sqs, s3 = boto3.client("sqs", **aws), boto3.client("s3", **aws)
prefix = os.environ["INGEST_QUEUE_NAME"] + "-run-"
for old in sqs.list_queues(QueueNamePrefix=prefix).get("QueueUrls", []):
    sqs.delete_queue(QueueUrl=old)
name = prefix + uuid.uuid4().hex[:8]
sqs.create_queue(QueueName=name, Attributes={"VisibilityTimeout": "120"})
s3.put_bucket_notification_configuration(
    Bucket=os.environ["S3_BUCKET"],
    NotificationConfiguration=json.loads(json.dumps({"QueueConfigurations": [{
        "QueueArn": f"arn:aws:sqs:us-east-1:000000000000:{name}",
        "Events": ["s3:ObjectCreated:*"],
        "Filter": {"Key": {"FilterRules": [{"Name": "prefix", "Value": "users/"},
                                           {"Name": "suffix", "Value": ".pdf"}]}},
    }]})),
)
print(name)
PY
)
export INGEST_QUEUE_NAME
uv run alembic upgrade head

uv run python -m app.ingestion.worker &
WORKER=$!
trap 'kill $WORKER 2>/dev/null' EXIT INT TERM
uv run uvicorn app.main:app --port "$API_PORT"
