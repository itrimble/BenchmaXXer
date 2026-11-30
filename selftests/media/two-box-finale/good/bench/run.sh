#!/usr/bin/env bash
# Mock candidate for the two-box-finale scorer self-test (not a reference solution).
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  build) python3 -m py_compile src/runner.py src/worker.py ;;
  test) python3 -m py_compile src/runner.py ;;
  batch) shift; exec python3 src/runner.py "$@" ;;
  play) python3 src/runner.py fixture/jobs.json fixture out/play --workers 2 ;;
  *) echo "usage: run.sh build|test|batch JOBS FIXTURE OUT --workers N|play"; exit 2 ;;
esac
