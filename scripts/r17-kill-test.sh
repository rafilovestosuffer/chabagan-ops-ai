#!/usr/bin/env bash
# R17 judge check: open an incident through the balancer, kill one instance mid-incident, keep using the API,
# then submit the same action twice with one idempotency key and show it is applied once.
# Needs scripts/r17-up.sh running. LB defaults to the balancer; pass another base URL as $1.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RUN="$ROOT/backend/data/r17"
LB="${1:-http://127.0.0.1:8080}"
SRE='"actor":"nusrat.sre","role":"sre"'
json() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)"; }

echo "1. scenario A through the balancer"
INC=$(curl -s -X POST "$LB/api/scenarios/A/run" -H 'content-type: application/json' -d '{"reading":"corrected"}' | json 'd["id"]')
echo "   incident $INC"
ACTION=$(curl -s "$LB/api/incidents/$INC" | json 'd["plan"]["actions"][0]["id"]')
curl -s -X POST "$LB/api/incidents/$INC/approvals" -H 'content-type: application/json' \
  -d "{$SRE,\"action_id\":\"$ACTION\",\"decision\":\"approve\",\"rationale\":\"r17 kill test\"}" >/dev/null
echo "   $ACTION approved"

echo "2. kill api-1 mid-incident"
kill "$(cat "$RUN/api-1.pid")" 2>/dev/null || true
T0=$(date +%s.%N)

echo "3. the API keeps answering through the balancer"
for n in 1 2 3 4 5 6; do
  code=$(curl -s -o /tmp/r17.$$ -w "%{http_code}" "$LB/api/status")
  echo "   t+$(python3 -c "print(round($(date +%s.%N)-$T0,1))")s HTTP $code served by $(json 'd["instance"]' </tmp/r17.$$)"
  sleep 1
done

echo "4. same action twice, one idempotency key"
KEY="r17-$(date +%s)"
for n in 1 2; do
  curl -s -X POST "$LB/api/incidents/$INC/actions" -H 'content-type: application/json' \
    -d "{$SRE,\"action_id\":\"$ACTION\",\"idempotency_key\":\"$KEY\"}" | json '"   replayed=" + str(d.get("replayed")) + (" (" + str(d.get("message")) + ")" if "message" in d else "")'
done
echo "   executions recorded: $(curl -s "$LB/api/incidents/$INC" | json 'len(d["executions"])') (expected 1)"
rm -f /tmp/r17.$$
