#!/usr/bin/env bash
# Stop what scripts/r17-up.sh started: both API instances and the balancer.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RUN="$ROOT/backend/data/r17"
for i in 1 2; do
  kill "$(cat "$RUN/api-$i.pid" 2>/dev/null)" 2>/dev/null
  rm -f "$RUN/api-$i.pid"
done
[ -f "$RUN/nginx.pid" ] && nginx -p "$RUN" -c "$RUN/nginx.conf" -s stop 2>/dev/null
command -v docker >/dev/null && docker stop cha-lb >/dev/null 2>&1
echo "stopped"
