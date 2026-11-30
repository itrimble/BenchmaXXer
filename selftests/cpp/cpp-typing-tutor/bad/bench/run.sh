#!/usr/bin/env bash
set -euo pipefail
D=$(cd "$(dirname "$0")" && pwd)
case $1 in
  build|test) exit 0 ;;
  session) python3 "$D/reference.py" session "$2" "$3" "$4" ;;
  *) echo "unknown subcommand" >&2; exit 2 ;;
esac
