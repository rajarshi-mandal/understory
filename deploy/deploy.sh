#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
target="${1:-both}"
case "$target" in both | api | web) ;; *) echo "usage: deploy/deploy.sh [api|web]" >&2; exit 2 ;; esac

if [[ -n "$(git -C "$repo" status --porcelain --untracked-files=no)" ]]; then
  echo "Uncommitted changes; commit them first, so that what deploys is a commit:" >&2
  git -C "$repo" status --short --untracked-files=no >&2
  exit 1
fi
commit="$(git -C "$repo" rev-parse --short=10 HEAD)"
echo "Deploying $commit ($target)" >&2

if [[ "$target" != web ]]; then
  "$repo/deploy/stage.sh"
  (cd "$repo/deploy/api/context" && fly deploy --ha=false --env "UNDERSTORY_COMMIT=$commit")
fi
if [[ "$target" != api ]]; then
  UNDERSTORY_COMMIT="$commit" "$repo/deploy/web.sh"
fi
