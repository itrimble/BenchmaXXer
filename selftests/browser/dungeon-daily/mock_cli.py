"""Mock candidate CLI for dungeon-daily (self-test only).
mutated: field of view uses a strict radius test (d^2 < r^2), a classic off-by-one."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
# Bundled inside a mock workspace (selftest.sh): bench/mock/{mock_cli.py,_kit,eval}; else the repo layout.
EVAL = HERE / "eval" if (HERE / "eval").is_dir() else HERE.parents[2] / "benchmarks" / "dungeon-daily" / "evaluator"
KIT = HERE / "_kit" if (HERE / "_kit").is_dir() else HERE.parent / "_kit"
sys.path.insert(0, str(KIT))
import kit  # noqa: E402

variant = sys.argv[2] if sys.argv[1] == "--variant" else "good"
argv = sys.argv[3:] if sys.argv[1] == "--variant" else sys.argv[1:]
R = kit.load_reference(EVAL / "reference_sim.py", variant, [("(y - py) ** 2 <= radius * radius", "(y - py) ** 2 < radius * radius")])
if argv[0] == "build":
    q = json.loads((EVAL / "inputs" / "fov-7.json").read_text())
    kit.write_dist(".", [({"cmd": "fov", "input": q}, {"visible": R.fov(q["tiles"], q["x"], q["y"], q["radius"])})])
elif argv[0] in ("test", "play"):
    print(f"mock {argv[0]}: nothing to do")
else:
    R.main(["reference_sim.py", *argv])
