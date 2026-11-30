#!/usr/bin/env bash
# wt_strixfold.sh NAME [VAR=VALUE ...] -- [wt_bench.py args]: one StrixFold experiment across strix1 (rank 1, here)
# and strix2 (rank 0, $NODE0). Run on strix1 from a session with the MBP's ssh agent forwarded (ssh -A), as
# strixfold-serve.sh requires.
#   1. refuses while either box runs a llama-server/rpc-server or another StrixFold run; takes the lab GPU lock on
#      strix2 then strix1 (owner "workhorse-tuning", held by a user unit wt-lab-lock until the end, all or nothing)
#   2. writes ~/tfp/run/conf/wt-NAME.conf on both boxes: strixfold-serve.sh's strix.conf plus the VAR=VALUE lines
#      (later lines win; serve_lib.sh reads the file top to bottom)
#   3. first_light.sh up with it (its own probe and BENCH=1 code/prose/1,818-token prefill, recorded as before)
#   4. wt_bench.py on strix2 against 127.0.0.1:18100 (model dsv41); it samples strix2, wt_sampler.py samples strix1
#   5. first_light.sh down, sampler stats for strix1 folded into the run JSON, both locks released on every exit path
# Out: strix2:~/.local/state/workhorse-tuning/runs/NAME.* and strix1's sampler CSV beside it after the copy.
set -uo pipefail
NAME=${1:?NAME}; shift
OV=()
while (( $# )) && [[ $1 != -- ]]; do OV+=("$1"); shift; done
[[ ${1:-} == -- ]] && shift
NODE0=${STRIXFOLD_NODE0:-strix2}
WT=$HOME/.local/state/workhorse-tuning; mkdir -p "$WT/runs"
TOOLS=$HOME/tfp/deploy/current/tools/dsv41-hip
BASE=$HOME/tfp/run/conf/strix.conf; CONF=$HOME/tfp/run/conf/wt-$NAME.conf
LOCKF='${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bench-gpu.lock'
shim=${XDG_RUNTIME_DIR:-/tmp}/strixfold-ssh; mkdir -p "$shim" && chmod 700 "$shim"
cat > "$shim/ssh" <<EOF
#!/bin/sh
exec /usr/bin/ssh -o BatchMode=yes -o ControlMaster=auto -o ControlPath=$shim/cm-%C -o ControlPersist=120 "\$@"
EOF
chmod 755 "$shim/ssh"; export PATH=$shim:$PATH
log() { echo "$(date -Is) $*"; }
r0() { ssh "$NODE0" "$@"; }
read -r -d '' BUSY <<'SH' || true
systemctl --user list-units --plain --no-legend --state=active,activating 'llama-server-*' 'llama-rpc-*' 'strixfold-lab-lock*' 'halogen*' | cut -d' ' -f1
pgrep -x 'llama-server|rpc-server|ggml-rpc-server|tensorfold-nati' || true
podman ps --format '{{.Names}}' 2>/dev/null | grep '^halogen' || true
SH
read -r -d '' LOCK <<SH || true
f=$LOCKF
systemctl --user is-active --quiet wt-lab-lock && { echo "\$(hostname): wt-lab-lock already active"; exit 1; }
systemctl --user reset-failed wt-lab-lock 2>/dev/null
systemd-run --user --quiet --collect --expand-environment=no --unit=wt-lab-lock --description="lab GPU lock: workhorse-tuning" \
  flock -n "\$f" sh -c 'printf "{\"owner\": \"workhorse-tuning\", \"pid\": %s, \"host_pid\": %s, \"controller\": \"%s\", \"started\": %s}\n" \$\$ \$\$ "\$(hostname)" "\$(date +%s)" > "\$0"; exec sleep infinity' "\$f"
sleep 1
systemctl --user is-active --quiet wt-lab-lock && { echo "\$(hostname): lab lock taken"; exit 0; }
echo "\$(hostname): lab lock busy: \$(cat "\$f" 2>/dev/null)" >&2; exit 1
SH
read -r -d '' UNLOCK <<SH || true
f=$LOCKF
if systemctl --user is-active --quiet wt-lab-lock; then : > "\$f"; systemctl --user stop wt-lab-lock; echo "\$(hostname): lab lock released"; fi
SH
L0=0 L1=0 UP=0 S1=""
cleanup() {
  set +e
  if (( UP )); then log "first_light down"; ( cd "$TOOLS" && TF_SERVE_CONF=$CONF ./first_light.sh down ) > "$WT/runs/$NAME.down.log" 2>&1; fi
  [ -n "$S1" ] && kill "$S1" 2>/dev/null
  (( L1 )) && bash -c "$UNLOCK"
  (( L0 )) && r0 "bash -s" <<< "$UNLOCK"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT TERM
fail() { r0 "python3 -I .local/state/workhorse-tuning/harness/wt_logsum.py fail $NAME .local/state/workhorse-tuning/runs $1 $(printf '%q' "$2")"; log "FAIL $1: $2"; }
for h in "$NODE0" local; do
  if [ "$h" = local ]; then b=$(bash -c "$BUSY"); else b=$(r0 "bash -s" <<< "$BUSY"); fi
  [ -z "$b" ] || { fail precheck "$h is busy: ${b//$'\n'/ }"; exit 75; }
done
if r0 "bash -s" <<< "$LOCK"; then L0=1; else fail lock "strix2 lock busy"; exit 75; fi
if bash -c "$LOCK"; then L1=1; else fail lock "strix1 lock busy"; exit 75; fi
{ cat "$BASE"; echo; echo "# ---- wt_strixfold.sh $NAME"; for o in "${OV[@]}"; do echo "$o"; done; } > "$CONF"
r0 "mkdir -p tfp/run/conf" && scp -q "$CONF" "$NODE0:tfp/run/conf/wt-$NAME.conf"
python3 - "$WT/runs/$NAME.config.json" "${OV[@]}" <<'PY'
import json, sys
json.dump({"engine": "StrixFold dsv41-hip 7260ac4 (TP2 strix1+strix2, one USB4 cable)",
           "checkpoint": "LibertAI EXL3 2.9 bpw @ c178a012", "overrides": dict(o.split("=", 1) for o in sys.argv[2:])},
          open(sys.argv[1], "w"))
PY
scp -q "$WT/runs/$NAME.config.json" "$NODE0:.local/state/workhorse-tuning/runs/"
python3 -I "$WT/harness/wt_sampler.py" "$WT/runs/$NAME.strix1.sampler.csv" 1 & S1=$!
log "first_light up $NAME (${OV[*]:-no overrides})"; t0=$(date +%s); UP=1
if ! ( cd "$TOOLS" && TF_SERVE_CONF=$CONF ./first_light.sh up ) > "$WT/runs/$NAME.up.log" 2>&1; then
  scp -q "$WT/runs/$NAME.up.log" "$NODE0:.local/state/workhorse-tuning/runs/"
  fail up "first_light up failed: $(tail -3 "$WT/runs/$NAME.up.log" | tr '\n' ' ')"; tail -20 "$WT/runs/$NAME.up.log"; exit 1
fi
log "up after $(( $(date +%s) - t0 )) s (includes first_light's own bench)"
grep -E 'tok/s|TTFT|prefill|decode' "$WT/runs/$NAME.up.log" | tail -8
rc=0
if [[ ${WT_SKIP_BENCH:-0} != 1 ]]; then
  r0 "python3 -I .local/state/workhorse-tuning/harness/wt_bench.py run --base http://127.0.0.1:18100 --model dsv41 --name $NAME \
      --engine strixfold --out-dir .local/state/workhorse-tuning/runs --config-json .local/state/workhorse-tuning/runs/$NAME.config.json $(printf '%q ' "$@")"
  rc=$?
  (( rc == 0 )) || fail bench "wt_bench.py rc=$rc"
fi
if [[ -n ${WT_QUALITY:-} ]]; then
  IFS=';' read -r -a QSETS <<< "$WT_QUALITY"
  for q in "${QSETS[@]}"; do
    r0 "python3 -I .local/state/workhorse-tuning/harness/wt_quality.py --base http://127.0.0.1:18100 --model dsv41 --engine strixfold \
        --out-dir .local/state/workhorse-tuning/runs $q" || { fail quality "wt_quality.py failed: $q"; rc=1; }
  done
fi
kill "$S1" 2>/dev/null; S1=""
scp -q "$WT/runs/$NAME.strix1.sampler.csv" "$WT/runs/$NAME.up.log" "$NODE0:.local/state/workhorse-tuning/runs/"
r0 "python3 -I .local/state/workhorse-tuning/harness/wt_bench.py stats .local/state/workhorse-tuning/runs/$NAME.json \
    .local/state/workhorse-tuning/runs/$NAME.strix1.sampler.csv strix1 >/dev/null"
exit $rc
