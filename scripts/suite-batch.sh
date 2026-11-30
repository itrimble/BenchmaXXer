#!/bin/bash
# Run every benchmark in suite.json as one batch, in catalog order.
# The model must already be serving. This does not load or unload anything.
# Its SSH control socket is separate from the lab page's ~/.ssh/bench-cm master.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
export BENCH_SSH_CONTROL="${BENCH_SSH_CONTROL:-$HOME/.ssh/bench-cm-suite}"
cd "$root"
exec python3 runner/run.py --suite "$@"
