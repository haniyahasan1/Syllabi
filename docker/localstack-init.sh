#!/bin/bash
# Runs inside LocalStack once it is ready. Creates everything dev and tests need.
# Dev, test and e2e (the browser test) get separate buckets and queues, so a running dev
# worker never consumes the upload events that tests are waiting for.
set -euo pipefail

ACCOUNT=000000000000
REGION=us-east-1

for ENV in dev test e2e; do
  BUCKET="syllabi-uploads-$ENV"
  QUEUE="syllabi-ingest-$ENV"

  # Private bucket: block all public access, matching the production bucket policy.
  awslocal s3 mb "s3://$BUCKET"
  awslocal s3api put-public-access-block --bucket "$BUCKET" \
    --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true

  # Ingestion queue. Visibility timeout > worst-case ingestion time, so a message isn't
  # handed to a second worker while the first is still indexing it.
  awslocal sqs create-queue --queue-name "$QUEUE" \
    --attributes VisibilityTimeout=120 > /dev/null

  # Every new PDF under users/ sends an S3 event to the queue: the local stand-in for
  # production's S3 -> Lambda trigger. The worker reads the same event format either way.
  awslocal s3api put-bucket-notification-configuration --bucket "$BUCKET" \
    --notification-configuration "{
      \"QueueConfigurations\": [{
        \"QueueArn\": \"arn:aws:sqs:$REGION:$ACCOUNT:$QUEUE\",
        \"Events\": [\"s3:ObjectCreated:*\"],
        \"Filter\": {\"Key\": {\"FilterRules\": [
          {\"Name\": \"prefix\", \"Value\": \"users/\"},
          {\"Name\": \"suffix\", \"Value\": \".pdf\"}
        ]}}
      }]
    }"
done

# The browser uploads straight to S3 from the web app's origin, so the bucket must allow it.
# Dev serves the web app on :5173; the end-to-end browser test on :5174.
cors() {
  awslocal s3api put-bucket-cors --bucket "$1" --cors-configuration "{
    \"CORSRules\": [{
      \"AllowedOrigins\": [\"$2\"],
      \"AllowedMethods\": [\"POST\", \"GET\"],
      \"AllowedHeaders\": [\"*\"],
      \"MaxAgeSeconds\": 3000
    }]
  }"
}
cors syllabi-uploads-dev http://localhost:5173
cors syllabi-uploads-e2e http://localhost:5174

awslocal ses verify-email-identity --email-address no-reply@syllabi.local

# Rate-limit buckets for the DynamoDB backend: one item per bucket, keyed by "pk".
# On-demand billing matches production; expired buckets are cleaned up via TTL.
awslocal dynamodb create-table --table-name syllabi-rate-limits-dev \
  --attribute-definitions AttributeName=pk,AttributeType=S \
  --key-schema AttributeName=pk,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST > /dev/null
awslocal dynamodb update-time-to-live --table-name syllabi-rate-limits-dev \
  --time-to-live-specification Enabled=true,AttributeName=expires_at > /dev/null

# The 10-minute answer cache when ANSWER_CACHE_BACKEND=dynamodb (the AWS setup).
awslocal dynamodb create-table --table-name syllabi-answer-cache-dev \
  --attribute-definitions AttributeName=pk,AttributeType=S \
  --key-schema AttributeName=pk,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST > /dev/null
awslocal dynamodb update-time-to-live --table-name syllabi-answer-cache-dev \
  --time-to-live-specification Enabled=true,AttributeName=expires_at > /dev/null

touch /tmp/syllabi-ready   # signals the healthcheck that setup is complete
