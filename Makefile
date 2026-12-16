# Syllabi developer commands. Run `make help` to list them.
.DEFAULT_GOAL := help
.PHONY: help setup services migrate dev down test e2e k8s lint format eval eval-readme

help: ## List available commands
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-12s %s\n", $$1, $$2}'

setup: ## Install Python and Node dependencies, create .env if missing
	@test -f .env || cp .env.example .env
	cd api && uv sync
	cd mcp && uv sync
	cd infra && uv sync
	cd web && npm install

services: ## Start Postgres, Redis and LocalStack and wait until healthy
	docker compose up -d --wait

migrate: ## Apply database migrations to the dev database
	cd api && uv run alembic upgrade head

dev: setup services migrate ## Start everything: services, API :8000, ingestion worker, web :5173
	@echo "API → http://localhost:8000/health   Web → http://localhost:5173   (Ctrl-C to stop)"
	@# Run API, ingestion worker and web in parallel; `kill 0` stops all three on Ctrl-C.
	@trap 'kill 0' INT TERM EXIT; \
	  (cd api && uv run uvicorn app.main:app --reload --port 8000) & \
	  (cd api && uv run python -m app.ingestion.worker) & \
	  (cd web && npm run dev) & \
	  wait

down: ## Stop the Docker services (data volumes are kept)
	docker compose down

test: services ## Run API, MCP server, infra and web tests (API tests use the Docker services)
	cd api && uv run pytest
	cd evals && ../api/.venv/bin/python -m pytest -q -p no:cacheprovider .
	cd api && uv run python ../evals/run.py --fake > /dev/null  # the eval harness runs end to end (free)
	cd mcp && uv run pytest
	cd infra && uv run pytest  # synthesized AWS templates (offline)
	cd web && npm test

e2e: services ## Browser test of the first session (own ports, DB, bucket and queue; no AI cost)
	cd web && npx playwright test

k8s: ## Kubernetes test: kind cluster + Helm chart + cluster eval (free; needs kind, helm)
	deploy/helm/kind-test.sh

lint: ## ruff (lint + format check), mypy --strict, TypeScript type-check, helm lint
	cd api && uv run ruff check . ../evals && uv run ruff format --check . ../evals && uv run mypy app tests migrations
	cd api && MYPYPATH=../evals uv run mypy ../evals
	cd mcp && uv run ruff check . && uv run ruff format --check . && uv run mypy src tests
	cd infra && uv run ruff check . && uv run ruff format --check . && uv run mypy syllabi_infra tests app.py scripts
	cd web && npm run typecheck
	@# helm comes preinstalled on CI runners; locally it's optional (brew install helm).
	@if command -v helm > /dev/null; then helm lint --strict --quiet deploy/helm/syllabi; \
	  else echo "helm not installed: skipping chart lint"; fi

format: ## Auto-fix lint issues and format Python code
	cd api && uv run ruff check --fix . ../evals && uv run ruff format . ../evals
	cd mcp && uv run ruff check --fix . && uv run ruff format .
	cd infra && uv run ruff check --fix . && uv run ruff format .

eval: services ## Answer + extraction quality with real Claude/Voyage (~$2-3); fails below thresholds
	cd api && uv run python ../evals/run.py

eval-readme: services ## Run the eval and update the results table in README.md
	cd api && uv run python ../evals/run.py --write-readme
