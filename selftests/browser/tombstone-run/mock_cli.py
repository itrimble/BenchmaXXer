"""Mock candidate CLI for tombstone-run (self-test only).
mutated: lands on the ground from inside a pit (no y0 >= 0 check), the bug the reference had in its first draft."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
# Bundled inside a mock workspace (selftest.sh): bench/mock/{mock_cli.py,_kit,eval}; else the repo layout.
EVAL = HERE / "eval" if (HERE / "eval").is_dir() else HERE.parents[2] / "benchmarks" / "tombstone-run" / "evaluator"
KIT = HERE / "_kit" if (HERE / "_kit").is_dir() else HERE.parent / "_kit"
sys.path.insert(0, str(KIT))
import kit  # noqa: E402

variant = sys.argv[2] if sys.argv[1] == "--variant" else "good"
argv = sys.argv[3:] if sys.argv[1] == "--variant" else sys.argv[1:]
R = kit.load_reference(EVAL / "reference_sim.py", variant, [(" and y0 >= 0", "")])
if argv[0] == "build":
    inp = json.loads((EVAL / "inputs" / "session-seed-zero.json").read_text())
    kit.write_dist(".", [({"cmd": "session", "input": inp}, R.session(inp)[0])])
elif argv[0] in ("test", "play"):
    print(f"mock {argv[0]}: nothing to do")
else:
    R.main(["reference_sim.py", *argv])
