#!/bin/bash
# Runs inside LocalStack once it is ready: create the private uploads bucket and
# verify the sender address so SES accepts sign-in emails locally.
set -euo pipefail

awslocal s3 mb s3://syllabi-uploads-dev
# Block all public access, matching the production bucket policy.
awslocal s3api put-public-access-block --bucket syllabi-uploads-dev \
  --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
awslocal ses verify-email-identity --email-address no-reply@syllabi.local

# Rate-limit buckets for the DynamoDB backend: one item per bucket, keyed by "pk".
# On-demand billing matches production; expired buckets are cleaned up via TTL.
awslocal dynamodb create-table --table-name syllabi-rate-limits-dev \
  --attribute-definitions AttributeName=pk,AttributeType=S \
  --key-schema AttributeName=pk,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST > /dev/null
awslocal dynamodb update-time-to-live --table-name syllabi-rate-limits-dev \
  --time-to-live-specification Enabled=true,AttributeName=expires_at > /dev/null

touch /tmp/syllabi-ready   # signals the healthcheck that setup is complete
