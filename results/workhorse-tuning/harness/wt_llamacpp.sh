#!/usr/bin/env bash
# wt_llamacpp.sh NAME PRESET [PORT] -- [wt_bench.py args]: the same model on llama.cpp (llama-server through the lab's
# model-serve.sh, the preset's GGUF and context, --jinja), for the speed baseline and the quality comparison. Run it
# under wt_lock.sh. WT_QUALITY="args;args" runs wt_quality.py sets after the bench; WT_SKIP_BENCH=1 skips the bench.
set -uo pipefail
NAME=${1:?NAME}; PRESET=${2:?PRESET}; PORT=${3:-18099}; shift 3
[[ ${1:-} == -- ]] && shift
WT=${WT:-$HOME/.local/state/workhorse-tuning}
MS=${MODEL_SERVE:-$HOME/.local/share/bosgame-guide/scripts/model-serve.sh}
mkdir -p "$WT/runs"
log() { echo "$(date -Is) $*"; }
fail() { python3 -I "$WT/harness/wt_logsum.py" fail "$NAME" "$WT/runs" "$1" "$2"; log "FAIL $1: $2"; }
STARTED=0
stop() { (( STARTED )) && "$MS" stop "$PORT"; }
trap stop EXIT
trap 'exit 129' HUP
trap 'exit 130' INT TERM
t0=$(date +%s); STARTED=1
"$MS" start "$PRESET" "$PORT" || { fail start "model-serve.sh start $PRESET failed"; exit 1; }
log "ready after $(( $(date +%s) - t0 ))s"
python3 - "$WT/runs/$NAME.config.json" "$PRESET" "$(( $(date +%s) - t0 ))" "$(git -C "$HOME/.local/src/llama.cpp" rev-parse --short HEAD 2>/dev/null)" <<'PY'
import json, sys
json.dump({"engine": "llama.cpp llama-server (ROCm 10.2) " + sys.argv[4], "preset": sys.argv[2], "startup_s": int(sys.argv[3])},
          open(sys.argv[1], "w"))
PY
rc=0
if [[ ${WT_SKIP_BENCH:-0} != 1 ]]; then
  python3 -I "$WT/harness/wt_bench.py" run --base "http://127.0.0.1:$PORT" --model "$PRESET" --name "$NAME" --engine llamacpp \
    --out-dir "$WT/runs" --config-json "$WT/runs/$NAME.config.json" "$@" || { fail bench "wt_bench.py failed"; rc=1; }
fi
if [[ -n ${WT_QUALITY:-} ]]; then
  IFS=';' read -r -a QSETS <<< "$WT_QUALITY"
  for q in "${QSETS[@]}"; do
    # shellcheck disable=SC2086
    python3 -I "$WT/harness/wt_quality.py" --base "http://127.0.0.1:$PORT" --model "$PRESET" --engine llamacpp \
      --out-dir "$WT/runs" $q || { fail quality "wt_quality.py failed: $q"; rc=1; }
  done
fi
exit $rc
