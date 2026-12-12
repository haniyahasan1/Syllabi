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
