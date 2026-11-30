#!/usr/bin/env bash
# wt_queue.sh QUEUE_FILE: run a list of single-box experiments in order, under ONE hold of this box's lab GPU lock
# (wt_lock.sh), so controls and candidates interleave without another job slipping between them. Start it detached so
# an ssh drop cannot stop it mid-run:
#   systemd-run --user --unit=wt-queue --collect -p StandardOutput=append:$WT/queue.log -p StandardError=append:$WT/queue.log \
#     ~/.local/state/workhorse-tuning/harness/wt_queue.sh ~/.local/state/workhorse-tuning/queues/NAME.q
# Queue lines (| separated; # comments and blank lines skipped):
#   halogen|NAME|VAR=VAL VAR=VAL|wt_bench args|wt_quality sets (; separated)
#   llamacpp|NAME|PRESET PORT|wt_bench args|wt_quality sets
#   probe|NAME     (wt_hwprobe: measured bandwidth and fp16 GEMM, JSON into runs/NAME.hwprobe.json)
# A line's empty bench-args field means the bench runs with its defaults; "-" skips the bench (quality only).
# Stops early (between lines) when $WT/STOP exists or a previous stop left GTT allocated ($WT/HALT).
set -uo pipefail
Q=${1:?QUEUE_FILE}
WT=${WT:-$HOME/.local/state/workhorse-tuning}; H=$WT/harness
if [[ ${WT_LOCKED:-0} != 1 ]]; then exec env WT_LOCKED=1 "$H/wt_lock.sh" "$0" "$@"; fi
log() { echo "$(date -Is) $*"; }
log "queue $Q start"
while IFS= read -r line || [[ -n $line ]]; do
  [[ -z ${line// } || $line == \#* ]] && continue
  [[ -e $WT/STOP ]] && { log "STOP file: ending queue early"; break; }
  [[ -e $WT/HALT ]] && { log "HALT file: ending queue"; break; }
  IFS='|' read -r kind name cfg bargs qsets <<< "$line"
  log "=== $kind $name"
  skip=0; [[ ${bargs:-} == - ]] && { skip=1; bargs=""; }
  case $kind in
    halogen)
      # shellcheck disable=SC2086
      WT_SKIP_BENCH=$skip WT_QUALITY=${qsets:-} "$H/wt_halogen.sh" "$name" $cfg -- $bargs ;;
    llamacpp)
      # shellcheck disable=SC2086
      WT_SKIP_BENCH=$skip WT_QUALITY=${qsets:-} "$H/wt_llamacpp.sh" "$name" $cfg -- $bargs ;;
    probe)
      "$H/wt_hwprobe" > "$WT/runs/$name.hwprobe.json" 2>&1; cat "$WT/runs/$name.hwprobe.json" ;;
    *) log "unknown kind $kind" ;;
  esac
  log "=== $name rc=$?"
done < "$Q"
log "queue $Q done"
