#!/usr/bin/env bash
# The 16 art16 apps on Halogen (strix2:18102) at once, then app 2 alone. Holds strix2's GPU lock.
set -uo pipefail
W=~/bench-data/ink100-20261129; BASE=http://127.0.0.1:18102; MODEL=halogen-qwen3.8-flash-next
OUT=$W/halogen16-$(date +%H%M); LOCK=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bench-gpu.lock
say() { echo "$(date -Is) $*"; }
exec 9<>"$LOCK"; flock -n 9 || { say "lock held: $(head -c 300 "$LOCK")"; exit 75; }
printf '{"owner": "ink100-halogen16", "pid": %d, "started": %d, "model_host": "strix2"}\n' $$ "$(date +%s)" > "$LOCK"
trap ': > "$LOCK"; flock -u 9; say "lock released"' EXIT
say "16 at once -> $OUT"
python3 -I "$W/halogen16.py" "$BASE" "$MODEL" "$OUT/batch" 2048 12000
say "app 2 alone"
python3 -I "$W/halogen16.py" "$BASE" "$MODEL" "$OUT/alone" 2048 12000 2
say done
