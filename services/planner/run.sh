#!/usr/bin/env bash
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
jar="$here/target/planner.jar"

if [[ ! -f "$jar" || -n "$(find "$here/pom.xml" "$here/src/main" -newer "$jar" -print -quit)" ]]; then
  echo "Building $jar..." >&2
  mvn -q -f "$here/pom.xml" package >&2
fi

exec java ${JAVA_OPTS:-} -jar "$jar" "$@"
