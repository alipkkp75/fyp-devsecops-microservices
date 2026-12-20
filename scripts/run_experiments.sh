#!/usr/bin/env bash
# Runs the FYP experiments against the Minikube deployment and stores everything in ./results
#   1. Normal load  (10 users)  with HPA enabled
#   2. High load    (60 users)  BEFORE scaling: HPA removed, 1 replica of frontend & product-service
#   3. High load    (60 users)  AFTER scaling:  HPA enabled (replicas grow automatically)
#   4. Fault tolerance: delete a pod while probing the app
#   5. Rolling update: frontend v1 -> v2 while probing the app
# Usage (as the user that owns minikube): bash scripts/run_experiments.sh
set -uo pipefail
cd "$(dirname "$0")/.."
NS=fyp; R=results; mkdir -p "$R"; chmod 777 "$R"
HOST="http://$(minikube ip):30080"
LOCUST_IMAGE=locustio/locust:latest

log() { echo "[$(date +%T)] $*" | tee -a "$R/experiments.log"; }
snapshot() { # name
  { echo "== $1 @ $(date +%T)"; kubectl -n $NS get hpa; kubectl -n $NS get deploy; kubectl -n $NS top pods; } >> "$R/snapshots.txt" 2>&1
}
locust_run() { # name users spawn_rate duration
  log "Locust run '$1': $2 users, spawn $3/s, $4"
  docker run --rm --network host -v "$PWD/load:/mnt/locust:ro" -v "$PWD/$R:/mnt/results" "$LOCUST_IMAGE" \
    -f /mnt/locust/locustfile.py --headless -H "$HOST" -u "$2" -r "$3" -t "$4" \
    --csv "/mnt/results/$1" --html "/mnt/results/$1.html" --only-summary > "$R/$1-console.txt" 2>&1
  grep -E "Aggregated|Name|----" "$R/$1-console.txt" | head -4 | tee -a "$R/experiments.log"
}
watch_hpa() { bash scripts/watch_scaling.sh "$R/$1-scaling.csv" > /dev/null 2>&1 & echo $!; }

log "Target: $HOST"; snapshot "initial state"

# ---------- 1. Normal load with HPA ----------
locust_run normal-load 10 2 2m; snapshot "after normal load"

# ---------- 2. High load BEFORE scaling (no HPA, single replica) ----------
log "Removing HPA and pinning frontend & product-service to 1 replica"
kubectl -n $NS delete hpa frontend-hpa product-service-hpa
kubectl -n $NS scale deploy/frontend deploy/product-service --replicas=1
kubectl -n $NS rollout status deploy/frontend --timeout=120s; sleep 20
snapshot "before scaling - idle"
W=$(watch_hpa before-scaling)
( sleep 120; snapshot "before scaling - under high load" ) &
locust_run high-load-before-scaling 60 5 3m
kill "$W" 2>/dev/null; wait 2>/dev/null

log "Cooling down 60s"; sleep 60

# ---------- 3. High load AFTER scaling (HPA enabled) ----------
log "Re-applying HPA"
kubectl apply -f k8s/20-hpa.yaml
sleep 30
W=$(watch_hpa after-scaling)
( sleep 150; snapshot "after scaling - under high load (HPA)" ) &
locust_run high-load-after-scaling 60 5 4m
snapshot "after scaling - end of load"
log "Watching scale-down for 6 minutes"; sleep 360
kill "$W" 2>/dev/null; wait 2>/dev/null
snapshot "after scale-down"

# ---------- 4. Fault tolerance ----------
log "Fault test: deleting an order-service pod"
bash scripts/fault_test.sh order-service > "$R/fault-test.txt" 2>&1; tail -1 "$R/fault-test.txt" | tee -a "$R/experiments.log"

# ---------- 5. Rolling update ----------
log "Rolling update: frontend v1 -> v2"
bash scripts/rolling_update.sh v2 > "$R/rolling-update.txt" 2>&1; tail -2 "$R/rolling-update.txt" | tee -a "$R/experiments.log"

log "All experiments finished"
