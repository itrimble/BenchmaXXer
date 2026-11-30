#!/usr/bin/env bash
# 16 apps at once on the deployed tuned preset (strix1:18130), then app 2 alone for comparison. Holds the GPU lock.
set -uo pipefail
W=~/bench-data/ink100-20261129; BASE=http://127.0.0.1:18130; MODEL=libstrix-inkling2-mini
OUT=$W/art16-$(date +%H%M); LOCK=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bench-gpu.lock
say() { echo "$(date -Is) $*"; }
exec 9<>"$LOCK"; flock -n 9 || { say "lock held: $(head -c 300 "$LOCK")"; exit 75; }
printf '{"owner": "ink100-art16", "pid": %d, "started": %d, "model_host": "strix1"}\n' $$ "$(date +%s)" > "$LOCK"
( while sleep 10; do echo "$(date +%H:%M:%S) $(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo)"; done ) > "$W/logs/art16-mem.log" 2>&1 &
MEM=$!
trap 'kill $MEM 2>/dev/null; : > "$LOCK"; flock -u 9; say "lock released"' EXIT
say "16 at once -> $OUT"
python3 -I "$W/art16.py" "$BASE" "$MODEL" "$OUT/batch" 16 2048 12000
say "app 2 alone"
python3 -I "$W/art16.py" "$BASE" "$MODEL" "$OUT/alone" 16 2048 12000 2
say "min MemAvailable GiB: $(awk '{print $2}' "$W/logs/art16-mem.log" | sort -n | head -1)"
podman logs libstrix-18130 2>&1 | grep -c "MemAvailable" | sed 's/^/memory-guard lines: /'
say done
