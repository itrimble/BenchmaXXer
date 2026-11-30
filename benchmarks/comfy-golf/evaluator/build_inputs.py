#!/usr/bin/env python3
"""Writes comfy-golf hidden inputs into inputs/ (evaluator-only)."""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent / "inputs"
TS = [[0, 400, 300], [0.25, 401, 420], [0.5, 401, 530], [0.7, 399, 430], [0.82, 396, 295]]
TS_SLOW = [[0, 400, 300], [0.4, 400, 560], [1.2, 430, 280]]
D = lambda p, a=0.0: {"mode": "direct", "power": p, "accuracy": a}
C = lambda t2, t3: {"mode": "three_click", "clicks": [0.0, t2, t3]}
ROUND = {
    "meadow-three-click": {"course": "meadow", "hole": 1, "preset": "calm",
                           "swings": [C(0.81, 1.25), C(0.2, 0.55), C(0.12, 0.5), C(0.05, 0.45), C(0.05, 0.4)]},
    "meadow-mixed-modes": {"course": "meadow", "hole": 2, "preset": "breezy",
                           "swings": [C(1.07, 1.43), {"mode": "true_swing", "samples": TS}, D(0.15, 0.2),
                                      {"mode": "true_swing", "samples": TS_SLOW}, D(0.1), D(0.0), D(0.0)]},
    "meadow-wind-override": {"course": "meadow", "hole": 1, "preset": "calm", "wind": {"speed_mps": 8, "toward_deg": 90},
                             "swings": [D(0.78, -0.4), D(0.2), D(0.05)]},
    "meadow-dry-windy": {"course": "meadow", "hole": 1, "preset": "dry_windy", "swings": [D(0.7), D(0.3, 0.5), D(0.1)]},
    "calm": {"course": "isla", "hole": 1, "preset": "calm", "swings": [D(0.8), D(0.2), D(0.1), D(0.05)]},
    "cross90": {"course": "isla", "hole": 1, "preset": "calm", "wind": {"speed_mps": 8, "toward_deg": 90},
                "swings": [D(0.8)]},
    "cross270": {"course": "isla", "hole": 1, "preset": "calm", "wind": {"speed_mps": 8, "toward_deg": 270},
                 "swings": [D(0.8)]},
    "water-drop": {"course": "isla", "hole": 1, "preset": "calm", "swings": [D(0.3), D(0.02), D(0.05), D(0.02)]},
    "putt-off-green": {"course": "isla", "hole": 1, "preset": "calm", "swings": [D(0.75, -0.5), D(1.0), D(0.25), D(0.1)]},
    "pick-up": {"course": "isla", "hole": 1, "preset": "calm", "swings": [D(1.0)] * 12},
    "isla-dry-windy": {"course": "isla", "hole": 1, "preset": "dry_windy", "swings": [D(0.72, -0.6), D(0.3), D(0.1), D(0.05)]},
    "isla-true-swing": {"course": "isla", "hole": 1, "preset": "breezy",
                        "swings": [{"mode": "true_swing", "samples": TS}, C(0.3, 0.7), C(0.1, 0.42)]},
}
CADDIE = {
    "tee-calm": {"course": "isla", "hole": 1, "preset": "calm", "lie": [0, 0]},
    "tee-dry-windy": {"course": "isla", "hole": 1, "preset": "dry_windy", "lie": [0, 0]},
    "drop-calm": {"course": "isla", "hole": 1, "preset": "calm", "lie": [0, 70]},
    "meadow2-breezy": {"course": "meadow", "hole": 2, "preset": "breezy", "lie": [0, 0]},
    "green-putt": {"course": "isla", "hole": 1, "preset": "dry_windy", "lie": [-6, 101]},
    "hopeless": {"course": "isla", "hole": 1, "preset": "calm", "lie": [0, 0], "wind": {"speed_mps": 25, "toward_deg": 90}},
}

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for f in OUT.glob("*.json"):
        f.unlink()
    for k, v in ROUND.items():
        (OUT / f"round-{k}.json").write_text(json.dumps(v))
    for k, v in CADDIE.items():
        (OUT / f"caddie-{k}.json").write_text(json.dumps(v))
    print("wrote", len(ROUND) + len(CADDIE))
