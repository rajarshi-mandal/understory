#!/usr/bin/env bash
set -euo pipefail

runtime="${UNDERSTORY_API_DIR:-/runtime}"
mkdir -p "$runtime"
if [[ ! -f "$runtime/understory.db" ]]; then
  cp -R /app/data/api/. "$runtime/"
fi

java -XX:MaxRAMPercentage=35 -jar /app/planner.jar serve --port 8090 &
python - <<'PY'
import time, urllib.request
for _ in range(240):
    try:
        urllib.request.urlopen("http://127.0.0.1:8090/health", timeout=1)
        break
    except Exception:
        time.sleep(0.5)
else:
    raise SystemExit("the planner did not start")
PY

cd /app/services/api
exec python -m uvicorn understory_api.main:app --host 0.0.0.0 --port "${PORT:-8080}"
