#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  build) node --check core/core.mjs && node --check core/cli.mjs ;;
  test) node --test tests/ ;;
  play) echo "mock candidate: no playable build" >&2; exit 1 ;;
  district|walkcheck|sim|migrate) node core/cli.mjs "$@" ;;
  *) echo "usage: bench/run.sh build|test|play|district|walkcheck|sim|migrate" >&2; exit 64 ;;
esac
