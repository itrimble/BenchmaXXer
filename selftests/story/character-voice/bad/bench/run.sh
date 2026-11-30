#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
case $1 in
  build|test|play) exit 0 ;;
  talk|validate) python3 - "$@" <<'PY'
import json, os, sys
sys.path.insert(0, "bench"); import dialogue_engine as e
cmd = sys.argv[1]
if cmd == "validate":
    g = json.load(open(sys.argv[2])); os.makedirs(sys.argv[3], exist_ok=True); errs = e.validate(g)
    json.dump({"ok": not errs, "errors": errs}, open(os.path.join(sys.argv[3], "validation.json"), "w")); sys.exit(0)
inp, out, sd = sys.argv[2:5]; os.makedirs(out, exist_ok=True); os.makedirs(sd, exist_ok=True)
g = json.load(open("dialogue/graph.json")); d = json.load(open(inp)); st = None
if "load" in d:
    p = os.path.join(sd, d["load"] + ".json")
    if not os.path.exists(p):
        json.dump({"error": "no_save"}, open(os.path.join(out, "result.json"), "w")); sys.exit(2)
    st = json.load(open(p))
st = e.talk(g, d["choices"], st)
if "save" in d: json.dump(st, open(os.path.join(sd, d["save"] + ".json"), "w"))
json.dump(e.result(st), open(os.path.join(out, "result.json"), "w"), sort_keys=True)
json.dump(e.captions(g, st["steps"]), open(os.path.join(out, "captions.json"), "w"), sort_keys=True)
PY
  ;;
esac
