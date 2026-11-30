#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
case $1 in
  build|test) exit 0 ;;
  ops) mkdir -p "$4"; node "$root/src/cli.js" "$2" "$3" "$4" ;;
  serve) mkdir -p "$3"; exec node "$root/src/server.js" "$2" "$3" ;;
  play) mkdir -p "$root/.state"; node "$root/src/server.js" 8770 "$root/.state" & sleep 1; chromium "http://127.0.0.1:8770/" ;;
esac
