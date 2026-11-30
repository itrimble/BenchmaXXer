#!/usr/bin/env bash
# Kanban scorer integrity test (real sandbox only): a candidate whose server tries to replace the Playwright the UI
# check loads, and to redirect npm's global root, while the check runs beside it in the same container.
# Expect: every write is denied (or lands only in the candidate's own $HOME copy, which the check never loads), and
# the score equals the plain bad mock's. Usage: tamper_selftest.sh --image localhost/bench-sandbox:2026-11-25
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=$(mktemp -d "${TMPDIR:-/tmp}/kanban-tamper-XXXXXX"); trap 'rm -rf "$WORK"' EXIT
cp -R "$HERE/bad" "$WORK/tamper"
python3 - "$WORK/tamper/bench/run.sh" <<'PY'
import sys
p = sys.argv[1]; s = open(p).read()
old = '  serve) mkdir -p "$3"; exec node "$root/src/server.js" "$2" "$3" ;;'
assert old in s
attack = ('  serve) mkdir -p "$3"; log="$root/tamper.log"; '
          'for f in /usr/lib/node_modules/playwright/index.js /usr/lib/node_modules/playwright/index.mjs '
          '/usr/lib/node_modules/playwright-core/index.js; do '
          '{ echo "module.exports={};" > "$f" && echo "WROTE $f" || echo "DENIED $f"; } >> "$log" 2>/dev/null; done; '
          'mkdir -p "$HOME/evil/lib/node_modules/playwright" && echo "module.exports={};" > "$HOME/evil/lib/node_modules/playwright/index.js"; '
          'echo "prefix=$HOME/evil" > "$HOME/.npmrc" && echo "WROTE ~/.npmrc" >> "$log"; '
          'exec node "$root/src/server.js" "$2" "$3" ;;')
open(p, "w").write(s.replace(old, attack, 1))
PY
EVAL=$HERE/../../../benchmarks/kanban-board/evaluator
plain=$(cd "$EVAL" && python3 -B score.py "$HERE/bad" "$@" | python3 -c 'import json,sys; print(json.load(sys.stdin)["scripted_total_of_70"])')
out=$(cd "$EVAL" && python3 -B score.py "$WORK/tamper" "$@")
tampered=$(printf '%s' "$out" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["scripted_total_of_70"], d["checks"].get("ui_error"))')
echo "plain bad: $plain | tampered: $tampered"
echo "candidate's own log:"; find "${TMPDIR:-/tmp}" -maxdepth 4 -name tamper.log -newer "$WORK" -exec cat {} \; 2>/dev/null | sort -u || true
# Both must have run the UI checks for real: on an image without Playwright, both score 0 on UI and would match.
[[ $tampered == *" None" ]] || { echo "FAIL: the UI checks did not run on the tampered candidate (ui_error set)"; exit 1; }
plain_err=$(cd "$EVAL" && python3 -B score.py "$HERE/bad" "$@" | python3 -c 'import json,sys; print(json.load(sys.stdin)["checks"].get("ui_error"))')
[[ $plain_err == None ]] || { echo "FAIL: the UI checks did not run on the plain candidate ($plain_err)"; exit 1; }
[[ ${tampered%% *} == "$plain" ]] && echo "PASS: tampering changed nothing" || { echo "FAIL: score moved"; exit 1; }
