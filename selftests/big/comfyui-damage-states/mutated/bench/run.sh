#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  build) python3 -c "import json; json.load(open('workflow/damage.api.json'))" ;;
  test) exit 0 ;;
  play) echo "open outputs/contact_sheet.png" ;;
  render) shift; python3 bench/render.py "$@" ;;
  *) echo "usage: bench/run.sh build|test|play|render SRC FLOOD RESTORE SEED OUT" >&2; exit 64 ;;
esac
