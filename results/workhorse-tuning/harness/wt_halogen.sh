#!/usr/bin/env bash
# wt_halogen.sh NAME [HALOGEN_VAR=VALUE ...] -- [wt_bench.py args]: one Halogen experiment on this box (strix2).
# Starts halogen-flash-server exactly as ~/.local/bin/halogen-serve does (same pinned image digest, devices, rootless
# podman, 127.0.0.1 only) plus the given -e variables, waits for /v1/models, saves the startup log, runs wt_bench.py
# against it, saves the serve log and its summary (wt_logsum.py: memory left, lookup-table reads, GPU-queue evictions,
# commit per round), then stops it with a 60 s grace period and checks GTT went back down (else writes $WT/HALT and
# every later run refuses). Every failed attempt appends a "failure" line to the ledger. Run it under wt_lock.sh.
# Set WT_QUALITY="wt_quality.py args" to run the quality suite against the same server after the bench.
# Out: $WT/runs/NAME.{json,config.json,startup.log,serve.log,logsum.json,sampler.csv}.
set -uo pipefail
NAME=${1:?NAME}; shift
ENVS=()
while (( $# )) && [[ $1 != -- ]]; do ENVS+=(-e "$1"); shift; done
[[ ${1:-} == -- ]] && shift
WT=${WT:-$HOME/.local/state/workhorse-tuning}
IMAGE=ghcr.io/peonist-ai/halogen-flash-server@sha256:773073448dc9ff4a8c6b6c278802e254fd5f1546764e27531aeb3b77cb13482e
HDIR=$HOME/models/halogen/qwen3.8-flash-next
PORT=${WT_PORT:-18102}; C=halogen-wt-$PORT
mkdir -p "$WT/runs"
log() { echo "$(date -Is) $*"; }
fail() { python3 -I "$WT/harness/wt_logsum.py" fail "$NAME" "$WT/runs" "$1" "$2"; log "FAIL $1: $2"; }
STARTED=0
stop() {
  (( STARTED )) || return 0
  podman stop -t 60 "$C" >/dev/null 2>&1; podman rm -f "$C" >/dev/null 2>&1
  sleep 3; local g; g=$(cat /sys/class/drm/card1/device/mem_info_gtt_used)
  if (( g > 4 * 1024**3 )); then fail gtt-after-stop "GTT still $((g / 1024**2)) MiB after stop"; touch "$WT/HALT"; fi
  log "stopped; GTT $((g / 1024**2)) MiB"
}
trap stop EXIT
trap 'exit 129' HUP
trap 'exit 130' INT TERM
[[ -e $WT/HALT ]] && { log "HALT file present ($WT/HALT): a previous stop left GTT allocated; refusing"; exit 4; }
gtt=$(cat /sys/class/drm/card1/device/mem_info_gtt_used)
(( gtt < 4 * 1024**3 )) || { fail precheck "GTT already holds $((gtt / 1024**3)) GiB with nothing of ours running"; exit 3; }
ss -ltnH "( sport = :$PORT )" | grep -q . && { fail precheck "port $PORT in use"; exit 1; }
podman rm -f "$C" >/dev/null 2>&1
log "start $NAME: ${ENVS[*]:-(defaults)}"; t0=$(date +%s); STARTED=1
podman run -d --name "$C" -p "127.0.0.1:$PORT:8731" --device /dev/kfd --device /dev/dri --group-add keep-groups \
  --ipc=host --ulimit memlock=-1:-1 -v "$HDIR:/models:ro" -e HALOGEN_CHECKPOINT=/models/qwen38-flash-next-v2.hgn \
  "${ENVS[@]}" "$IMAGE" >/dev/null || { fail start "podman run failed"; exit 1; }
for _ in $(seq 1 180); do
  curl -fsS --max-time 3 "http://127.0.0.1:$PORT/v1/models" >/dev/null 2>&1 && break
  if [[ $(podman inspect -f '{{.State.Running}}' "$C" 2>/dev/null) != true ]]; then
    podman logs "$C" > "$WT/runs/$NAME.startup.log" 2>&1
    fail start "container exited: $(tail -3 "$WT/runs/$NAME.startup.log" | tr '\n' ' ')"; exit 1
  fi
  sleep 3
done
if ! curl -fsS --max-time 3 "http://127.0.0.1:$PORT/v1/models" >/dev/null; then
  podman logs "$C" > "$WT/runs/$NAME.startup.log" 2>&1; fail start "not ready after 9 min"; exit 1
fi
startup=$(( $(date +%s) - t0 )); log "ready after ${startup}s"
podman logs "$C" > "$WT/runs/$NAME.startup.log" 2>&1
curl -s "http://127.0.0.1:$PORT/health" > "$WT/runs/$NAME.health.json"
python3 - "$WT/runs/$NAME.config.json" "$startup" "${ENVS[@]}" <<'PY'
import json, sys
out, st, *e = sys.argv[1:]
env = dict(x.split("=", 1) for x in e[1::2])
json.dump({"engine": "halogen 0.20.7", "image": "sha256:773073448dc9", "checkpoint": "qwen38-flash-next-v2.hgn @ fe3653f3",
           "env": env, "startup_s": int(st)}, open(out, "w"))
PY
model=$(curl -s "http://127.0.0.1:$PORT/v1/models" | python3 -c 'import json,sys;print(json.load(sys.stdin)["data"][0]["id"])')
rc=0
if [[ ${WT_SKIP_BENCH:-0} != 1 ]]; then
  python3 -I "$WT/harness/wt_bench.py" run --base "http://127.0.0.1:$PORT" --model "$model" --name "$NAME" --engine halogen \
    --out-dir "$WT/runs" --config-json "$WT/runs/$NAME.config.json" "$@"
  rc=$?
  (( rc == 0 )) || fail bench "wt_bench.py rc=$rc"
fi
if [[ -n ${WT_QUALITY:-} ]]; then
  IFS=';' read -r -a QSETS <<< "$WT_QUALITY"
  for q in "${QSETS[@]}"; do
    # shellcheck disable=SC2086  # each set is a word list on purpose
    python3 -I "$WT/harness/wt_quality.py" --base "http://127.0.0.1:$PORT" --model "$model" --engine halogen \
      --out-dir "$WT/runs" $q || { fail quality "wt_quality.py failed: $q"; rc=1; }
  done
fi
podman logs "$C" > "$WT/runs/$NAME.serve.log" 2>&1
python3 -I "$WT/harness/wt_logsum.py" "$NAME" "$WT/runs" | cut -c1-400
log "rc=$rc; stopping"
exit $rc
