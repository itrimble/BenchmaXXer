#!/usr/bin/env bash
# Re-runs every browser one-shot scorer on its good and mutated mock. Arguments go to score.py; with none it uses
# --unsafe-local (this Mac, local Chrome). On a strix host: selftest.sh --image localhost/bench-sandbox:2026-11-25
# (the real sandbox path: candidate commands and Chromium run in podman).
# Each mock is bundled into a temp copy first: bench/mock/ holds mock_cli.py, the shared kit and a copy of that
# benchmark's evaluator code and inputs, so the candidate is self-contained inside the container's /work.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
flags=("$@"); (( ${#flags[@]} )) || flags=(--unsafe-local)
WORK=$(mktemp -d "${TMPDIR:-/tmp}/browser-selftest-XXXXXX")
trap 'rm -rf "$WORK"' EXIT
for id in clockwork-rescue prism-live-mix sand-machine dungeon-daily tombstone-run; do
  for v in good mutated; do
    ws=$WORK/$id-$v
    cp -R "$HERE/$id/$v" "$ws"
    mkdir -p "$ws/bench/mock/_kit" "$ws/bench/mock/eval"
    cp "$HERE/$id/mock_cli.py" "$ws/bench/mock/"
    cp "$HERE/_kit/"*.py "$ws/bench/mock/_kit/"
    cp "$HERE/../../benchmarks/$id/evaluator/"*.py "$ws/bench/mock/eval/"
    [[ -d $HERE/../../benchmarks/$id/evaluator/inputs ]] && cp -R "$HERE/../../benchmarks/$id/evaluator/inputs" "$ws/bench/mock/eval/"
    sed -i.bak -E 's#"\$\{BROWSER_MOCKS[^}]*\}/[a-z-]+/mock_cli.py"#bench/mock/mock_cli.py#' "$ws/bench/run.sh" && rm -f "$ws/bench/run.sh.bak"
    grep -q 'bench/mock/mock_cli.py' "$ws/bench/run.sh" || { echo "could not rewrite $id/$v run.sh" >&2; exit 1; }
    python3 "$HERE/../../benchmarks/$id/evaluator/score.py" "$ws" "${flags[@]}" --out "$WORK/$id-$v.json" > /dev/null
    python3 -c "import json,sys; r=json.load(open(sys.argv[1])); print(f'{sys.argv[2]:17s} {sys.argv[3]:8s} {r[\"scripted_total_of_70\"]:5}/70  flagged={r[\"unreproduced_claims\"]}')" "$WORK/$id-$v.json" "$id" "$v"
  done
done
