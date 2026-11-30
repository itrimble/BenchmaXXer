#!/usr/bin/env bash
# wt_squeue.sh QUEUE_FILE: StrixFold experiments in order, on strix1, each through wt_strixfold.sh (which takes and
# releases both boxes' lab locks per run). Needs the MBP's ssh agent (ssh -A strix1 ...). Lines (| separated):
#   NAME|VAR=VAL VAR=VAL|wt_bench args ("-" = quality only)|wt_quality sets (; separated)
# Stops between lines when ~/.local/state/workhorse-tuning/STOP exists.
set -uo pipefail
Q=${1:?QUEUE_FILE}; WT=$HOME/.local/state/workhorse-tuning
log() { echo "$(date -Is) $*"; }
log "squeue $Q start"
while IFS= read -r line || [[ -n $line ]]; do
  [[ -z ${line// } || $line == \#* ]] && continue
  [[ -e $WT/STOP ]] && { log "STOP file: ending early"; break; }
  IFS='|' read -r name ov bargs qsets <<< "$line"
  skip=0; [[ ${bargs:-} == - ]] && { skip=1; bargs=""; }
  log "=== $name ($ov)"
  # shellcheck disable=SC2086
  WT_SKIP_BENCH=$skip WT_QUALITY=${qsets:-} "$WT/harness/wt_strixfold.sh" "$name" $ov -- $bargs < /dev/null
  log "=== $name rc=$?"
done < "$Q"
log "squeue $Q done"
