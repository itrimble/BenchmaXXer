#!/usr/bin/env bash
# fix.sh inkling|halogen : one fix-the-launch turn on this box's styled run, holding this box's GPU lock.
set -uo pipefail
W=~/bench-data/ink100-20261129/pinball; ENG=$1
case $ENG in
  inkling) BASE=http://127.0.0.1:18130; MODEL=libstrix-inkling2-mini; PREV=$W/styled-inkling-2238 ;;
  halogen) BASE=http://127.0.0.1:18102; MODEL=halogen-qwen3.8-flash-next; PREV=$W/styled-halogen-2239 ;;
esac
OUT=$W/fix-$ENG-$(date +%H%M); LOCK=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bench-gpu.lock
exec 9<>"$LOCK"; flock -n 9 || { echo "lock held: $(head -c 300 "$LOCK")"; exit 75; }
printf '{"owner": "pinball-fix", "pid": %d, "started": %d, "model_host": "%s"}\n' $$ "$(date +%s)" "$(hostname -s)" > "$LOCK"
trap ': > "$LOCK"; flock -u 9; echo "$(date -Is) lock released"' EXIT
echo "$(date -Is) $ENG -> $OUT"
python3 -I "$W/fix.py" "$ENG" "$BASE" "$MODEL" "$W/prompt-styled-$ENG.txt" "$PREV" "$W/fix-msg-$ENG.txt" "$OUT"
echo "$(date -Is) done $OUT"
