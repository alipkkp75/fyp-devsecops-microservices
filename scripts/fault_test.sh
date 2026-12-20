#!/usr/bin/env bash
# Fault-tolerance demo: kill a pod and verify Kubernetes recreates it while the app stays available.
set -uo pipefail
NS=fyp; APP=${1:-order-service}
URL="http://$(minikube ip):30080/api/status"
echo "== Pods before failure"; kubectl -n $NS get pods -l app=$APP -o wide
VICTIM=$(kubectl -n $NS get pods -l app=$APP -o jsonpath='{.items[0].metadata.name}')
echo "== Deleting pod $VICTIM at $(date +%T)"
kubectl -n $NS delete pod "$VICTIM" --wait=false
# probe availability while Kubernetes recovers
ok=0; fail=0
for i in $(seq 1 30); do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "$URL"); [ "$code" = 200 ] && ok=$((ok+1)) || fail=$((fail+1))
  echo "$(date +%T) probe $i -> HTTP $code | $(kubectl -n $NS get pods -l app=$APP --no-headers | awk '{printf "%s(%s) ", $1, $3}')"
  sleep 1
done
echo "== Pods after recovery"; kubectl -n $NS get pods -l app=$APP -o wide
kubectl -n $NS get events --field-selector involvedObject.kind=Pod --sort-by=.lastTimestamp | grep -i $APP | tail -8
echo "== Availability during failure: $ok OK / $fail failed probes"
