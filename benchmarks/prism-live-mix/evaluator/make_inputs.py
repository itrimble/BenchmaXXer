"""Regenerates inputs/ (evaluator-only): event replays covering layer build-up and decay, bar-quantised tempo
changes (including two requests in one bar), mutes of every layer, priority merges, grid-exact events, tempo limits,
calibrated taps on the grading boundaries, and one two-minute challenge round."""
import json
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference_sim as R  # noqa: E402


def board(rng, t0, t1, rate_ms, kinds=("match", "match", "match", "combo", "clear", "miss")):
    out, t = [], t0
    while t < t1:
        t += rng.randint(rate_ms // 2, rate_ms * 3 // 2)
        k = rng.choice(kinds)
        out.append({"t_ms": t, "type": k, **({"size": rng.choice([3, 3, 4, 5, 6])} if k == "match" else {})})
    return out


def taps(rng, beats, n, cal):
    return sorted(round(rng.choice(beats) + cal + rng.uniform(-140, 140)) for _ in range(n))


def main():
    rng = random.Random(8)
    cases = {}
    ev = board(rng, 500, 14000, 600) + board(rng, 22000, 28000, 900)
    cases["steady"] = {"bpm": 120, "duration_ms": 30000, "calibration_ms": 0, "events": ev}
    ev = board(rng, 300, 38000, 700) + [{"t_ms": 12000, "type": "tempo", "bpm": 150},
                                        {"t_ms": 25300, "type": "tempo", "bpm": 90},
                                        {"t_ms": 25700, "type": "tempo", "bpm": 172}]
    cases["tempo"] = {"bpm": 100, "duration_ms": 40000, "calibration_ms": 20, "events": ev}
    ev = board(rng, 0, 29000, 500) + [{"t_ms": 3100, "type": "mute", "layer": "groove"},
                                      {"t_ms": 7777, "type": "unmute", "layer": "groove"},
                                      {"t_ms": 9000, "type": "mute", "layer": "cues"},
                                      {"t_ms": 9000, "type": "mute", "layer": "cues"},
                                      {"t_ms": 13250, "type": "unmute", "layer": "cues"},
                                      {"t_ms": 15500, "type": "mute", "layer": "lead"},
                                      {"t_ms": 16000, "type": "unmute", "layer": "pulse"},
                                      {"t_ms": 21000, "type": "unmute", "layer": "lead"},
                                      {"t_ms": 26000, "type": "mute", "layer": "pulse"}]
    cases["mutes"] = {"bpm": 132, "duration_ms": 30000, "calibration_ms": 0, "events": ev}
    ev = [{"t_ms": 1000, "type": "match", "size": 3}, {"t_ms": 1000, "type": "clear"}, {"t_ms": 1010, "type": "combo"},
          {"t_ms": 1333, "type": "miss"}, {"t_ms": 1334, "type": "match", "size": 6},
          {"t_ms": 2000, "type": "tempo", "bpm": 60}, {"t_ms": 2001, "type": "match", "size": 5},
          {"t_ms": 6000, "type": "tempo", "bpm": 180}, {"t_ms": 6000, "type": "combo"},
          {"t_ms": 9800, "type": "clear"}, {"t_ms": 9990, "type": "match", "size": 4}]
    cases["edges"] = {"bpm": 90, "duration_ms": 10000, "calibration_ms": -15, "events": ev,
                      "taps": [35, 36, 85, 86, 600, 1300, 9999]}
    ev = board(rng, 0, 119000, 450) + [{"t_ms": 30500, "type": "tempo", "bpm": 140},
                                       {"t_ms": 61000, "type": "tempo", "bpm": 112},
                                       {"t_ms": 90250, "type": "tempo", "bpm": 160},
                                       {"t_ms": 45000, "type": "mute", "layer": "lead"},
                                       {"t_ms": 52000, "type": "unmute", "layer": "lead"}]
    cases["challenge"] = {"bpm": 128, "duration_ms": 120000, "calibration_ms": 35, "events": ev}
    for name, c in cases.items():
        s = R.schedule(c)
        if "taps" not in c:
            c["taps"] = taps(rng, s["beats"], 24, c["calibration_ms"])
            s = R.schedule(c)
        (HERE / "inputs" / f"{name}.json").write_text(json.dumps(c) + "\n")
        layers = [len(b["layers"]) for b in s["bars"]]
        print(f"{name:9s} beats={len(s['beats'])} cues={len(s['cues'])} bars={len(s['bars'])} layer-counts={sorted(set(layers))} "
              f"mutes={len(s['mutes'])} taps={[t['grade'][0] for t in s['taps']][:12]} score={s['tap_score']}")


if __name__ == "__main__":
    main()
