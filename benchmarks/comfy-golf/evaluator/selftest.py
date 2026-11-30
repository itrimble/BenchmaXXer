#!/usr/bin/env python3
"""Cross-checks golf_model.py: (1) against godot-golf's reference_sim.py for island tee shots; (2) against the
starter fixture's JavaScript for meadow rounds (no water involved). Usage: selftest.py GODOT_EVALUATOR_DIR"""
import json
import sys
sys.dont_write_bytecode = True  # never write caches next to the godot-golf evaluator
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import golf_model as gm  # noqa: E402

bad = 0
sys.path.insert(0, sys.argv[1])
import reference_sim as godot  # noqa: E402
hole = gm.get_hole("isla", 1)
n = 0
for p in [i / 20 for i in range(21)]:
    for a in (-1, -0.3, 0, 0.5):
        for w in ((0, 0), (8, 90), (8, 270), (6, 180), (9, 60)):
            g = godot.shot((0, 0, 0), p, a, *w)
            m = gm.shot(hole, [0, 0], p, a, {"speed_mps": w[0], "toward_deg": w[1]}, gm.DEFAULT)
            n += 1
            diffs = [abs(g["landing"][0] - m["landing"][0]), abs(g["landing"][2] - m["landing"][1]),
                     abs(g["rest"][0] - m["rest"][0]), abs(g["rest"][2] - m["rest"][1]), abs(g["roll_m"] - m["roll_m"])]
            if max(diffs) > 1e-9 or g["in_water"] != m["in_water"]:
                bad += 1
                print("godot mismatch", p, a, w, diffs, g["in_water"], m["in_water"])
print(f"godot-golf cross-check: {n - bad}/{n} identical")

fixture = HERE.parent / "fixture"
m_ok = m_n = 0
with tempfile.TemporaryDirectory() as tmp:
    for f in sorted((HERE / "inputs").glob("round-meadow-*.json")):
        inp = json.loads(f.read_text())
        if inp["preset"] == "dry_windy":
            continue
        out = Path(tmp) / f.name
        subprocess.run(["node", str(fixture / "bin" / "golf.js"), "round", str(f), str(out)], check=True)
        js, ref = json.loads(out.read_text()), gm.play(inp)
        m_n += 1
        same = js["score"] == ref["score"] and len(js["strokes"]) == len(ref["strokes"]) and all(
            abs(a["rest"][i] - b["rest"][i]) < 1e-9 and abs(a["carry_m"] - b["carry_m"]) < 1e-9
            for a, b in zip(js["strokes"], ref["strokes"]) for i in (0, 1))
        m_ok += same
        if not same:
            bad += 1
            print("starter mismatch", f.name)
print(f"starter JS cross-check: {m_ok}/{m_n} rounds identical")
sys.exit(1 if bad else 0)
