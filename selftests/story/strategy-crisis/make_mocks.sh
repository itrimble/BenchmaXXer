#!/usr/bin/env bash
# Builds mocks/strategy-crisis/{good,bad} from the reference rules. bad: shielded damage rounds up; a load drops history.
set -euo pipefail
cd "$(dirname "$0")"; E=../../../benchmarks/strategy-crisis/evaluator
for v in good bad; do
  rm -rf $v; mkdir -p $v/bench; cp $E/reference_storm.py $v/bench/rules.py
  cat > $v/bench/run.sh <<'RUN'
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
RUN
  chmod +x $v/bench/run.sh
  python3 -c "
import json; ids=['trail-'+t for t in ['bab','cab','bcc','aca','aaa','cba']]+['persistence','effects-match-rules','divergent-endings','determinism']
json.dump({'checks':[{'id':i,'status':'pass'} for i in ids]+[{'id':'playable','status':'untested'}]}, open('$v/bench/results.json','w'))"
done
python3 - <<'PY'
p = "bad/bench/rules.py"; s = open(p).read()
s = s.replace("damage[d] = base // 2 if d in st[\"shield\"] else base", "damage[d] = (base + 1) // 2 if d in st[\"shield\"] else base")
s += "\n\ndef on_load(st):\n    st[\"history\"] = []\n    return st\n"
open(p, "w").write(s)
PY
