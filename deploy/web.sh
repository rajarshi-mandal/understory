#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
link="$repo/deploy/web/.vercel"
copy="$(mktemp -d)"
trap 'rm -rf "$copy"' EXIT

echo "Refreshing the app's simulator and map worker..." >&2
(cd "$repo/apps/web" && npm run --silent data:sync)

rsync -a --exclude node_modules --exclude .next --exclude screenshots --exclude tsconfig.tsbuildinfo \
  --exclude '.env*' --exclude .vercel "$repo/apps/web/" "$copy/"
cd "$copy"
if [[ "${1:-}" == "--link" ]]; then
  vercel link --yes --project "${2:?usage: deploy/web.sh --link <project>}"
  mkdir -p "$link" && cp .vercel/project.json "$link/"
elif [[ -f "$link/project.json" ]]; then
  mkdir -p .vercel && cp "$link/project.json" .vercel/
else
  echo "No Vercel project linked yet: deploy/web.sh --link <project>" >&2
  exit 1
fi
vercel deploy --prod --yes ${UNDERSTORY_COMMIT:+--env "UNDERSTORY_COMMIT=$UNDERSTORY_COMMIT"}
