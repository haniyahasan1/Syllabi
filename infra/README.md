# infra/

AWS CDK (Python) for Syllabi's production deployment (**Milestone 8**).

```
browser ── CloudFront ──┬── /*      → S3 (web app, private)
                        └── /api/*  → API Gateway (HTTP API) → API Lambda (FastAPI + Mangum)
browser ── presigned POST/GET ──→ S3 uploads bucket ── ObjectCreated → worker Lambda
API Lambda ── extraction re-runs ──→ SQS ──→ worker Lambda (dead-letter queue after 3 tries)
API Lambda → DynamoDB (rate limits, answer cache), SES (sign-in codes)
all Lambdas → Secrets Manager (database URL, API keys) · Neon Postgres + pgvector
```

| Stack | What | Deployed by |
|---|---|---|
| `SyllabiGithub` | GitHub OIDC provider + deploy role (no stored AWS keys) | hand, once |
| `Syllabi` | everything in the diagram | GitHub Actions on every push to `main` |

One container image (`api/Dockerfile`, arm64) runs all three Lambdas: the API, the
worker, and a migration function that a CDK Trigger runs during each deploy, before the
new code goes live. The database URL never leaves AWS.

## Safety rules the tests check (`make test` → `tests/test_stacks.py`)

- Uploads bucket: private, encrypted, HTTPS-only, CORS only from the site's own domain.
- No secret values in Lambda environment variables; they come from Secrets Manager.
- `/api/*` is never cached, and API Gateway refuses anything that skipped CloudFront
  (a shared secret header, checked by the app).
- The GitHub role trusts only `haniyahasan1/Syllabi` on `main`, and can only assume the
  CDK deploy roles.

## One-time setup

All commands run from `infra/` with the account's credentials:
`aws login --profile syllabi-dev`, then `export AWS_PROFILE=syllabi-dev`.
Use a regular AWS account: the AWS-managed Free-plan "project" accounts block Lambda,
DynamoDB, SES, API Gateway and CloudFormation. This app uses its own toolkit stack name,
`SyllabiToolkit`, and qualifier `syllabi` (in `cdk.json`), so it never collides with
another CDK app in the same account.

```bash
# 1. Prepare the account for CDK (creates the toolkit stack and its deploy roles).
npx aws-cdk bootstrap aws://<account>/us-east-1 --toolkit-stack-name SyllabiToolkit --qualifier syllabi

# 2. Store the production settings in Secrets Manager (prints names only, never values).
DATABASE_URL="$(neon connection-string --pooled)" uv run python scripts/put_app_secret.py

# 3. Build the web app, then deploy the GitHub role and the app.
(cd ../web && npm run build)
export SYLLABI_SES_SENDER=<the address sign-in codes come from>
npx aws-cdk deploy SyllabiGithub Syllabi
```

AWS then emails the sender address a verification link: click it, or no codes can be sent.
While SES is in its sandbox, codes only reach verified addresses.

Finally, in GitHub (**Settings → Secrets and variables → Actions**): add the variable
`AWS_DEPLOY_ROLE_ARN` (the `SyllabiGithub` output) and the secret `SES_SENDER`. From then
on, every push to `main` deploys through `.github/workflows/deploy.yml`.

## Changing a secret

Run step 2 again (e.g. after rotating an API key). `JWT_SECRET` is kept unless you delete
it from the secret, because changing it signs every user out. Lambdas pick up new values
on their next cold start.
