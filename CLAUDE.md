# CLAUDE.md — ground rules for Syllabi

Read `docs/SPEC.md` first. It is the source of truth; implement one milestone per session.

## Workflow
- Implement only the milestone asked for. Write tests first, run them, stop when every acceptance criterion passes.
- Explain the plan before writing code and summarize what changed afterwards.
- Never commit without the user's go-ahead. Never commit secrets or skip failing tests.
- `make lint` and `make test` must pass before a milestone is done.

## Code rules
- Type everything. Python passes `mypy --strict`; TypeScript runs with `strict: true`.
- Short, specific comments that explain *why*; note time complexity on any loop or query over user data.
- No O(n²) loops: no nested loops over chunks, no N+1 queries, every list endpoint is paginated.
- Every database query filters by `user_id` (row-level security is a second layer, not the only one).
- Rate limits are checked before any expensive work; over-limit responses are HTTP 429 with `Retry-After`.

## Privacy rules
- No secrets in code or logs. Real keys live only in `.env` (git-ignored) or AWS Secrets Manager.
- Never log document text, question text, or email addresses. Log request ids, routes, timings, status codes.
- Send the AI model only retrieved chunks and the question — never whole documents or user emails.

## Layout
- `api/` FastAPI app (Python 3.12, uv) · `web/` React + TS + Vite · `mcp/` MCP server
- `infra/` AWS CDK · `deploy/helm/` Helm chart · `evals/` evaluation suite · `docs/` spec

## Commands
- `make dev` — start Postgres, Redis, LocalStack, the API and the web app
- `make test` · `make lint` · `make format` · `make eval`
