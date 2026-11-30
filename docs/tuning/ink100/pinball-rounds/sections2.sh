#!/usr/bin/env bash
# sections.sh inkling|halogen : the pinball prompt on this box's model, holding this box's GPU lock.
set -uo pipefail
W=~/bench-data/ink100-20261129/pinball; ENG=$1
case $ENG in
  inkling) BASE=http://127.0.0.1:18130; MODEL=libstrix-inkling2-mini ;;
  halogen) BASE=http://127.0.0.1:18102; MODEL=halogen-qwen3.8-flash-next ;;
esac
OUT=$W/${TAG:-sections}-$ENG-$(date +%H%M); LOCK=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bench-gpu.lock
exec 9<>"$LOCK"; flock -n 9 || { echo "lock held: $(head -c 300 "$LOCK")"; exit 75; }
printf '{"owner": "pinball-sections", "pid": %d, "started": %d, "model_host": "%s"}\n' $$ "$(date +%s)" "$(hostname -s)" > "$LOCK"
trap ': > "$LOCK"; flock -u 9; echo "$(date -Is) lock released"' EXIT
echo "$(date -Is) $ENG -> $OUT"
python3 -I "$W/sections.py" "$ENG" "$BASE" "$MODEL" "${PROMPT:-$W/prompt-sections.txt}" "$OUT"
echo "$(date -Is) done $OUT"
