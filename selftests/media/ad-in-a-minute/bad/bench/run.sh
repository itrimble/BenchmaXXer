#!/usr/bin/env bash
# Mock candidate for the ad-in-a-minute scorer self-test (not a reference solution).
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  build) python3 -c "import json" ;;
  test) python3 src/render.py --selftest ;;
  render) python3 src/render.py "$2" "$3" "$4" ;;
  play) ffplay -autoexit "${2:-out/trailer.mp4}" ;;
  *) echo "usage: run.sh build|test|render SHOTLIST FIXTURE OUT|play"; exit 2 ;;
esac
