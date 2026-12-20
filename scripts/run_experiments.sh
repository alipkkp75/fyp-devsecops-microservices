#!/usr/bin/env bash
# Runs the FYP experiments against the Minikube deployment and stores everything in ./results
#   1. Normal load: 10 users for 2 min (HPA enabled, minimum replicas)
#   2. BEFORE scaling: HPA removed, 1 replica of frontend & product-service,
#      gradually increasing load 10 -> 20 -> 40 -> 60 -> 80 users (Locust step shape, 10 min)
#   3. AFTER scaling: HPA enabled, the same gradual load (replicas grow automatically)
#   4. Fault tolerance: delete a pod while probing the app
#   5. Rolling update: frontend v1 -> v2 while probing the app
# Usage (as the user that owns minikube): bash scripts/run_experiments.sh   [PHASE=after to resume at step 3]
set -uo pipefail
cd "$(dirname "$0")/.."
NS=fyp; R=results; mkdir -p "$R"; chmod 777 "$R"
HOST="http://$(minikube ip):30080"
LOCUST_IMAGE=locustio/locust:latest

log() { echo "[$(date +%T)] $*" | tee -a "$R/experiments.log"; }
snapshot() { # label
  { echo "== $1 @ $(date +%T)"; kubectl -n $NS get hpa 2>/dev/null; kubectl -n $NS get deploy; kubectl -n $NS top pods; echo; } >> "$R/snapshots.txt" 2>&1
}
locust_run() { # name [extra locust args...]
  local name=$1; shift
  log "Locust run '$name' $*"
  docker run --rm --network host -e LOAD_SHAPE="${LOAD_SHAPE:-}" \
    -v "$PWD/load:/mnt/locust:ro" -v "$PWD/$R:/mnt/results" "$LOCUST_IMAGE" \
    -f /mnt/locust/locustfile.py --headless -H "$HOST" "$@" \
    --csv "/mnt/results/$name" --csv-full-history --html "/mnt/results/$name.html" --only-summary \
    > "$R/$name-console.txt" 2>&1
  grep -E "Aggregated" "$R/$name-console.txt" | head -1 | tee -a "$R/experiments.log"
}
start_watch() { bash scripts/watch_scaling.sh "$R/$1-scaling.csv" > /dev/null 2>&1 & echo $!; }
periodic_snapshots() { # label interval count
  for i in $(seq 1 "$3"); do sleep "$2"; snapshot "$1 (t=$((i*$2))s)"; done
}

log "Target: $HOST"; snapshot "initial state"
if [ "${PHASE:-all}" != after ]; then

# ---------- 1. Normal load with HPA ----------
locust_run normal-load -u 10 -r 2 -t 2m
snapshot "after normal load"

# ---------- 2. BEFORE scaling: no HPA, single replica ----------
log "BEFORE scaling: removing HPA, frontend & product-service pinned to 1 replica"
kubectl -n $NS delete hpa frontend-hpa product-service-hpa
kubectl -n $NS scale deploy/frontend deploy/product-service --replicas=1
kubectl -n $NS rollout status deploy/frontend --timeout=120s; sleep 30
W=$(start_watch before-scaling); periodic_snapshots "before scaling" 120 5 & P=$!
LOAD_SHAPE=step locust_run before-scaling
kill "$W" "$P" 2>/dev/null; wait 2>/dev/null
snapshot "end of before-scaling run"

log "Cooling down 90s"; sleep 90
fi

# ---------- 3. AFTER scaling: HPA enabled ----------
log "AFTER scaling: re-applying HPA (product-service 1-6, frontend 2-5)"
kubectl apply -f k8s/20-hpa.yaml; sleep 45
W=$(start_watch after-scaling); periodic_snapshots "after scaling" 120 5 & P=$!
LOAD_SHAPE=step locust_run after-scaling
kill "$P" 2>/dev/null
snapshot "end of after-scaling run"
log "Observing scale-down for 4 minutes"; sleep 240
kill "$W" 2>/dev/null; wait 2>/dev/null
snapshot "after scale-down"

# ---------- 4. Fault tolerance ----------
log "Fault test: deleting an order-service pod"
bash scripts/fault_test.sh order-service > "$R/fault-test.txt" 2>&1; tail -1 "$R/fault-test.txt" | tee -a "$R/experiments.log"

# ---------- 5. Rolling update ----------
log "Rolling update: frontend v1 -> v2"
bash scripts/rolling_update.sh v2 > "$R/rolling-update.txt" 2>&1; tail -2 "$R/rolling-update.txt" | tee -a "$R/experiments.log"

log "All experiments finished"
