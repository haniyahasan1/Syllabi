#!/usr/bin/env bash
# The Kubernetes integration test, identical locally (`make k8s`) and in CI (k8s.yml):
#   1. build the api/ image (the one AWS Lambda runs) and load it into a kind cluster
#   2. helm install the chart and wait until every pod is Ready and the migrate Job is done
#   3. run evals/cluster.py against it through port-forwards
# Uses its own kubeconfig file, so your usual kubectl context is never touched.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
CLUSTER=${KIND_CLUSTER:-syllabi}
RELEASE=syllabi
IMAGE=syllabi:ci
export KUBECONFIG="${KIND_KUBECONFIG:-$ROOT/deploy/helm/.kubeconfig}"

step() { printf '\n==> %s\n' "$*"; }

PIDS=()
cleanup() {
  status=$?
  for pid in "${PIDS[@]:-}"; do [ -n "$pid" ] && kill "$pid" 2>/dev/null || true; done
  if [ "$status" -ne 0 ]; then
    # What went wrong, without request content: the app logs routes, ids and timings only.
    step "Failed: cluster state for debugging"
    kubectl get pods -o wide || true
    kubectl get events --sort-by=.lastTimestamp | tail -30 || true
    kubectl logs -l "app.kubernetes.io/instance=$RELEASE" --all-containers --prefix --tail=40 || true
  fi
  if [ "${KEEP_CLUSTER:-0}" != "1" ] && [ "${CI:-}" != "true" ]; then
    step "Deleting the kind cluster (KEEP_CLUSTER=1 keeps it)"
    kind delete cluster --name "$CLUSTER" || true
  fi
  exit "$status"
}
trap cleanup EXIT

step "Building $IMAGE from api/Dockerfile"
docker build --quiet -t "$IMAGE" "$ROOT/api"

step "Starting kind cluster '$CLUSTER'"
if kind get clusters | grep -qx "$CLUSTER"; then
  kind export kubeconfig --name "$CLUSTER"
else
  kind create cluster --name "$CLUSTER" --wait 120s
fi
kind load docker-image "$IMAGE" --name "$CLUSTER"

step "Installing the chart"
helm lint --strict "$ROOT/deploy/helm/syllabi"
# --wait: every Deployment/StatefulSet pod passes its readiness probe.
# --wait-for-jobs: the migrate Job has finished.
helm upgrade --install "$RELEASE" "$ROOT/deploy/helm/syllabi" \
  --set image.repository="${IMAGE%%:*}" --set image.tag="${IMAGE##*:}" \
  --wait --wait-for-jobs --timeout 10m
kubectl get pods

step "Port-forwarding the API (:8080) and S3 (:4566)"
kubectl port-forward "svc/$RELEASE-api" 8080:80 > /dev/null & PIDS+=($!)
kubectl port-forward "svc/$RELEASE-localstack" 4566:4566 > /dev/null & PIDS+=($!)
for _ in $(seq 30); do
  curl -fs http://localhost:8080/ready > /dev/null && break
  sleep 1
done

step "Running the cluster evaluation"
cd "$ROOT/api"
uv run python ../evals/cluster.py --api http://localhost:8080 --s3 http://localhost:4566 \
  --selector "app.kubernetes.io/instance=$RELEASE,app.kubernetes.io/component=api"
