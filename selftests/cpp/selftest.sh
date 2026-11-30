#!/usr/bin/env bash
# Rebuilds the mock candidates and scores each. Arguments go to score.py; with none it uses --unsafe-local (this Mac,
# mocks only). On a strix host: selftest.sh --image localhost/bench-sandbox:2026-11-25 (the real sandbox path).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
flags=("$@"); (( ${#flags[@]} )) || flags=(--unsafe-local)
bash "$HERE/make_mocks.sh"
for b in cpp-typing-tutor cpp-pinball cpp-voxel cpp-synth; do
  for k in good bad; do
    python3 "$HERE/../../benchmarks/$b/evaluator/score.py" "$HERE/$b/$k" "${flags[@]}" --out "$HERE/$b/score-$k.json" > /dev/null
    python3 - "$HERE/$b/score-$k.json" "$b" "$k" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
print(f"{sys.argv[2]:18} {sys.argv[3]:5} scripted {d['scripted_total_of_80']}/80  unreproduced claims: {d['unreproduced_claims']}")
PY
  done
done
