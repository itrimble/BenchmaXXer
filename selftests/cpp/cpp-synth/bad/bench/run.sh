#!/usr/bin/env bash
set -euo pipefail
D=$(cd "$(dirname "$0")" && pwd)
case $1 in
  build|test) exit 0 ;;
  render|save|render-project) python3 "$D/reference.py" "$1" "$2" "$3" ;;
  *) echo "unknown subcommand" >&2; exit 2 ;;
esac
