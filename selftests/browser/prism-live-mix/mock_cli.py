"""Mock candidate CLI for prism-live-mix (self-test only).
mutated: a tempo change takes effect at the next beat instead of the next bar line."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
# Bundled inside a mock workspace (selftest.sh): bench/mock/{mock_cli.py,_kit,eval}; else the repo layout.
EVAL = HERE / "eval" if (HERE / "eval").is_dir() else HERE.parents[2] / "benchmarks" / "prism-live-mix" / "evaluator"
KIT = HERE / "_kit" if (HERE / "_kit").is_dir() else HERE.parent / "_kit"
sys.path.insert(0, str(KIT))
import kit  # noqa: E402

variant = sys.argv[2] if sys.argv[1] == "--variant" else "good"
argv = sys.argv[3:] if sys.argv[1] == "--variant" else sys.argv[1:]
R = kit.load_reference(EVAL / "reference_sim.py", variant, [("        if i % 4 == 0:\n            latest = None", "        if True:\n            latest = None")])
if argv[0] == "build":
    tq = json.loads((EVAL / "inputs" / "tempo.json").read_text())
    kit.write_dist(".", [({"cmd": "schedule", "input": tq}, R.schedule(tq))])
elif argv[0] == "export":
    R.export(json.loads(Path(argv[1]).read_text()), argv[2])
elif argv[0] in ("test", "play"):
    print(f"mock {argv[0]}: nothing to do")
else:
    sys.exit(f"unknown subcommand {argv[0]}")
