#!/usr/bin/env bash
# Starter harness. Extend it; keep these subcommands working.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  build) for f in src/*.js bin/*.js web/*.js; do node --check "$f"; done ;;
  test) node --test tests/ ;;
  round|replay|caddie) node bin/golf.js "$@" ;;
  play)
    node bin/serve.js 8123 & server=$!
    trap 'kill $server' EXIT
    sleep 0.5
    chromium --new-window --app=http://127.0.0.1:8123/ ;;
  *) echo "usage: bench/run.sh build|test|play|round IN.json OUT.json" >&2; exit 64 ;;
esac
