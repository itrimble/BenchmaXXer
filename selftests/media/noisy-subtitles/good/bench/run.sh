#!/usr/bin/env bash
# Mock candidate for the noisy-subtitles scorer self-test (not a reference solution).
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  build) python3 -m py_compile src/captions.py ;;
  test) python3 -m py_compile src/captions.py ;;
  process|edit|export) python3 src/captions.py "$@" ;;
  play) echo "review screen not part of the mock" ;;
  *) echo "usage"; exit 2 ;;
esac
