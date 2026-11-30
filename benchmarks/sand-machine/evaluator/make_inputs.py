"""Regenerates inputs/ (evaluator-only): the three published constructions, the mixed feed with a known working
machine, and hidden variants for pumps, tools mid-run and a large random grid."""
import copy
import json
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import constructions as C  # noqa: E402
import reference_sim as R  # noqa: E402

SLOPE = [("filter", 3 + i, 4 + i) for i in range(9)] + [("wall", 2 + i, 4 + i) for i in range(1, 9)]
PUMP_LAB = {"ticks": 600, "snapshots": [40, 300], "grid": [
    "##################",
    "#................#",
    "#................#",
    "#..#.............#",
    "#..#P########....#",
    "#...P.......#....#",
    "#...P.......#....#",
    "#www........#....#",
    "#wwww.......#....#",
    "#wwwww#BBBBB#XXXX#",
    "##################"],
    "feeders": [{"x": 10, "y": 1, "material": "sand", "every": 3, "count": 40},
                {"x": 2, "y": 1, "material": "water", "every": 7, "count": 20}]}


def tools_run():
    c = copy.deepcopy(C.HOPPER)
    c["ticks"], c["snapshots"] = 500, [30, 31, 120, 121, 300]
    c["actions"] = [{"t": 30, "tool": "wall", "x": 4, "y": 2}, {"t": 30, "tool": "erase", "x": 4, "y": 2},
                    {"t": 31, "tool": "erase", "x": 5, "y": 5}, {"t": 31, "tool": "erase", "x": 0, "y": 0},
                    {"t": 40, "tool": "water", "x": 7, "y": 2}, {"t": 40, "tool": "sand", "x": 8, "y": 2},
                    {"t": 41, "tool": "sand", "x": 8, "y": 2}, {"t": 50, "tool": "wall", "x": 99, "y": 2},
                    {"t": 60, "tool": "pump", "x": 7, "y": 8}, {"t": 60, "tool": "erase", "x": 7, "y": 9},
                    {"t": 120, "tool": "filter", "x": 7, "y": 8}, {"t": 120, "tool": "erase", "x": 8, "y": 8},
                    {"t": 121, "tool": "filter", "x": 8, "y": 8}, {"t": 200, "tool": "launch", "x": 3, "y": 3},
                    {"t": 250, "tool": "erase", "x": 6, "y": 7}, {"t": 250, "tool": "water", "x": 6, "y": 7}]
    return c


def big(seed):
    rng = random.Random(seed)
    w, h = 40, 30
    g = [["#" if x in (0, w - 1) or y in (0, h - 1) else "." for x in range(w)] for y in range(h)]
    for y in range(2, h - 2):
        for x in range(1, w - 1):
            r = rng.random()
            g[y][x] = "#" if r < 0.08 else "f" if r < 0.12 else "s" if r < 0.22 else "w" if r < 0.34 else "P" if r < 0.35 else "."
    for x in range(1, w - 1):
        g[h - 2][x] = "B" if x % 7 < 3 else "X" if x % 7 == 3 else g[h - 2][x]
    return {"ticks": 600, "snapshots": [1, 2, 3, 100, 333], "grid": ["".join(r) for r in g],
            "feeders": [{"x": 10, "y": 1, "material": "mix", "every": 1, "count": 300},
                        {"x": 30, "y": 1, "material": "water", "every": 2, "count": 100}]}


def main():
    cases = {c["name"]: {k: v for k, v in c.items() if k != "name"} for c in C.PUBLISHED}
    solved = copy.deepcopy(cases["mixed-feed"])
    solved["ticks"], solved["snapshots"] = 3000, [500, 1500]
    solved["actions"] = [{"t": 1, "tool": t, "x": x, "y": y} for t, x, y in SLOPE]
    cases.update({"mixed-solved": solved, "pump-lab": PUMP_LAB, "tools": tools_run(), "big": big(9)})
    for name, c in cases.items():
        (HERE / "inputs" / f"{name}.json").write_text(json.dumps(c) + "\n")
        r = R.run(c)
        print(f"{name:13s} ticks={r['ticks']} ignored={r['ignored_actions']} pumped={r['pumped']} "
              + " ".join(f"{m}:" + ",".join(f"{k}={v}" for k, v in n.items() if v) for m, n in r["counts"].items()))


if __name__ == "__main__":
    main()
