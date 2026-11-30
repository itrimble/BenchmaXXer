"""Reference implementation of the Clockwork Rescue tick model (evaluator-only; never shown to candidates).

All arithmetic is integer (1 tile = 256 units), so a correct candidate matches it exactly, tick for tick.
CLI (used by the mock candidates): reference_sim.py replay IN.json OUT_DIR
"""
import json
from pathlib import Path
import sys

T = 256
PW, PH = 192, 224
RUN, GRAV, VMAX, JUMP, CLIMB, PSPEED = 24, 6, 96, -88, 20, 16

LEVEL = [
    "################################################",
    "#..............................................#",
    "#..............................................#",
    "#....................R.......................H.#",
    "#.................##########################.H.#",
    "#............................................H.#",
    "#............................................H.#",
    "#............................................H.#",
    "#............................................H.#",
    "#............................................H.#",
    "#...............C.====........|..............H.#",
    "#..S.....K.....####................K.........H.#",
    "#####^^^###########^^^^^^^^^^^##################",
    "################################################",
]


class World:
    def __init__(self, level=None):
        self.rows = list(level or LEVEL)
        self.h, self.w = len(self.rows), max(len(r) for r in self.rows)
        self.rows = [r.ljust(self.w, ".") for r in self.rows]
        self.plats = []
        for r, row in enumerate(self.rows):
            c = 0
            while c < self.w:
                if row[c] == "=":
                    c0 = c
                    while c < self.w and row[c] == "=":
                        c += 1
                    wd = c - c0
                    stop = row.find("|", c)
                    x1 = (stop - wd + 1) * T if stop >= 0 else c0 * T
                    self.plats.append({"x0": c0 * T, "x1": max(c0 * T, x1), "px": c0 * T, "dir": 1, "top": r * T, "w": wd * T})
                else:
                    c += 1
        start = self.find("S")
        self.cp = start
        self.x, self.y = self.spawn(start)
        self.vx = self.vy = 0
        self.grounded = self.climbing = False
        self.standing = None
        self.prev = ""
        self.signal = "wait"
        self.deaths = self.restarts = 0
        self.rescued, self.rescue_tick, self.t = False, None, 0
        self.events, self.trace = [], []

    def find(self, ch):
        for r, row in enumerate(self.rows):
            if ch in row:
                return [row.index(ch), r]
        raise ValueError(f"level has no {ch!r}")

    @staticmethod
    def spawn(cell):
        return cell[0] * T + 32, cell[1] * T + 32

    def tile(self, c, r):
        if c < 0 or c >= self.w:
            return "#"
        if r < 0 or r >= self.h:
            return "."
        return self.rows[r][c]

    def overlaps(self, x, y, chars):
        for r in range(y // T, (y + PH - 1) // T + 1):
            for c in range(x // T, (x + PW - 1) // T + 1):
                if self.tile(c, r) in chars:
                    return [c, r]
        return None

    def plat_under(self, x, y):
        for i, p in enumerate(self.plats):
            if y + PH == p["top"] and x < p["px"] + p["w"] and p["px"] < x + PW:
                return i
        return None

    def blocked_down(self, x, y):
        return self.overlaps(x, y + 1, "#") is not None or self.plat_under(x, y) is not None

    def respawn(self):
        self.x, self.y = self.spawn(self.cp)
        self.vx = self.vy = 0
        self.grounded = self.climbing = False
        self.standing = None

    def step(self, inp):
        if self.rescued:
            return
        self.t += 1
        t, prev = self.t, self.prev
        self.prev = inp
        # 1. platforms
        dxs = []
        for p in self.plats:
            old = p["px"]
            if p["x1"] == p["x0"]:          # no stop marker (or no room): a static platform
                dxs.append(0)
                continue
            p["px"] += PSPEED * p["dir"]
            if p["dir"] > 0 and p["px"] >= p["x1"]:
                p["px"], p["dir"] = p["x1"], -1
            elif p["dir"] < 0 and p["px"] <= p["x0"]:
                p["px"], p["dir"] = p["x0"], 1
            dxs.append(p["px"] - old)
        carry = dxs[self.standing] if self.standing is not None else 0
        # 2. restart
        if "X" in inp and "X" not in prev:
            self.restarts += 1
            self.respawn()
            self.events.append({"t": t, "type": "restart"})
        else:
            self.move(inp, prev, carry, t)
        # 8. companion signal
        sig = "wait"
        if self.plats:
            p = self.plats[0]
            if p["dir"] > 0 and p["px"] <= p["x0"] + 2 * T:
                sig = "go"
        if sig != self.signal:
            self.signal = sig
            self.events.append({"t": t, "type": "signal", "value": sig})
        self.trace.append((t, self.x, self.y, self.vx, self.vy, int(self.grounded), int(self.climbing)))
        if self.rescued:
            self.rescue_tick = t

    def move(self, inp, prev, carry, t):
        # 3. ladder
        on_ladder = self.tile((self.x + PW // 2) // T, (self.y + PH // 2) // T) == "H"
        if not on_ladder:
            self.climbing = False
        elif "U" in inp or "D" in inp:
            self.climbing = True
        # 4. jump
        if "J" in inp and "J" not in prev and (self.grounded or self.climbing):
            self.vy = JUMP
            self.climbing = False
            self.events.append({"t": t, "type": "jump"})
        # 5. velocity
        self.vx = RUN * (("R" in inp) - ("L" in inp))
        if self.climbing:
            self.vy = -CLIMB if "U" in inp and "D" not in inp else CLIMB if "D" in inp and "U" not in inp else 0
        else:
            self.vy = min(self.vy + GRAV, VMAX)
        # 6. move x then y, one unit at a time
        dx = self.vx + carry
        s = 1 if dx > 0 else -1
        for _ in range(abs(dx)):
            if self.overlaps(self.x + s, self.y, "#"):
                break
            self.x += s
        s = 1 if self.vy > 0 else -1
        for _ in range(abs(self.vy)):
            if self.overlaps(self.x, self.y + s, "#") or (s > 0 and self.plat_under(self.x, self.y) is not None):
                self.vy = 0
                break
            self.y += s
        # 7. support
        self.grounded = self.blocked_down(self.x, self.y)
        self.standing = self.plat_under(self.x, self.y)
        # 8. hazards
        cause = "spikes" if self.overlaps(self.x, self.y, "^") else "fall" if self.y >= self.h * T else None
        if cause:
            self.deaths += 1
            self.events.append({"t": t, "type": "death", "cause": cause, "x": self.x, "y": self.y})
            self.respawn()
            return
        # 9. checkpoint, 10. rescue
        k = self.overlaps(self.x, self.y, "K")
        if k and k != self.cp:
            self.cp = k
            self.events.append({"t": t, "type": "checkpoint", "col": k[0], "row": k[1]})
        if self.overlaps(self.x, self.y, "R"):
            self.rescued = True
            self.events.append({"t": t, "type": "rescue"})

    def result(self):
        return {"ticks": self.t, "rescued": self.rescued, "rescue_tick": self.rescue_tick, "deaths": self.deaths,
                "restarts": self.restarts, "checkpoint": list(self.cp),
                "player": {"x": self.x, "y": self.y, "vx": self.vx, "vy": self.vy, "grounded": self.grounded,
                           "climbing": self.climbing}, "events": self.events}


def expand(inputs):
    for n, keys in inputs:
        for _ in range(int(n)):
            yield "".join(sorted(set(keys) & set("LRUDJX")))


def replay(inp):
    w = World(inp.get("level"))
    for keys in expand(inp["inputs"]):
        if w.rescued:
            break
        w.step(keys)
    return w


def trace_csv(w):
    lines = ["t,x,y,vx,vy,grounded,climbing"] + [",".join(map(str, row)) for row in w.trace]
    return "\n".join(lines) + "\n"


def write(w, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps(w.result(), separators=(",", ":")) + "\n")
    (out / "trace.csv").write_text(trace_csv(w))


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "replay":
        write(replay(json.loads(Path(sys.argv[2]).read_text())), sys.argv[3])
    else:
        sys.exit("usage: reference_sim.py replay IN.json OUT_DIR")
