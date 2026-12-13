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

## Other commands

| Command | What it does |
|---|---|
| `make test` | Run all API, MCP server and web unit tests |
| `make e2e` | Browser test of the whole first session (Playwright, no AI cost) |
| `make lint` | ruff, mypy --strict, and TypeScript type-check |
| `make format` | Auto-format Python code |
| `make eval` | Answer and extraction quality report (Milestone 7) |
| `make down` | Stop the Docker services |
