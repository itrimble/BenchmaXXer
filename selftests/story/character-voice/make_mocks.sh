#!/usr/bin/env bash
# good: reference engine with file saves + authored graph. bad: 150 ms cue gap, a line that says 21:45, and `once`
# choices are never hidden.
set -euo pipefail
cd "$(dirname "$0")"; E=../../../benchmarks/character-voice/evaluator
for v in good bad; do
  rm -rf $v; mkdir -p $v/bench $v/dialogue; cp $E/reference_dialogue.py $v/bench/dialogue_engine.py
  python3 make_graph.py $v/dialogue/graph.json
  cat > $v/bench/run.sh <<'RUN'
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
RUN
  chmod +x $v/bench/run.sh
  python3 -c "
import json; ids=['path-%d'%i for i in range(1,6)]+['clue-consistency','branch-readiness','caption-alignment','replay-after-reload','determinism']
json.dump({'checks':[{'id':i,'status':'pass'} for i in ids]}, open('$v/bench/results.json','w'))"
done
python3 - <<'PY'
p = "bad/bench/dialogue_engine.py"; s = open(p).read()
s = s.replace("            t += 200\n", "            t += 150\n")
s = s.replace('        if c["once"] and f"{n[\'id\']}/{c[\'id\']}" in st["taken"]:\n            continue\n', "")
open(p, "w").write(s)
p = "bad/dialogue/graph.json"; g = json.load(open(p)) if False else None
import json
g = json.load(open(p))
for n in g["nodes"]:
    if n["id"] == "pressed":
        n["text"] = "I've given you times and numbers. Lamp went at 21:45, I said. Try the pub."
json.dump(g, open(p, "w"), indent=1)
PY
grep -c "t += 150" bad/bench/dialogue_engine.py; grep -c 'st\["taken"\]:' bad/bench/dialogue_engine.py || true
