# deploy/helm/

A Helm chart that runs Syllabi on Kubernetes with **the same container image** AWS Lambda
runs (`api/Dockerfile`). Production stays on AWS (`infra/`); this chart proves the app is
portable, and CI installs it on every pull request (the **k8s-integration** job).

## What it installs (`syllabi/`)

| Part | Kind | Notes |
|---|---|---|
| `api` | Deployment (2 pods) + Service | uvicorn; ready only when the database is migrated (`GET /ready`) |
| `ingestion-worker` | Deployment | long-polls SQS for upload events; heartbeat-file probes |
| `migrate-<revision>` | Job | `alembic upgrade head`, once per install or upgrade |
| `postgres` | StatefulSet + volume | Postgres 16 + pgvector |
| `redis` | Deployment | rate limits and the 10-minute answer cache |
| `localstack` | Deployment | S3 + SQS stand-in (`localstack.enabled`) |
| settings | ConfigMap + Secret | secrets generated on install and kept across upgrades |

The app's own pods run as a non-root user with a read-only filesystem, no Linux
capabilities and no Kubernetes API token. AI uses the offline stand-ins by default
(`ai.backend: fake`), so no keys are needed; see `values.yaml` for the real models.

## Run it locally

Needs Docker, [kind](https://kind.sigs.k8s.io) and Helm (`brew install kind helm`).

```bash
make k8s                  # build, kind cluster, helm install, cluster eval, delete cluster
KEEP_CLUSTER=1 make k8s   # keep the cluster afterwards to poke around
```

`kind-test.sh` writes its own kubeconfig (`deploy/helm/.kubeconfig`, git-ignored), so your
usual `kubectl` context is never changed. To use it: `export KUBECONFIG=deploy/helm/.kubeconfig`.

## What the cluster evaluation checks (`evals/cluster.py`)

Two fictional students sign in with emailed codes, upload all five eval syllabi straight
to S3, and wait for the worker pods to index them and find deadlines. They ask all 40
questions, then one keeps asking until the hourly limit answers 429 with Retry-After.
It fails if any document isn't ready with the right page count, any deadline run didn't
finish, any question errored, or the rate limit didn't hold.
