#!/usr/bin/env bash
# Benchmark SmartPark: PostgreSQL vs MongoDB vs MongoDB+Redis, with k6 through the grafana/k6 image.
# Uses throwaway containers named sp-perf-* on random localhost ports. Cleans up on exit.
#
# Usage: perf/run.sh            (env: VUS=10 DURATION=20s RESULTS_DIR=<dir>)
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$ROOT/.venv/bin/python"
VUS="${VUS:-10}"
DURATION="${DURATION:-20s}"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/smartpark-perf.XXXXXX")"
RESULTS="${RESULTS_DIR:-$WORK/results}"
mkdir -p "$RESULTS"
ADMIN_EMAIL="perf.admin@smartpark-perf.com"
PERF_ADMIN_PASSWORD="$(openssl rand -hex 12)"
JWT_SECRET_KEY="$(openssl rand -hex 32)"
APP_PID=""
FAILED=()

if (( VUS > 30 )); then
  echo "VUS=$VUS supera el pool de escritura del seed (30)." >&2
  exit 2
fi

free_port() {
  "$PY" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'
}

wait_until() { # seconds command...
  local seconds=$1 deadline
  shift
  deadline=$((SECONDS + seconds))
  while (( SECONDS < deadline )); do
    if "$@" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  echo "no listo tras ${seconds}s: $*" >&2
  return 1
}

stop_app() {
  if [[ -n "$APP_PID" ]]; then
    kill "$APP_PID" 2>/dev/null
    wait "$APP_PID" 2>/dev/null
    APP_PID=""
  fi
}

cleanup() {
  stop_app
  docker rm -f sp-perf-mongo sp-perf-redis sp-perf-pg >/dev/null 2>&1
  rm -f "$WORK"/seed-*.json
}
trap cleanup EXIT INT TERM

start_infra() { # backend redis_enabled
  local backend=$1 redis=$2
  # The published host port accepts connections before the database inside the container is
  # ready (Docker proxy), so readiness is checked by asking the server itself.
  if [[ $backend == postgresql ]]; then
    docker run -d --rm --name sp-perf-pg -p "127.0.0.1:$PG_PORT:5432" \
      -e POSTGRES_USER=smartpark -e POSTGRES_PASSWORD=smartpark -e POSTGRES_DB=smartpark \
      postgres:16 >/dev/null || return 1
    wait_until 90 docker exec sp-perf-pg psql -h 127.0.0.1 -U smartpark -d smartpark -tAc 'select 1' || return 1
  else
    docker run -d --rm --name sp-perf-mongo -p "127.0.0.1:$MONGO_PORT:27017" mongo:7 >/dev/null || return 1
    wait_until 90 "$PY" -c "from pymongo import MongoClient; MongoClient('mongodb://127.0.0.1:$MONGO_PORT', serverSelectionTimeoutMS=2000).admin.command('ping')" || return 1
  fi
  if [[ $redis == true ]]; then
    docker run -d --rm --name sp-perf-redis -p "127.0.0.1:$REDIS_PORT:6379" redis:7 >/dev/null || return 1
    wait_until 60 docker exec sp-perf-redis redis-cli ping || return 1
  fi
}

start_app() { # backend redis_enabled log
  local backend=$1 redis=$2 log=$3
  (
    cd "$ROOT" || exit 1
    exec env ADMIN_EMAIL="$ADMIN_EMAIL" JWT_SECRET_KEY="$JWT_SECRET_KEY" \
      DATABASE_BACKEND="$backend" \
      MONGODB_URL="mongodb://127.0.0.1:$MONGO_PORT" MONGODB_DATABASE=smartpark \
      POSTGRES_URL="postgresql://smartpark:smartpark@127.0.0.1:$PG_PORT/smartpark" \
      REDIS_ENABLED="$redis" REDIS_URL="redis://127.0.0.1:$REDIS_PORT/0" \
      "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$APP_PORT" --workers 1 --log-level warning
  ) >"$log" 2>&1 &
  APP_PID=$!
  local i
  for i in $(seq 1 60); do
    if curl -fsS "http://127.0.0.1:$APP_PORT/health" >/dev/null 2>&1; then return 0; fi
    kill -0 "$APP_PID" 2>/dev/null || { echo "uvicorn terminó: ver $log" >&2; return 1; }
    sleep 1
  done
  echo "uvicorn no respondió en 60 s: ver $log" >&2
  return 1
}

k6_run() { # setup endpoint script
  local setup=$1 endpoint=$2 script=$3
  docker run --rm --add-host=host.docker.internal:host-gateway \
    -v "$ROOT/perf/k6:/scripts:ro" -v "$WORK:/run:ro" -v "$RESULTS:/out" \
    -e BASE_URL="http://host.docker.internal:$APP_PORT" \
    -e SEED_FILE="/run/seed-$setup.json" -e VUS="$VUS" -e DURATION="$DURATION" \
    -e ENDPOINT="$endpoint" -e RESULT_NAME="${setup}__${endpoint}" \
    grafana/k6 run --quiet "/scripts/$script"
}

run_setup() { # setup backend redis_enabled endpoints...
  local setup=$1 backend=$2 redis=$3
  shift 3
  local log="$WORK/uvicorn-$setup.log"
  echo "== setup $setup: backend=$backend REDIS_ENABLED=$redis"
  if ! start_infra "$backend" "$redis"; then
    echo "$setup: fallo al iniciar contenedores" >&2
    FAILED+=("$setup:infra")
    stop_setup
    return 1
  fi
  if ! start_app "$backend" "$redis" "$log"; then
    echo "$setup: uvicorn no arrancó (ver $log)" >&2
    FAILED+=("$setup:app")
    stop_setup
    return 1
  fi
  if ! ADMIN_EMAIL="$ADMIN_EMAIL" "$PY" "$ROOT/perf/seed.py" --base-url "http://127.0.0.1:$APP_PORT" \
    --out "$WORK/seed-$setup.json"; then
    echo "$setup: fallo el seed (ver $log)" >&2
    FAILED+=("$setup:seed")
    stop_setup
    return 1
  fi
  local env_line=""
  case $setup in
    a) env_line="postgres $(docker exec sp-perf-pg postgres --version 2>/dev/null)" ;;
    *) env_line="mongod $(docker exec sp-perf-mongo mongod --version 2>/dev/null | head -1)" ;;
  esac
  [[ $redis == true ]] && env_line="$env_line; $(docker exec sp-perf-redis redis-server --version 2>/dev/null)"
  echo "$setup: $env_line" >>"$RESULTS/environment.txt"
  local endpoint script
  for endpoint in "$@"; do
    script=read.js
    [[ $endpoint == write ]] && script=write.js
    [[ $endpoint == occupancy || $endpoint == revenue || $endpoint == peak-hours ]] && script=report.js
    if ! k6_run "$setup" "$endpoint" "$script"; then
      echo "$setup/$endpoint: k6 falló" >&2
      FAILED+=("$setup/$endpoint")
    fi
  done
  stop_setup
}

stop_setup() {
  stop_app
  docker rm -f sp-perf-mongo sp-perf-redis sp-perf-pg >/dev/null 2>&1
  rm -f "$WORK"/seed-*.json
}

{
  uname -a
  docker version --format 'docker {{.Server.Version}}'
  echo "VUS=$VUS DURATION=$DURATION (constant VUs, closed loop, no think time)"
  echo "images: mongo:7 postgres:16 redis:7 grafana/k6 (tags as pulled)"
} >"$RESULTS/environment.txt"

PG_PORT="$(free_port)"; MONGO_PORT="$(free_port)"; REDIS_PORT="$(free_port)"; APP_PORT="$(free_port)"
export ADMIN_EMAIL PERF_ADMIN_PASSWORD

READS=(parkings availability reservations write)
REPORTS=(occupancy revenue peak-hours)

run_setup a postgresql false "${READS[@]}"
run_setup b mongodb false "${READS[@]}" "${REPORTS[@]}"
run_setup c mongodb true "${READS[@]}" "${REPORTS[@]}"

"$PY" "$ROOT/perf/summarize.py" "$RESULTS" | tee "$RESULTS/results.md"
echo
echo "Resultados: $RESULTS"
if (( ${#FAILED[@]} > 0 )); then
  echo "Fallos: ${FAILED[*]}" >&2
  exit 1
fi
