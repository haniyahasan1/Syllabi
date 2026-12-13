# Syllabi

Upload your course syllabi and ask questions about them. Answers cite the exact page, and every deadline is pulled into one calendar.

> 🚧 Work in progress. See [docs/SPEC.md](docs/SPEC.md) for the full design and build plan.

## Run locally

Requirements: [uv](https://docs.astral.sh/uv/), Node 20+, Docker.

```bash
cp .env.example .env   # fill in keys as later milestones need them
make dev               # Postgres, Redis, LocalStack, API (:8000), web (:5173)
```

Check the API: `curl http://localhost:8000/health` → `{"status":"ok"}`

## Use it from Claude Desktop

The [MCP server](mcp/README.md) lets Claude Desktop search your syllabi and list your deadlines (read-only). Create an access token in **Settings → Connect Claude Desktop** and follow [mcp/README.md](mcp/README.md).

## Evaluation

`make eval` measures answer and deadline-extraction quality on 5 fictional syllabi with 40 labelled questions (8 of them unanswerable). It fails if citation accuracy drops below 85% or extraction recall below 90%. It runs in GitHub Actions whenever retrieval, prompts, ingestion, extraction or the eval set change. See [evals/README.md](evals/README.md).

<!-- eval:start -->
_Last run 2026-12-13 with claude-opus-5-5 + voyage-3.5: 5 fictional syllabi, 40 questions (8 unanswerable), 45 labelled deadlines._

| Metric | Result | Threshold |
|---|---|---|
| Citation accuracy (cited page matches expected) | 96.9% (31/32) | ≥ 85% |
| Not-found accuracy (unanswerable questions) | 100.0% (8/8) | — |
| Extraction recall | 100.0% (45/45) | ≥ 90% |
| Extraction precision | 100.0% (45/45) | — |
| Deadline weight accuracy | 100.0% (44/44) | — |
<!-- eval:end -->

## Other commands

| Command | What it does |
|---|---|
| `make test` | Run all API, MCP server and web unit tests |
| `make e2e` | Browser test of the whole first session (Playwright, no AI cost) |
| `make lint` | ruff, mypy --strict, and TypeScript type-check |
| `make format` | Auto-format Python code |
| `make eval` | Answer and extraction quality report with real Claude and Voyage (about $2–3 a run) |
| `make down` | Stop the Docker services |
