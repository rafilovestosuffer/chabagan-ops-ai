#!/usr/bin/env bash
# R17: start two API instances (api-1 on 8001, api-2 on 8002) on ONE shared SQLite store, then nginx on 8080.
# Then run the console against the balancer:  cd frontend && API_URL=http://127.0.0.1:8080 npm run dev
# Stop everything with:  bash scripts/r17-down.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RUN="$ROOT/backend/data/r17"
mkdir -p "$RUN"
export CHA_DB_PATH="${CHA_DB_PATH:-$ROOT/backend/data/platform.db}"   # the shared store both instances use

cd "$ROOT/backend"
for i in 1 2; do
  port=$((8000 + i))
  # .venv python directly (not "uv run"), so the pid file holds the server itself and kill stops it
  INSTANCE_NAME="api-$i" nohup .venv/bin/python -m uvicorn app.main:app --port "$port" >"$RUN/api-$i.log" 2>&1 </dev/null &
  echo $! >"$RUN/api-$i.pid"
done
cd "$ROOT"

for i in 1 2; do
  port=$((8000 + i))
  for _ in $(seq 1 30); do curl -sf "http://127.0.0.1:$port/api/readyz" >/dev/null && break; sleep 0.5; done
  echo "api-$i ready on :$port ($(curl -s "http://127.0.0.1:$port/api/readyz"))"
done

if command -v nginx >/dev/null; then
  sed -e 's/host.docker.internal/127.0.0.1/g' -e "s#access_log /dev/stdout#access_log $RUN/nginx-access.log#" \
      -e "s#^events {}#pid $RUN/nginx.pid; error_log $RUN/nginx-error.log; events {}#" \
      "$ROOT/stack/lb/nginx.conf" >"$RUN/nginx.conf"
  nginx -p "$RUN" -c "$RUN/nginx.conf"
  echo "nginx (local) on :8080"
elif command -v docker >/dev/null; then
  docker run -d --rm --name cha-lb -p 8080:8080 -v "$ROOT/stack/lb/nginx.conf:/etc/nginx/nginx.conf:ro" \
    --add-host=host.docker.internal:host-gateway nginx:1.27.2-alpine >/dev/null
  echo "nginx (docker container cha-lb) on :8080"
else
  echo "no nginx and no docker: install one of them for the balancer; the two instances are running" >&2
  exit 1
fi
for _ in $(seq 1 20); do curl -sf http://127.0.0.1:8080/lb/healthz >/dev/null && break; sleep 0.5; done
curl -s -D - -o /dev/null http://127.0.0.1:8080/api/readyz | grep -i x-served-by
