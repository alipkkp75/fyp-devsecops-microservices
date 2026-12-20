#!/usr/bin/env bash
# Records HPA/replica/CPU changes every 15s to a log file (used for the report's scaling table)
OUT=${1:-scaling-$(date +%Y%m%d-%H%M%S).log}
echo "time,hpa,cpu_target,current_replicas,desired_replicas" | tee "$OUT"
while true; do
  kubectl -n fyp get hpa -o jsonpath='{range .items[*]}{.metadata.name},{.status.currentMetrics[0].resource.current.averageUtilization}%/{.spec.metrics[0].resource.target.averageUtilization}%,{.status.currentReplicas},{.status.desiredReplicas}{"\n"}{end}' \
    | sed "s/^/$(date +%T),/" | tee -a "$OUT"
  sleep 15
done
