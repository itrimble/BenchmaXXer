#!/usr/bin/env bash
# Mock godot-golf candidate for the runner self-test (Python stand-in for a Godot project).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
flags=$(cat "$here/mock-flags" 2>/dev/null || true)
case "${1:-}" in
  build) python3 -c 'import json, math' ;;
  test) python3 "$here/golf_sim.py" shots "$here/selftest.json" "${TMPDIR:-/tmp}/golf-selftest" $flags && echo "mock test ok" ;;
  play) echo "mock candidate: there is no game window" ;;
  shots|replay) python3 "$here/golf_sim.py" "$1" "$2" "$3" $flags ;;
  *) echo "usage: bench/run.sh build|test|play|shots IN OUT|replay IN OUT" >&2; exit 2 ;;
esac
