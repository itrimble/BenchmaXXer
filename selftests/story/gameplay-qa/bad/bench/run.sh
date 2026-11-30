#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
case $1 in
  build) exit 0 ;;
  test) python3 bench/qa.py test ;;
  replay|triage) python3 bench/qa.py "$@" ;;
  play) exit 0 ;;
esac
