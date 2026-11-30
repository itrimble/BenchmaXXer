"""Mock candidate CLI for sand-machine (self-test only).
mutated: water has no direction memory and uses the tick's d like sand (the naive rule that makes water oscillate)."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
# Bundled inside a mock workspace (selftest.sh): bench/mock/{mock_cli.py,_kit,eval}; else the repo layout.
EVAL = HERE / "eval" if (HERE / "eval").is_dir() else HERE.parents[2] / "benchmarks" / "sand-machine" / "evaluator"
KIT = HERE / "_kit" if (HERE / "_kit").is_dir() else HERE.parent / "_kit"
sys.path[:0] = [str(EVAL), str(KIT)]
import kit  # noqa: E402
from make_inputs import SLOPE  # noqa: E402

variant = sys.argv[2] if sys.argv[1] == "--variant" else "good"
argv = sys.argv[3:] if sys.argv[1] == "--variant" else sys.argv[1:]
R = kit.load_reference(EVAL / "reference_sim.py", variant, [("d = self.dir.pop((x, y), 1)", "self.dir.pop((x, y), 1)")])
if argv[0] == "build":
    lw = json.loads((EVAL / "inputs" / "leaky-wall.json").read_text())
    kit.write_dist(".", [({"cmd": "run", "input": lw}, R.run(lw))])
elif argv[0] == "run":
    R.write(R.run(json.loads(Path(argv[1]).read_text())), argv[2])
elif argv[0] == "solve":
    acts = [{"t": 1, "tool": t, "x": x, "y": y} for t, x, y in SLOPE]
    c = dict(json.loads((EVAL / "inputs" / "mixed-feed.json").read_text()), ticks=3000, snapshots=[], actions=acts)
    R.write(R.run(c), argv[1])
    (Path(argv[1]) / "actions.json").write_text(json.dumps(acts) + "\n")
elif argv[0] in ("test", "play"):
    print(f"mock {argv[0]}: nothing to do")
else:
    sys.exit(f"unknown subcommand {argv[0]}")
