#!/usr/bin/env bash
# ink100 final check: start Inkling 2 Mini through the guide's own libstrix-serve.sh (the tuned preset) on strix1,
# measure it the way the hill-climb did, check quality, stop it. Holds the lab GPU lock throughout.
set -uo pipefail
W=~/bench-data/ink100-20261129; H=$W/harness; OUT=$W/out; G=~/.local/share/bosgame-guide/scripts
PORT=18130; BASE=http://127.0.0.1:$PORT; TAG=preset-$(date +%H%M%S)
LOCK=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bench-gpu.lock
say() { echo "$(date -Is) $*"; }
exec 9<>"$LOCK"; flock -n 9 || { say "lab GPU lock is held: $(head -c 300 "$LOCK")"; exit 75; }
printf '{"owner": "ink100-tuning", "pid": %d, "host_pid": %d, "controller": "%s", "started": %d, "model_host": "strix1"}\n' $$ $$ "$(hostname)" "$(date +%s)" > "$LOCK"
cleanup() { "$G/libstrix-serve.sh" stop $PORT; : > "$LOCK"; flock -u 9; say "lock released"; }
trap cleanup EXIT; trap 'exit 130' INT TERM
podman ps --format '{{.Names}}' | grep -q . && { say "containers running: $(podman ps --format '{{.Names}}' | tr '\n' ' ')"; exit 1; }
"$G/libstrix-serve.sh" start $PORT || exit 1
podman logs libstrix-$PORT 2>&1 | grep -E 'ink100: draft|num_speculative_tokens_per_batch_size' | cut -c1-200
# the runner's helper scripts name the model ink100; this server serves the preset name
sed 's/"ink100"/"libstrix-inkling2-mini"/' "$W/agg.py" > "$W/agg-preset.py"
sed 's/"ink100"/"libstrix-inkling2-mini"/' "$W/probe.py" > "$W/probe-preset.py"
curl -fsS -m 300 "$BASE/v1/chat/completions" -H 'Content-Type: application/json' -d '{"model":"libstrix-inkling2-mini","messages":[{"role":"user","content":"Say hello in five words."}],"max_tokens":32,"temperature":0,"chat_template_kwargs":{"enable_thinking":false}}' >/dev/null
say "code probe greedy: $(python3 -I "$W/probe-preset.py" "$BASE" "$H" 0 | tr '\n' ' ')"
say "code probe t=1.0: $(python3 -I "$W/probe-preset.py" "$BASE" "$H" 1.0 | tr '\n' ' ')"
python3 -I "$W/agg-preset.py" "$BASE" "$H" "$OUT/$TAG.agg.json" "1 2 4 6 8" 3 0 > "$W/logs/$TAG.agg.log" 2>&1
say "aggregate greedy: $(tr '\n' ' ' < "$W/logs/$TAG.agg.log")"
python3 -I "$W/agg-preset.py" "$BASE" "$H" "$OUT/$TAG.agg-t1.json" "1 2 4 8" 3 1.0 > "$W/logs/$TAG.agg-t1.log" 2>&1
say "aggregate t=1.0: $(tr '\n' ' ' < "$W/logs/$TAG.agg-t1.log")"
python3 -I "$H/wt_quality.py" --base "$BASE" --model libstrix-inkling2-mini --engine llamacpp --name "$TAG-q" --out-dir "$OUT" --suite tools,code --think off 2>&1 | tail -3
podman logs libstrix-$PORT > "$W/logs/$TAG.run.log" 2>&1
say "done"
