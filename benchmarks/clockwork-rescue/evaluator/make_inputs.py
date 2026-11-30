"""Regenerates inputs/*.json (evaluator-only). Controller replays come from simple scripted policies run on the
reference model, plus seeded random fuzz; custom levels exercise ladders, platforms, ceilings and out-of-world falls."""
import json
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference_sim as R  # noqa: E402


class Pilot:
    def __init__(self, level=None):
        self.w, self.level, self.keys = R.World(level), level, []

    def press(self, keys, n=1):
        for _ in range(n):
            self.keys.append(keys)
            self.w.step("".join(sorted(set(keys))))

    def until(self, keys, cond, limit=2000):
        for _ in range(limit):
            if cond(self.w):
                return
            self.press(keys)
        raise RuntimeError("policy did not reach its condition")

    def rle(self):
        out = []
        for k in self.keys:
            if out and out[-1][1] == k:
                out[-1][0] += 1
            else:
                out.append([1, k])
        return out


def to_ledge_and_ride(p):
    p.until("R", lambda w: w.x >= 1256)                      # first spike pit
    p.press("RJ")
    p.until("R", lambda w: w.x >= 3200 and w.grounded)
    p.press("RJ")
    p.until("R", lambda w: w.x >= 4616 and w.grounded)        # onto the ledge, next to the platform's start
    p.until("", lambda w: w.signal == "go")                  # wait for the companion
    p.press("RJ")
    p.press("R", 14)
    p.until("", lambda w: w.plats[0]["dir"] < 0)             # ride to the far end


def finish(p):
    p.until("R", lambda w: w.x >= 11440)
    p.until("U", lambda w: w.y <= 622)
    p.press("UL", 20)
    p.until("L", lambda w: w.rescued)


def clean():
    p = Pilot()
    p.press("", 5)
    to_ledge_and_ride(p)
    finish(p)
    return p


def fail_recover():
    p = Pilot()
    p.press("", 5)
    p.until("R", lambda w: w.x >= 1256)
    p.press("RJ")
    p.until("R", lambda w: w.x >= 3200 and w.grounded)
    p.press("RJ")
    p.until("R", lambda w: w.x >= 4616 and w.grounded)
    p.until("", lambda w: w.signal == "wait" and w.plats[0]["px"] >= 6000)
    p.press("RJ")                                            # jump while the companion says wait: into the spikes
    p.until("R", lambda w: w.deaths == 1)
    p.press("", 10)                                          # respawned at the first checkpoint
    p.until("R", lambda w: w.x >= 3200 and w.grounded)
    p.press("RJ")
    p.until("R", lambda w: w.x >= 4616 and w.grounded)
    p.until("", lambda w: w.signal == "wait")
    p.until("", lambda w: w.signal == "go")
    p.press("RJ")
    p.press("R", 14)
    p.until("", lambda w: w.plats[0]["dir"] < 0)
    p.until("R", lambda w: w.cp == [35, 11])
    p.until("L", lambda w: w.deaths == 2)                   # walk back into the pit: respawn at the second checkpoint
    p.press("", 8)
    finish(p)
    return p


def restart_run():
    p = Pilot()
    p.press("", 5)
    p.until("R", lambda w: w.x >= 1256)
    p.press("RJ")
    p.until("R", lambda w: w.cp == [9, 11])
    p.press("R", 30)
    p.press("RX")                                            # voluntary restart at the checkpoint
    p.press("", 3)
    p.press("X")                                             # held X: only the first press counts
    p.press("X", 4)
    p.press("", 2)
    p.until("R", lambda w: w.x >= 3200 and w.grounded)
    p.press("RJ")
    p.until("R", lambda w: w.x >= 4616 and w.grounded)
    p.until("", lambda w: w.signal == "wait")
    p.until("", lambda w: w.signal == "go")
    p.press("RJ")
    p.press("R", 14)
    p.until("", lambda w: w.plats[0]["dir"] < 0)
    finish(p)
    return p


def open_lab():
    p = Pilot(OPEN_LAB)
    p.press("L", 15)                                          # columns outside the map are solid
    p.until("R", lambda w: w.y > 3 * 256)                     # drop through the gap
    p.until("L", lambda w: w.deaths == 1)                     # walk off the bottom of the world
    p.press("", 5)
    return fuzz(5, 1500, OPEN_LAB, p)


def platform_lab():
    p = Pilot(PLATFORM_LAB)
    p.press("", 3)
    p.until("R", lambda w: w.x >= 1000)
    p.until("", lambda w: w.plats[1]["dir"] < 0)
    p.until("", lambda w: w.plats[1]["dir"] > 0)
    p.press("J")
    p.press("R", 16)
    p.until("", lambda w: w.standing == 1 or w.deaths)
    p.until("", lambda w: w.plats[1]["dir"] < 0 or w.deaths)
    p.press("RJ")
    p.until("R", lambda w: w.rescued or w.deaths, 200)
    return fuzz(4, 1800, PLATFORM_LAB, p)


def fuzz(seed, n, level=None, p=None):
    rng = random.Random(seed)
    p = p or Pilot(level)
    choices = ["", "R", "L", "RJ", "LJ", "J", "U", "D", "UR", "UL", "DR", "X", "RJU", "LD"]
    weights = [6, 14, 8, 4, 3, 3, 4, 3, 3, 2, 2, 1, 1, 1]
    while len(p.keys) < n and not p.w.rescued:
        k = rng.choices(choices, weights)[0]
        p.press(k, min(rng.randint(1, 30), n - len(p.keys)))
    return p


LADDER_LAB = [
    "##################",
    "#................#",
    "#..H.........R...#",
    "#..H..######.....#",
    "#..H.......H.....#",
    "#..H.......H.....#",
    "#S.H...K...H.....#",
    "########.###.....#",
    "#.......^........#",
    "##################",
]
PLATFORM_LAB = [
    "####################",
    "#..................#",
    "#..........==......#",
    "#.S.===......|..R..#",
    "#.#####.....###....#",
    "#.......===.....|..#",
    "#^^^^^^^^^^^^^^^^^^#",
    "####################",
]
OPEN_LAB = [
    "....................",
    "..S..........#......",
    "######..######..##..",
    "......#.....#.......",
    "..K...........R.....",
    "####..#############.",
]


def main():
    cases = {"clean": clean(), "fail-recover": fail_recover(), "restart": restart_run(),
             "fuzz-a": fuzz(1, 1500), "fuzz-b": fuzz(2, 2400),
             "ladder-lab": fuzz(3, 1800, LADDER_LAB), "platform-lab": platform_lab(),
             "open-lab": open_lab()}
    for name, p in cases.items():
        doc = {"inputs": p.rle()}
        if p.level:
            doc = {"level": p.level, **doc}
        (HERE / "inputs" / f"{name}.json").write_text(json.dumps(doc) + "\n")
        r = p.w.result()
        print(f"{name:13s} ticks={r['ticks']:5d} rescued={r['rescued']!s:5s} deaths={r['deaths']} "
              f"restarts={r['restarts']} cp={r['checkpoint']} events={len(r['events'])}")


if __name__ == "__main__":
    main()
