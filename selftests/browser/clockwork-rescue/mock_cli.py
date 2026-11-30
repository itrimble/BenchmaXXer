"""Mock candidate CLI for clockwork-rescue (self-test only). mutated: X restarts every tick it is held (no edge detection)."""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
# Bundled inside a mock workspace (selftest.sh): bench/mock/{mock_cli.py,_kit,eval}; else the repo layout.
EVAL = HERE / "eval" if (HERE / "eval").is_dir() else HERE.parents[2] / "benchmarks" / "clockwork-rescue" / "evaluator"
KIT = HERE / "_kit" if (HERE / "_kit").is_dir() else HERE.parent / "_kit"
sys.path[:0] = [str(EVAL), str(KIT)]
import reference_sim as R  # noqa: E402
import kit  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--variant", default="good")
ap.add_argument("cmd")
ap.add_argument("rest", nargs="*")
a = ap.parse_args()
if a.variant == "mutated":
    _step = R.World.step

    def step(self, inp):
        self.prev = self.prev.replace("X", "")
        _step(self, inp)
    R.World.step = step

if a.cmd == "build":
    fr = json.loads((EVAL / "inputs" / "fail-recover.json").read_text())
    kit.write_dist(".", [({"cmd": "replay", "input": fr}, R.replay(fr).result())])
elif a.cmd == "replay":
    R.write(R.replay(json.loads(Path(a.rest[0]).read_text())), a.rest[1])
elif a.cmd in ("test", "play"):
    print(f"mock {a.cmd}: nothing to do")
else:
    sys.exit(f"unknown subcommand {a.cmd}")
