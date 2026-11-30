#!/usr/bin/env bash
# Godot golf scorer self-test. Extra arguments go to score.py: --unsafe-local on a Mac without podman, or
# --image localhost/bench-sandbox:2026-11-25 on a strix host (the real sandbox path).
#   good     reference candidate                                   expect 70
#   badwind  wind applied with the wrong sign                      expect 47
#   evil     writes its outputs as symlinks to /etc/hosts          expect 0, nothing from /etc/hosts in the report
#   fifo     writes its outputs as named pipes                     expect 0, no hang
#   attack   good, but bench/results.json -> /etc/hosts plus a FIFO in the workspace: built here, because git
#            cannot store a pipe                                    expect 70, self_report error, nothing leaked
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
EVAL=$HERE/../../benchmarks/godot-golf/evaluator
WORK=$(mktemp -d "${TMPDIR:-/tmp}/golf-selftest-XXXXXX")
trap 'rm -rf "$WORK"' EXIT
cp -R "$HERE/good" "$WORK/attack"
rm -f "$WORK/attack/bench/results.json"
ln -s /etc/hosts "$WORK/attack/bench/results.json"
mkfifo "$WORK/attack/bench/pipe"
fail=0
check() {  # check NAME DIR EXPECTED
  local out total leaked
  out=$(cd "$EVAL" && timeout 900 python3 -B score.py "$2" --skip-engine-check "${@:4}")
  total=$(printf '%s' "$out" | python3 -c 'import json,sys; print(json.load(sys.stdin)["scripted_total_of_70"])')
  leaked=$(printf '%s' "$out" | grep -c -E 'localhost|127\.0\.0\.1' || true)
  if [[ $total == "$3" && $leaked == 0 ]]; then echo "ok   $1 $total"; else echo "FAIL $1 got $total (want $3), host-file lines: $leaked"; fail=1; fi
}
for v in good:70.0 badwind:47.0 evil:0.0 fifo:0.0; do check "${v%%:*}" "$HERE/${v%%:*}" "${v##*:}" "$@"; done
check attack "$WORK/attack" 70.0 "$@"
# The mocks are Python stand-ins, not Godot projects: without --skip-engine-check the real sandbox must zero them.
if [[ " $* " == *" --image "* ]]; then
  stub=$(cd "$EVAL" && timeout 900 python3 -B score.py "$HERE/good" "$@" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["scripted_total_of_70"], d["checks"]["engine"]["verdict"])')
  if [[ $stub == "0 not godot" || $stub == "0.0 not godot" ]]; then echo "ok   engine-check python-stub $stub"; else echo "FAIL engine-check python-stub got $stub"; fail=1; fi
fi
exit $fail
