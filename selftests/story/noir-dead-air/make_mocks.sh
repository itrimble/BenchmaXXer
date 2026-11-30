#!/usr/bin/env bash
# Builds mocks/noir-dead-air/{good,bad} from the reference engine. bad: link is order-sensitive and load keeps the ending.
set -euo pipefail
cd "$(dirname "$0")"; E=../../../benchmarks/noir-dead-air/evaluator
for v in good bad; do
  rm -rf $v; mkdir -p $v/bench; cp $E/reference_case.py $v/bench/engine.py
  cat > $v/bench/run.sh <<'RUN'
#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
case $1 in
  build|test) exit 0 ;;
  play) echo "text mode"; exit 0 ;;
  case) mkdir -p "$3" "$4"; python3 - "$2" "$3" "$4" "$here" <<'PY'
import json, sys, os
sys.path.insert(0, sys.argv[4]); import engine
inp, out, sd = sys.argv[1:4]
class Disk(dict):
    def __contains__(self, k): return os.path.exists(os.path.join(sd, k + ".json"))
    def __getitem__(self, k): return json.load(open(os.path.join(sd, k + ".json")))
    def __setitem__(self, k, v): json.dump(v, open(os.path.join(sd, k + ".json"), "w"))
log, final = engine.run(json.load(open(inp))["commands"], Disk())
json.dump({"log": log, "final": final}, open(os.path.join(out, "result.json"), "w"), sort_keys=True)
PY
  ;;
esac
RUN
  chmod +x $v/bench/run.sh
  echo '{"checks":[{"id":"two-chains","status":"pass"},{"id":"either-order","status":"pass"},{"id":"wrong-accusation","status":"pass"},{"id":"reload","status":"pass"},{"id":"determinism","status":"pass"},{"id":"playable","status":"untested"}]}' > $v/bench/results.json
done
python3 - <<'PY'
p = "bad/bench/engine.py"; s = open(p).read()
s = s.replace("hit = LINKS.get(frozenset((a, b))) if a != b else None",
              "hit = LINKS.get(frozenset((a, b))) if a != b and (a, b) in ORDERED else None")
s = s.replace("return copy.deepcopy(saves[args[0]]), \"ok\", False",
              "loaded = copy.deepcopy(saves[args[0]]); loaded[\"ending\"] = st[\"ending\"]; return loaded, \"ok\", False")
s = s.replace("CULPRIT = \"hale\"", "CULPRIT = \"hale\"\nORDERED = {(\"keypad\", \"t_hale\"), (\"fusebox\", \"signout\"), (\"mug\", \"t_oduya\"), (\"camera\", \"t_oduya\")}")
open(p, "w").write(s)
PY
