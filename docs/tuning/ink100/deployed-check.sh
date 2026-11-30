#!/usr/bin/env bash
# Evening check of the DEPLOYED tuned preset (libstrix-serve.sh, LIBSTRIX_TUNED=1, port 18130) on strix1:
# code-output totals at 8 and 16, then 8 streams with ~33K-token cold contexts (agg2), as the morning preset had.
set -uo pipefail
W=~/bench-data/ink100-20261129; H=$W/harness; OUT=$W/out; BASE=http://127.0.0.1:18130; MODEL=libstrix-inkling2-mini
TAG=deployed-$(date +%H%M%S); LOCK=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bench-gpu.lock
say() { echo "$(date -Is) $*"; }
exec 9<>"$LOCK"; flock -n 9 || { say "lock held: $(head -c 300 "$LOCK")"; exit 75; }
printf '{"owner": "ink100-deployed-check", "pid": %d, "started": %d, "model_host": "strix1"}\n' $$ "$(date +%s)" > "$LOCK"
trap ': > "$LOCK"; flock -u 9; say "lock released"' EXIT
memlog() { say "MemAvailable $(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo) GiB"; }
memlog
python3 -I "$W/codeprobe.py" agg "$BASE" "$MODEL" "$OUT/$TAG.code-agg.json" "8 16" 0.0 3 512 2>&1 | sed "s/^/agg /"
memlog
python3 -I "$W/agg2.py" "$BASE" "$H" "$MODEL" "$OUT/$TAG.agg2-32000.json" 32000 "8" 2 0 2>&1 | sed "s/^/long /"
memlog
podman logs libstrix-18130 2>&1 | grep -c "MemAvailable" | sed 's/^/memory-guard lines in server log: /'
say done
