#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
out="$repo/deploy/api/context"
lex="$repo/data/processed/lexington"
properties=(turning-mill-pond wright-farm hayden-woods)

rm -rf "$out"
mkdir -p "$out"

echo "Code..." >&2
rsync -a --exclude .venv --exclude __pycache__ --exclude .ruff_cache "$repo/services/api/" "$out/services/api/"
rsync -a --exclude target --exclude .idea "$repo/services/planner/" "$out/services/planner/"
rsync -a --exclude build --exclude .venv --exclude wasm --exclude swift --exclude __pycache__ "$repo/core/sim/" "$out/core/sim/"
cp "$repo/deploy/api/Dockerfile" "$repo/deploy/api/start.sh" "$repo/deploy/api/fly.toml" "$out/"

echo "Python dependencies from the lock..." >&2
(cd "$repo/services/api" && uv export --frozen --no-dev --no-emit-project --no-emit-package understory-sim \
  --no-hashes --quiet -o "$out/requirements.txt")

echo "Data..." >&2
mkdir -p "$out/data/processed/lexington/habitat" "$out/data/processed/lexington/habitat_sdm" "$out/data/processed/regional"
cp "$lex"/{properties.geojson,trails.geojson,occurrences.geojson,trail_graph.json,patches_seed.geojson} \
  "$out/data/processed/lexington/"
for pid in "${properties[@]}"; do
  cp "$lex/habitat/$pid".{json,npz} "$out/data/processed/lexington/habitat/"
  cp "$lex/habitat_sdm/$pid".{json,npz} "$lex/habitat_sdm/${pid}_components.npz" "$out/data/processed/lexington/habitat_sdm/"
done
cp "$lex/habitat_sdm/model_card.json" "$out/data/processed/lexington/habitat_sdm/"
cp "$repo/data/processed/regional"/*.geojson "$repo/data/processed/regional"/*.json "$out/data/processed/regional/"

echo "The photo import's class list and capture gate..." >&2
mkdir -p "$out/data/vision"
cp "$repo/data/vision/classes.json" "$repo/data/vision/capture_gate.json" "$out/data/vision/"

echo "The website's default forecasts, cached so the image ships them..." >&2
(cd "$repo/services/api" && .venv/bin/python scripts/warm_forecasts.py "${properties[@]}")

echo "The steward's data (the demo's starting point)..." >&2
mkdir -p "$out/data/api"
python3 - "$repo/data/api/understory.db" "$out/data/api/understory.db" <<'PY'
import sqlite3, sys
source, target = sys.argv[1:3]
with sqlite3.connect(f"file:{source}?mode=ro", uri=True) as src, sqlite3.connect(target) as dst:
    src.backup(dst)
    dst.execute("PRAGMA journal_mode=DELETE")
PY
rsync -a "$repo/data/api/photos" "$repo/data/api/imports" "$repo/data/api/cache" "$out/data/api/"

du -sh "$out" >&2
echo "Staged $out" >&2
