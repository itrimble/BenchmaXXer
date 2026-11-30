#!/usr/bin/env bash
# ink100: hill-climb Inkling 2 Mini decode on libstrix (strix-vllm 0.1.0) on strix1, one config at a time.
# Holds the lab GPU lock (owner ink100-tuning, model_host strix1) for the whole session; hand-started container on
# 127.0.0.1:18131 (served name ink100, so the lab router never sends coding traffic here). Nothing else is touched.
#   ink100.sh bw                      measure copy/read bandwidth on the GPU
#   ink100.sh run CFG [CFG ...]       run configs/CFG.env in order (control, candidate, control ...)
# A config file sets: K (drafts at batch 1; 0 = no speculative decoding), ENVS (extra KEY=VAL for the container),
# ARGS (extra vLLM args), REPS (decode reps, default 3), QUALITY (1 = also run wt_quality tools,code).
set -uo pipefail
W=~/bench-data/ink100-20261129; H=$W/harness; OUT=$W/out; mkdir -p "$OUT" "$W/logs"
IMG=localhost/none; IMG=$(podman image inspect ghcr.io/asf0/strix-vllm:0.1.0 --format '{{.Id}}')
[[ $IMG == 1fc33c2a30f7* ]] || { echo "strix-vllm 0.1.0 image id mismatch: $IMG" >&2; exit 2; }
PORT=18131; NAME=ink100; BASE=http://127.0.0.1:$PORT
LOCK=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bench-gpu.lock
say() { echo "$(date -Is) $*"; }
gtt() { echo $(( $(cat /sys/class/drm/card[0-9]/device/mem_info_gtt_used | head -1) >> 30 )); }

exec 9<>"$LOCK"; flock -n 9 || { say "lab GPU lock is held: $(head -c 300 "$LOCK")"; exit 75; }
printf '{"owner": "ink100-tuning", "pid": %d, "host_pid": %d, "controller": "%s", "started": %d, "model_host": "%s"}\n' $$ $$ "$(hostname)" "$(date +%s)" "$(hostname -s)" > "$LOCK"
cleanup() { podman stop -t 60 "$NAME" >/dev/null 2>&1; podman rm -f "$NAME" >/dev/null 2>&1; : > "$LOCK"; flock -u 9; say "lock released"; }
trap cleanup EXIT; trap 'exit 130' INT TERM
(( $(gtt) <= 8 )) || { say "GTT already $(gtt) GiB in use; refusing"; exit 1; }
podman ps --format '{{.Names}}' | grep -q . && { say "containers running: $(podman ps --format '{{.Names}}' | tr '\n' ' ')"; exit 1; }

bw() {
  podman run --rm --device /dev/kfd --device /dev/dri --group-add keep-groups --entrypoint python3 "$IMG" -c '
import torch, time
n = 4 << 30
x = torch.empty(n, dtype=torch.uint8, device="cuda"); y = torch.empty_like(x); h = x.view(torch.float16)
for _ in range(3): y.copy_(x); h.sum()
for label, f, mult in (("copy (read+write)", lambda: y.copy_(x), 2), ("read (fp16 sum)", lambda: h.sum(), 1)):
    best = []
    for _ in range(5):
        torch.cuda.synchronize(); t = time.perf_counter()
        for _ in range(10): f()
        torch.cuda.synchronize(); best.append(mult * 10 * n / (time.perf_counter() - t) / 1e9)
    print(f"{label}: median {sorted(best)[2]:.1f} GB/s, max {max(best):.1f} GB/s")
print(torch.cuda.get_device_name(0))
'
}

metrics() { curl -fsS -m 10 "$BASE/metrics" 2>/dev/null | grep -E '^vllm:spec_decode_num_(drafts|draft_tokens|accepted_tokens)(_total)?\{' | awk '{split($1,a,"{"); s[a[1]]+=$2} END {for (k in s) printf "%s=%s ", k, s[k]; print ""}'; }

run_cfg() {
  local cfg=$1 K=2 ENVS="" ARGS="" REPS=3 QUALITY=0 SEQS=4 BATCHED=8192 PROF=0 MOUNTS="" SKIPBENCH=0 DIVERGE=0 PROBE_TEMP=0 CONC=0 AGG="" AGG_TEMP=0 SCHED="" CODE=0 CODEAGG="4 8" PREFILL="" QCONC=0
  # shellcheck disable=SC1090
  source "$W/configs/$cfg.env" || { say "no config $cfg"; return 1; }
  local tag="$cfg-$(date +%H%M%S)" spec=() envs=()
  if (( K > 0 )); then
    spec=("--speculative-config={\"method\": \"dspark\", \"model\": \"/models/Inkling-2-Mini\", \"num_speculative_tokens\": 7, \"num_speculative_tokens_per_batch_size\": ${SCHED:-[[1, 1, $K], [2, 64, 0]]}}")
  fi
  for e in $ENVS; do envs+=(-e "$e"); done
  for m in $MOUNTS; do envs+=(-v "$W/$m"); done   # MOUNTS: "overlay/file.py:/opt/venv/...:ro"
  if (( PROF )); then mkdir -p "$HOME/bench-data/libstrix-cache/cache/prof-$cfg"; ARGS="$ARGS --profiler-config={\"profiler\":\"torch\",\"torch_profiler_dir\":\"/cache/prof-$cfg\",\"torch_profiler_with_stack\":false,\"torch_profiler_use_gzip\":false}"; fi
  say "== $tag: K=$K ENVS=[$ENVS] ARGS=[$ARGS] SEQS=$SEQS BATCHED=$BATCHED"
  podman rm -f "$NAME" >/dev/null 2>&1
  # shellcheck disable=SC2086
  podman run -d --name "$NAME" -p "127.0.0.1:$PORT:8000" --device /dev/kfd --device /dev/dri --group-add keep-groups \
    --shm-size 16g -v "$HOME/models/libstrix:/models:ro" -v "$HOME/bench-data/libstrix-cache/cache:/cache" \
    -e MTP=0 -e STRIX_INKLING2_W4=1 -e SERVED_MODEL_NAME=ink100 -e HF_HUB_OFFLINE=1 -e VLLM_NO_USAGE_STATS=1 -e DO_NOT_TRACK=1 \
    -e EXTRA_ARGS="--enable-per-request-metrics --enable-prompt-tokens-details" -e STRIX_MIN_AVAIL_GB=9 -e STRIX_MIN_GPU_FREE_GB=14 \
    "${envs[@]}" "$IMG" /models/Inkling-2-Mini "${spec[@]}" \
    --gpu-memory-utilization=0.80 --max-model-len=131072 --max-num-batched-tokens=$BATCHED --max-num-seqs=$SEQS \
    --enable-auto-tool-choice --tool-call-parser=inkling --reasoning-parser=inkling $ARGS >/dev/null || { say "podman run failed"; return 1; }
  local i ok=0
  for ((i = 0; i < 2400; i += 5)); do
    curl -fsS -m 3 "$BASE/v1/models" >/dev/null 2>&1 && { ok=1; break; }
    [[ $(podman inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null) == true ]] || break
    sleep 5
  done
  podman logs "$NAME" > "$W/logs/$tag.start.log" 2>&1
  (( ok )) || { say "$tag did not come up; see logs/$tag.start.log"; podman rm -f "$NAME" >/dev/null; return 1; }
  say "ready after ${i}s"
  curl -fsS -m 300 "$BASE/v1/chat/completions" -H 'Content-Type: application/json' -d '{"model":"ink100","messages":[{"role":"user","content":"Say hello in five words."}],"max_tokens":32,"temperature":0,"chat_template_kwargs":{"enable_thinking":false}}' >/dev/null
  local m0 m1; m0=$(metrics)
  if (( PROF )); then
    local body='{"model":"ink100","messages":[{"role":"user","content":"Write a Python function that merges two sorted lists, with a docstring and three asserts. Output only code."}],"max_tokens":160,"temperature":0,"chat_template_kwargs":{"enable_thinking":false}}'
    curl -fsS -m 300 "$BASE/v1/chat/completions" -H 'Content-Type: application/json' -d "$body" >/dev/null
    curl -fsS -m 60 -X POST "$BASE/start_profile"; local t0=$(date +%s.%N)
    curl -fsS -m 300 "$BASE/v1/chat/completions" -H 'Content-Type: application/json' -d "$body" > "$OUT/$tag.prof-reply.json"
    local t1=$(date +%s.%N); curl -fsS -m 600 -X POST "$BASE/stop_profile"; m1=$(metrics)
    for ((i = 0; i < 600; i += 5)); do ls "$HOME/bench-data/libstrix-cache/cache/prof-$cfg"/dp0*profiler_out.txt >/dev/null 2>&1 && break; sleep 5; done
    sleep 20; say "trace files: $(ls -s "$HOME/bench-data/libstrix-cache/cache/prof-$cfg" | tr '\n' ' ')"
    say "profiled request wall $(python3 -c "print(round($t1 - $t0, 2))") s; spec before: $m0 after: $m1"
    podman logs "$NAME" > "$W/logs/$tag.run.log" 2>&1; podman stop -t 60 "$NAME" >/dev/null; podman rm -f "$NAME" >/dev/null
    for ((i = 0; i < 300; i += 5)); do (( $(gtt) <= 8 )) && break; sleep 5; done
    return 0
  fi
  if (( ! SKIPBENCH )); then
  python3 -I "$H/wt_bench.py" run --base "$BASE" --model ink100 --engine libstrix --name "$tag" --out-dir "$OUT" --reps "$REPS" --prefill "" --conc "$CONC" \
    --extra-json '{"chat_template_kwargs": {"enable_thinking": false}}' 2>&1 | tail -6
  fi
  m1=$(metrics)
  say "spec metrics before: $m0"; say "spec metrics after:  $m1"
  printf '{"tag": "%s", "cfg": "%s", "K": %s, "envs": "%s", "args": "%s", "m0": "%s", "m1": "%s"}\n' "$tag" "$cfg" "$K" "$ENVS" "$ARGS" "$m0" "$m1" >> "$W/spec-ledger.jsonl"
  if [[ -n $PREFILL ]]; then
    python3 -I "$W/prefill.py" "$BASE" ink100 "$OUT/$tag.prefill.json" "$PREFILL" 3 > "$W/logs/$tag.prefill.log" 2>&1
    say "prefill: $(python3 -c "
import json,sys
for n,v in json.load(open(sys.argv[1]))['sizes'].items(): print(n,'cold ttft',v['cold_ttft_med'],'s at',v['cold_prompt_tok_s_med'],'tok/s; warm follow-up',v['warm_followup']['ttft_s'],'s', end=' | ')" "$OUT/$tag.prefill.json" 2>&1)"
  elif (( CODE )); then
    # Code-output probe (29 Nov evening): thinking closed, every measured token is code. Greedy and T=1.0, then
    # aggregate at CODEAGG concurrent streams (greedy, 3 rounds).
    python3 -I "$W/codeprobe.py" single "$BASE" ink100 "$OUT/$tag.code-t0.jsonl" 0.0 512 > "$W/logs/$tag.code.log" 2>&1
    python3 -I "$W/codeprobe.py" single "$BASE" ink100 "$OUT/$tag.code-t1.jsonl" 1.0 512 >> "$W/logs/$tag.code.log" 2>&1
    python3 -I "$W/codeprobe.py" agg "$BASE" ink100 "$OUT/$tag.code-agg.json" "$CODEAGG" 0.0 3 512 >> "$W/logs/$tag.code.log" 2>&1
    say "code-output: $(python3 -c "
import json,statistics as st,sys
for t in ('t0','t1'):
    r=[json.loads(l) for l in open(sys.argv[1]+'.code-'+t+'.jsonl')]
    print(t,'tok_s med',st.median(x['tok_s'] for x in r),'tok/step med',st.median(x['tokens_per_step'] or 0 for x in r),'ms/step med',st.median(x['ms_per_step'] or 0 for x in r),end=' | ')
a=json.load(open(sys.argv[1]+'.code-agg.json'))['levels']
print('agg',{k:v['aggregate_tok_s'] for k,v in a.items()})" "$OUT/$tag" 2>&1)"
  else
  python3 -I "$W/probe.py" "$BASE" "$H" "$PROBE_TEMP" > "$OUT/$tag.probe.jsonl" 2>&1; say "code probe: $(python3 -c "import json,sys;r=[json.loads(l) for l in open(sys.argv[1]) if l.startswith(\"{\")];print(*[(x[\"tok_s\"],x[\"tokens_per_step\"],x[\"ms_per_step\"]) for x in r])" "$OUT/$tag.probe.jsonl")"
  fi
  if [[ -n $AGG ]]; then
    python3 -I "$W/agg.py" "$BASE" "$H" "$OUT/$tag.agg.json" "$AGG" 3 "$AGG_TEMP" > "$W/logs/$tag.agg.log" 2>&1
    say "aggregate: $(tr '\n' ' ' < "$W/logs/$tag.agg.log")"
  fi
  if (( DIVERGE )); then
    python3 -I "$W/diverge.py" run "$BASE" "$H" "$OUT/$tag.div.json" > "$W/logs/$tag.div.log" 2>&1
    say "divergence data: $(ls -s "$OUT/$tag.div.json" 2>&1)"
  fi
  if (( QCONC )); then
    # Quality where batched drafting is active (29 Nov evening): 8 streams at once with logprobs, compared with the
    # no-speculation reference, then the tools+code checks while 4 other code streams keep the batch busy.
    python3 -I "$W/diverge.py" runconc "$BASE" "$H" "$OUT/$tag.divconc.json" ink100 2 > "$W/logs/$tag.divconc.log" 2>&1
    say "concurrent divergence vs k0: $(python3 -I "$W/diverge.py" compare "$(ls "$OUT"/div-k0-*.div.json | head -1)" "$OUT/$tag.divconc.json" 2>&1 | tr '\n' ' ')"
    rm -f "$W/stop-load-$tag"
    ( while [[ ! -e $W/stop-load-$tag ]]; do python3 -I "$W/codeprobe.py" agg "$BASE" ink100 /dev/null "4" 0.0 1 512 >/dev/null 2>&1; done ) &
    local load=$!
    python3 -I "$H/wt_quality.py" --base "$BASE" --model ink100 --engine llamacpp --name "$tag-underload-q" --out-dir "$OUT" --suite tools,code --think off > "$W/logs/$tag.underload-q.log" 2>&1
    touch "$W/stop-load-$tag"; wait $load
    say "quality under 4-stream load: $(python3 -c "import json,sys;r=json.load(open(sys.argv[1]));t=r['tools'];c=r['code'];print('tools',t['tool_choice_correct'],t['tool_turns_correct'],t['round_trip_correct'],t['parse_rate'],t['schema_valid_rate'],'code pass@1',c['pass_at_1'])" "$OUT/$tag-underload-q.quality.json" 2>&1)"
  fi
  if (( QUALITY )); then
    python3 -I "$H/wt_quality.py" --base "$BASE" --model ink100 --engine llamacpp --name "$tag-q" --out-dir "$OUT" --suite tools,code --think off 2>&1 | tail -4
  fi
  podman logs "$NAME" > "$W/logs/$tag.run.log" 2>&1
  podman stop -t 60 "$NAME" >/dev/null; podman rm -f "$NAME" >/dev/null
  for ((i = 0; i < 300; i += 5)); do (( $(gtt) <= 8 )) && break; sleep 5; done
  say "$tag done; GTT $(gtt) GiB"
}

case ${1:-} in
  bw) bw ;;
  run) shift; for c in "$@"; do run_cfg "$c"; done ;;
  *) echo "usage: ink100.sh bw | run CFG..." >&2; exit 2 ;;
esac
