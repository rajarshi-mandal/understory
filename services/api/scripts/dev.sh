#!/usr/bin/env bash
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
api_dir="$(dirname "$here")"
repo="$(cd "$api_dir/../.." && pwd)"
host="${HOST:-127.0.0.1}"
api_port="${API_PORT:-8000}"
planner_port="${PLANNER_PORT:-8090}"
planner_url="http://127.0.0.1:${planner_port}"
planner_pid=""
api_pid=""

stop() {
  trap - INT TERM EXIT
  for pid in "$api_pid" "$planner_pid"; do
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
    fi
  done
  wait 2>/dev/null || true
}
trap 'stop; echo "Stopped the API and the planner." >&2; exit 130' INT TERM
trap stop EXIT

healthy() { curl -fsS --max-time 1 "$1/health" >/dev/null 2>&1; }

if healthy "$planner_url"; then
  echo "Reusing the planner already running at $planner_url" >&2
else
  echo "Starting the planner at $planner_url (the first run builds its jar)..." >&2
  "$repo/services/planner/run.sh" serve --port "$planner_port" &
  planner_pid=$!
  for _ in $(seq 1 600); do
    healthy "$planner_url" && break
    if ! kill -0 "$planner_pid" 2>/dev/null; then
      echo "The planner exited before it became healthy (is port $planner_port taken?)." >&2
      exit 1
    fi
    sleep 0.5
  done
  healthy "$planner_url" || { echo "The planner did not answer within 5 minutes." >&2; exit 1; }
fi

uv sync --project "$api_dir" --quiet
echo "Starting the API at http://${host}:${api_port} (OpenAPI docs: /docs)..." >&2
PLANNER_URL="$planner_url" "$api_dir/.venv/bin/python" -m uvicorn understory_api.main:app \
  --host "$host" --port "$api_port" &
api_pid=$!

while kill -0 "$api_pid" 2>/dev/null && { [[ -z "$planner_pid" ]] || kill -0 "$planner_pid" 2>/dev/null; }; do
  sleep 1
done
echo "A service exited; stopping the other." >&2
exit 1
