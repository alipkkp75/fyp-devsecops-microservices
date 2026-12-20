#!/usr/bin/env bash
# Gradually increasing load generator for the HPA demonstration (no extra tools needed).
# Runs busybox pods inside the cluster that hammer the CPU-heavy product-service search API.
# Usage: ./load/hpa_load.sh [max_workers] [seconds_per_step]
set -euo pipefail
MAX=${1:-6}; STEP_SECS=${2:-60}; NS=fyp
cleanup() { kubectl -n $NS delete pod -l role=load-generator --ignore-not-found --wait=false; }
trap cleanup EXIT
for i in $(seq 1 "$MAX"); do
  echo "[$(date +%T)] starting load worker $i/$MAX"
  kubectl -n $NS run "load-gen-$i" --labels=role=load-generator --restart=Never --image=busybox:1.36 -- \
    /bin/sh -c 'while true; do wget -q -O- "http://product-service:5002/api/products/search?q=lap" >/dev/null; done'
  end=$((SECONDS + STEP_SECS))
  while [ $SECONDS -lt $end ]; do
    kubectl -n $NS get hpa product-service-hpa --no-headers | awk -v t="$(date +%T)" '{print t, "HPA", $1, "cpu="$3, "replicas="$6}'
    sleep 15
  done
done
echo "[$(date +%T)] peak load reached, holding for ${STEP_SECS}s"; sleep "$STEP_SECS"
