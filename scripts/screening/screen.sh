#!/bin/bash
# Screening tier (Ian, 4 Dec 2026): a first read on a new model in about half an hour to two hours, before deciding
# whether it deserves a full overnight v3 suite. Runs on the controller (strix1):
#   screen.sh PRESET [--greedy] [--wait]
# 1. Loads PRESET on both boxes (the trial queue: GPU lock, benchmark mode, Halogen or llama.cpp).
# 2. On each box, right after the load: the 8-job quick test (hidden unit tests, greedy, 16,000-token replies).
# 3. Four v3 tasks split across the boxes, same prompts, harness and 1-hour cap as every v3 result:
#    kanban-board (web app, also the smoke check) and sand-machine on one box, cpp-pinball and last-shift-fps on
#    the other. Chosen because they separate the models we have scored (Halogen vs GLM, Flash-Next, Inkling).
# Sampling: the preset's card recipe, or --greedy (as Halogen's own v3 runs). Report: screen_report.py DIR.
set -euo pipefail
preset=${1:?usage: screen.sh PRESET [--greedy] [--wait]}; shift
[[ $preset =~ ^[a-z0-9][a-z0-9._-]{0,60}$ ]] || { echo "bad preset name: $preset" >&2; exit 2; }
greedy=0; wait=0
for a in "$@"; do case $a in --greedy) greedy=1 ;; --wait) wait=1 ;; *) echo "unknown option $a" >&2; exit 2 ;; esac; done
busy() { systemctl --user list-units --state=active --no-legend 'trial1204*' 'screen-*' 'agent-queue*' 2>/dev/null | awk '{print $1}' || true; }   # waiters count: a chain hands boxes over between passes
while [[ -n $(busy) ]]; do
  if [[ $wait == 0 ]]; then echo "The boxes are busy with: $(busy | tr '\n' ' ')- rerun with --wait to start afterwards." >&2; exit 1; fi
  sleep 60
done
stamp=$(date +%m%d%H%M); tag=screen$stamp$([[ $greedy == 1 ]] && echo g || true)
d=~/bench-data/screen/$preset-$tag; mkdir -p "$d"
for h in strix1 strix2; do printf "%s screen pid 0\n" "$(date +%s)" > "$d/heartbeat-$h"; done
cd ~/bench-controller
for h in strix1 strix2; do
  systemd-run --user --unit="screen-$h" --collect -q -E BENCH_QUEUE_DIR="$d" -E SPLIT=1 -E QUICK=1 \
    -E PRESETS="$preset" -E TASKS=kanban-board,cpp-pinball,sand-machine,last-shift-fps -E SUITE_PREFIX="$tag" \
    -E GREEDY=$greedy python3 "$HOME/bench-controller/queue3-trial.py" "$h"
  sleep 5
done
echo "Screening $preset ($([[ $greedy == 1 ]] && echo greedy || echo card settings)) on both boxes."
echo "Progress: tail -f $d/queue-strix1.log $d/queue-strix2.log    Report: python3 ~/bench-controller/screen_report.py $d"
