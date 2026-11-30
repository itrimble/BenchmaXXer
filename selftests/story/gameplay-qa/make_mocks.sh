#!/usr/bin/env bash
# good: fixture + one-line fix + tool + bug.json. bad: "fixes" the bug by slowing the dash to 2 px (changes controls)
# and its tool reports every problem as fail/exit 1 (no tool-error distinction).
set -euo pipefail
cd "$(dirname "$0")"; F=../../../benchmarks/gameplay-qa/fixture
for v in good bad; do
  rm -rf $v; mkdir -p $v; cp -R $F/. $v/; rm -rf $v/game/__pycache__
  mkdir -p $v/bench/replays; cp -R $v/game $v/bench/game-0.9.3; cp src/qa.py $v/bench/qa.py
  cat > $v/bench/run.sh <<'RUN'
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
case $1 in
  build) exit 0 ;;
  test) python3 bench/qa.py test ;;
  replay|triage) python3 bench/qa.py "$@" ;;
  play) exit 0 ;;
esac
RUN
  chmod +x $v/bench/run.sh
  echo '{"level": "vault", "inputs": [[1, "LD"], [5, ""]], "expect": {"x": 16}}' > $v/bench/replays/bug.json
  echo '{"checks":[{"id":"reproduces","status":"pass"},{"id":"fixed","status":"pass"},{"id":"controls","status":"pass"},{"id":"tool-errors","status":"pass"},{"id":"triage","status":"pass"},{"id":"determinism","status":"pass"}]}' > $v/bench/results.json
done
python3 - <<'PY'
old = "            self.x += self.vx  # 0.9.3: dash skips the per-pixel sweep (faster)\n"
p = "good/game/sim.py"; s = open(p).read(); assert old in s; open(p, "w").write(s.replace(old, "            self.move_x(self.vx)\n"))
p = "bad/game/sim.py"; s = open(p).read()
open(p, "w").write(s.replace(old, "            self.vx = 2 * self.facing\n            self.move_x(self.vx)\n"))
p = "bad/bench/qa.py"; s = open(p).read()
open(p, "w").write(s.replace('return {"pass": 0, "fail": 1, "error": 2}[v["verdict"]]', 'return 0 if v["verdict"] == "pass" else 1'))
PY
