#!/usr/bin/env bash
# Builds mocks/kanban-board/bad from good: search is case-sensitive (CLI and page), and Delete in the page only
# removes the card from the DOM without saving it.
set -euo pipefail
cd "$(dirname "$0")"; rm -rf bad; cp -R good bad; rm -rf bad/.state
python3 - <<'PY'
p = "bad/src/board.js"; s = open(p).read()
s = s.replace("const s = q.trim().toLowerCase();", "const s = q.trim();")
s = s.replace("!k.title.toLowerCase().includes(s) && !k.notes.toLowerCase().includes(s)", "!k.title.includes(s) && !k.notes.includes(s)")
open(p, "w").write(s)
p = "bad/src/index.html"; s = open(p).read()
s = s.replace("if (e.key === 'Delete') o = {op: 'delete', id: k.id};", "if (e.key === 'Delete') { d.remove(); return; }")
open(p, "w").write(s)
PY
