#!/usr/bin/env bash
# wt_lock.sh CMD...: run CMD holding this box's shared lab GPU lock ($XDG_RUNTIME_DIR/bench-gpu.lock), owner
# "workhorse-tuning". Waits (up to WT_LOCK_WAIT_S, default 4 h) for the lock; refuses to start while any model server
# it did not start is up (llama-server-*/llama-rpc-* units, rpc-server, a strixfold or halogen unit, a halogen podman
# container). The body is the one-line JSON the lab's runner/state.py reads. Released (body cleared) on every exit.
set -uo pipefail
LOCK=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bench-gpu.lock
busy() {
  systemctl --user list-units --plain --no-legend --state=active,activating 'llama-server-*' 'llama-rpc-*' 'strixfold*' 'halogen*' \
    | grep -v '^strixfold-lab-lock' | grep -q . && return 0
  pgrep -x 'rpc-server|ggml-rpc-server|llama-server' >/dev/null && return 0
  podman ps --format '{{.Names}}' 2>/dev/null | grep -q '^halogen' && return 0
  return 1
}
exec 9<>"$LOCK" || { echo "wt_lock: cannot open $LOCK" >&2; exit 70; }
deadline=$(( $(date +%s) + ${WT_LOCK_WAIT_S:-14400} ))
while :; do
  while busy; do (( $(date +%s) > deadline )) && { echo "wt_lock: host busy, gave up" >&2; exit 75; }; sleep 20; done
  left=$(( deadline - $(date +%s) )); (( left > 0 )) || { echo "wt_lock: gave up waiting" >&2; exit 75; }
  echo "$(date -Is) wt_lock: waiting for the lock (holder: $(head -c 200 "$LOCK" | tr '\n' ' '))"
  flock -w "$left" 9 || { echo "wt_lock: lock wait timed out" >&2; exit 75; }
  busy || break
  flock -u 9; echo "$(date -Is) wt_lock: a model server came up while queued; waiting again"
done
printf '{"owner": "workhorse-tuning", "pid": %d, "host_pid": %d, "controller": "%s", "started": %d}\n' $$ $$ "$(hostname)" "$(date +%s)" > "$LOCK"
echo "$(date -Is) wt_lock: lock taken on $(hostname)"
release() { : > "$LOCK"; flock -u 9; echo "$(date -Is) wt_lock: lock released on $(hostname)"; }
trap release EXIT
trap 'exit 130' INT TERM
"$@"
