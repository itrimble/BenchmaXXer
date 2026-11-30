#!/usr/bin/env bash
# Builds mock candidate workspaces from the evaluator references (good) and mutated copies (bad).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
BM=$HERE/../../benchmarks
mk() {  # mk <bench> <good|bad> <reference file> <run.sh body> <results ids...>
  local bench=$1 kind=$2 refsrc=$3 body=$4; shift 4
  local d=$HERE/$bench/$kind/bench
  rm -rf "${HERE:?}/${bench:?}/${kind:?}"; mkdir -p "$d"
  cp "$BM/$bench/evaluator/$refsrc" "$d/"
  printf '#!/usr/bin/env bash\nset -euo pipefail\nD=$(cd "$(dirname "$0")" && pwd)\ncase $1 in\n  build|test) exit 0 ;;\n%s\n  *) echo "unknown subcommand" >&2; exit 2 ;;\nesac\n' "$body" > "$d/run.sh"
  chmod +x "$d/run.sh"
  python3 - "$d/results.json" "$@" <<'PY'
import json, sys
json.dump({"checks": [{"id": i, "status": "pass", "evidence": "mock", "note": "mock candidate"} for i in sys.argv[2:]]},
          open(sys.argv[1], "w"), indent=1)
PY
}
mutate() {  # mutate <bench> <file> <python-regex> <replacement>
  python3 - "$HERE/$1/bad/bench/$2" "$3" "$4" <<'PY'
import re, sys
p, pat, rep = sys.argv[1:]
s = open(p).read(); n = len(re.findall(pat, s))
n = len(re.findall(pat, s, re.M))
assert n == 1, f"mutation pattern matched {n} times in {p}"
open(p, "w").write(re.sub(pat, rep, s, flags=re.M))
PY
}

# cpp-typing-tutor: bad = heatmap keyed by the typed character instead of the target character
T='  session) python3 "$D/reference.py" session "$2" "$3" "$4" ;;'
IDS="stroke-metrics timeout heatmap persistence ghost-determinism ctest playable"
mk cpp-typing-tutor good reference.py "$T" $IDS
mk cpp-typing-tutor bad reference.py "$T" $IDS
mutate cpp-typing-tutor reference.py 'mistakes\[want\] = mistakes.get\(want, 0\) \+ 1' 'mistakes[ch] = mistakes.get(ch, 0) + 1'

# cpp-synth: bad = a tempo change takes effect one bar late
T='  render|save|render-project) python3 "$D/reference.py" "$1" "$2" "$3" ;;'
IDS="wav-valid duration-and-positions tempo-switch click-reference mute-solo reload determinism ctest playable"
mk cpp-synth good reference.py "$T" $IDS
mk cpp-synth bad reference.py "$T" $IDS
mutate cpp-synth reference.py 'changes = \{int\(c\["bar"\]\): ' 'changes = {int(c["bar"]) + 1: '

# cpp-voxel: bad = an edit rebuilds only its own chunk's mesh (neighbour meshes go stale)
T='  terrain|walk) python3 "$D/reference.py" "$@" ;;
  perf) mkdir -p "$2"; echo "{\"p95_frame_ms\": 0, \"peak_rss_mb\": 0, \"worst_chunk_ms\": 0}" > "$2/perf.json" ;;'
IDS="terrain-hashes chunk-boundaries border-edit persistence shelter determinism ctest playable"
mk cpp-voxel good reference.py "$T" $IDS
mk cpp-voxel bad reference.py "$T" $IDS
mutate cpp-voxel reference.py 'REBUILD_NEIGHBOURS = True' 'REBUILD_NEIGHBOURS = False'

# cpp-pinball: bad = no substeps (one end-of-step overlap test per step), so fast balls can tunnel
T='  scenario|game|replay) python3 "$D/reference.py" "$1" "$2" "$3" ;;'
IDS="no-tunnelling bumper-once multiball-scoring ramp-and-combo flipper-save seeded-replay ctest playable"
mk cpp-pinball good reference.py "$T" $IDS
mk cpp-pinball bad reference.py "$T" $IDS
mutate cpp-pinball reference.py '^SUBSTEP = 0\.5$' 'SUBSTEP = 1000.0'
