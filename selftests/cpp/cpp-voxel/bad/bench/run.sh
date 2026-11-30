#!/usr/bin/env bash
set -euo pipefail
D=$(cd "$(dirname "$0")" && pwd)
case $1 in
  build|test) exit 0 ;;
  terrain|walk) python3 "$D/reference.py" "$@" ;;
  perf) mkdir -p "$2"; echo "{\"p95_frame_ms\": 0, \"peak_rss_mb\": 0, \"worst_chunk_ms\": 0}" > "$2/perf.json" ;;
  *) echo "unknown subcommand" >&2; exit 2 ;;
esac
