#!/usr/bin/env bash
# Rolling-update demo: change frontend version v1 -> v2 and probe availability during the rollout.
set -uo pipefail
NS=fyp; NEW_VERSION=${1:-v2}
URL="http://$(minikube ip):30080/"
echo "== Current version: $(curl -s $URL | grep -o 'id="app-version">[^<]*' | cut -d'>' -f2)"
kubectl -n $NS set env deployment/frontend APP_VERSION="$NEW_VERSION"
kubectl -n $NS annotate deployment/frontend kubernetes.io/change-cause="Upgrade frontend to $NEW_VERSION" --overwrite
ok=0; fail=0
( kubectl -n $NS rollout status deployment/frontend --timeout=180s ) &
RP=$!
while kill -0 $RP 2>/dev/null; do
  out=$(curl -s --max-time 3 -w ' HTTP%{http_code}' $URL); code=${out##* }
  ver=$(echo "$out" | grep -o 'id="app-version">[^<]*' | cut -d'>' -f2)
  [ "$code" = HTTP200 ] && ok=$((ok+1)) || fail=$((fail+1))
  echo "$(date +%T) $code version=$ver"; sleep 0.5
done
echo "== Rollout history"; kubectl -n $NS rollout history deployment/frontend
echo "== Availability during rollout: $ok OK / $fail failed requests"
echo "== New version: $(curl -s $URL | grep -o 'id="app-version">[^<]*' | cut -d'>' -f2)"
