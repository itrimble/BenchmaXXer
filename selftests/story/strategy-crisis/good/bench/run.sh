#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
case $1 in
  build|test) exit 0 ;;
  play) exit 0 ;;
  trail) mkdir -p "$3" "$4"; python3 - "$2" "$3" "$4" "$here" <<'PY'
import json, os, sys
sys.path.insert(0, sys.argv[4]); import rules
inp, out, sd = sys.argv[1:4]
d = json.load(open(inp)); st = None
def write(obj, code):
    json.dump(obj, open(os.path.join(out, "result.json"), "w"), sort_keys=True); sys.exit(code)
if "load" in d:
    p = os.path.join(sd, d["load"] + ".json")
    if not os.path.exists(p): write({"error": "no_save"}, 2)
    st = json.load(open(p)); st = rules.on_load(st) if hasattr(rules, "on_load") else st
try:
    recs, ign, st = rules.play(d["choices"], st)
except ValueError as e:
    write({"error": "invalid_choice", "index": e.args[1]}, 2)
if "save" in d: json.dump(st, open(os.path.join(sd, d["save"] + ".json"), "w"))
write(rules.result(recs, ign, st), 0)
PY
  ;;
esac
