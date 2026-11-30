#!/usr/bin/env bash
# ink100 final checks on strix1 (advisor review 12:45): the tuned preset under long contexts, quality with drafts
# running across concurrent requests, and the plain recipe still starting. Holds the lab GPU lock throughout.
set -uo pipefail
W=~/bench-data/ink100-20261129; H=$W/harness; OUT=$W/out; G=~/.local/share/bosgame-guide/scripts
PORT=18130; BASE=http://127.0.0.1:$PORT; MODEL=libstrix-inkling2-mini; TAG=final-$(date +%H%M%S)
LOCK=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bench-gpu.lock
say() { echo "$(date -Is) $*"; }
exec 9<>"$LOCK"; flock -n 9 || { say "lab GPU lock is held: $(head -c 300 "$LOCK")"; exit 75; }
printf '{"owner": "ink100-tuning", "pid": %d, "host_pid": %d, "controller": "%s", "started": %d, "model_host": "strix1"}\n' $$ $$ "$(hostname)" "$(date +%s)" > "$LOCK"
cleanup() { touch "$W/stop-load"; "$G/libstrix-serve.sh" stop $PORT; : > "$LOCK"; flock -u 9; say "lock released"; }
trap cleanup EXIT; trap 'exit 130' INT TERM
podman ps --format '{{.Names}}' | grep -q . && { say "containers running: $(podman ps --format '{{.Names}}' | tr '\n' ' ')"; exit 1; }
warm() { curl -fsS -m 300 "$BASE/v1/chat/completions" -H 'Content-Type: application/json' -d '{"model":"'$MODEL'","messages":[{"role":"user","content":"Say hello in five words."}],"max_tokens":32,"temperature":0,"chat_template_kwargs":{"enable_thinking":false}}' >/dev/null; }

say "== tuned preset"
LIBSTRIX_TUNED=1 "$G/libstrix-serve.sh" start $PORT || exit 1
podman logs libstrix-$PORT 2>&1 | grep -E 'ink100: draft|KV cache size|Maximum concurrency' | cut -c1-220
warm
for ctx in 16000 32000; do
  python3 -I "$W/agg2.py" "$BASE" "$H" "$MODEL" "$OUT/$TAG.agg2-$ctx.json" $ctx "6 8" 2 0 > "$W/logs/$TAG.agg2-$ctx.log" 2>&1
  say "long context $ctx: $(tr '\n' ' ' < "$W/logs/$TAG.agg2-$ctx.log")"
done
python3 -I "$W/diverge.py" runconc "$BASE" "$H" "$OUT/$TAG.divconc.json" "$MODEL" 2 > "$W/logs/$TAG.divconc.log" 2>&1
say "concurrent divergence vs no-spec k0 (8 streams at once):"
python3 -I "$W/diverge.py" compare "$(ls "$OUT"/div-k0-*.div.json | head -1)" "$OUT/$TAG.divconc.json"
rm -f "$W/stop-load"
( while [[ ! -e $W/stop-load ]]; do python3 -I "$W/agg-preset.py" "$BASE" "$H" /dev/null "4" 1 0 >/dev/null 2>&1; done ) &
LOAD=$!
python3 -I "$H/wt_quality.py" --base "$BASE" --model $MODEL --engine llamacpp --name "$TAG-underload-q" --out-dir "$OUT" --suite tools,code --think off 2>&1 | tail -2
touch "$W/stop-load"; wait $LOAD
say "quality under 4-stream load: $(python3 -c "import json,sys;r=json.load(open(sys.argv[1]));t=r['tools'];c=r['code'];print(t['tool_choice_correct'],t['tool_turns_correct'],t['round_trip_correct'],t['parse_rate'],t['schema_valid_rate'],c['pass_at_1'])" "$OUT/$TAG-underload-q.quality.json")"
podman logs libstrix-$PORT > "$W/logs/$TAG.tuned.run.log" 2>&1
"$G/libstrix-serve.sh" stop $PORT
for ((i = 0; i < 300; i += 5)); do (( $(( $(cat /sys/class/drm/card0/device/mem_info_gtt_used) >> 30 )) <= 8 )) && break; sleep 5; done

say "== plain recipe (default, no LIBSTRIX_TUNED)"
"$G/libstrix-serve.sh" start $PORT || exit 1
podman logs libstrix-$PORT 2>&1 | grep -c 'ink100: draft' | sed 's/^/pruned-draft log lines (expect 0): /'
warm
say "recipe code probe: $(sed 's/"ink100"/"'$MODEL'"/' "$W/probe.py" > "$W/probe-preset.py"; python3 -I "$W/probe-preset.py" "$BASE" "$H" 0 | tr '\n' ' ')"
say "done"
