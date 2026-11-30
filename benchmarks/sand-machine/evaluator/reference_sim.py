"""Reference implementation of the Sand Machine cell rules (evaluator-only; never shown to candidates).

Exact integer model. CLI (used by the mock candidates): reference_sim.py run IN.json OUT_DIR
"""
import json
from pathlib import Path
import sys

PARTICLE = {"s": "sand", "w": "water"}
PLACE = {"wall": "#", "filter": "f", "pump": "P", "sand": "s", "water": "w"}


class Machine:
    def __init__(self, c):
        self.g = [list(r) for r in c["grid"]]
        self.h, self.w = len(self.g), len(self.g[0])
        self.dir = {}                      # water flow direction per cell, +1 unless it has turned around
        self.feeders = [dict(f, done=0) for f in c.get("feeders", [])]
        self.actions = sorted(enumerate(c.get("actions", [])), key=lambda p: (p[1]["t"], p[0]))
        zero = lambda: {"initial": 0, "emitted": 0, "placed": 0, "in_grid": 0, "bin": 0, "drained": 0, "erased": 0}  # noqa: E731
        self.n = {"sand": zero(), "water": zero()}
        for row in self.g:
            for ch in row:
                if ch in PARTICLE:
                    self.n[PARTICLE[ch]]["initial"] += 1
        self.t = self.ignored = self.pumped = 0

    def cell(self, x, y):
        return self.g[y][x] if 0 <= x < self.w and 0 <= y < self.h else "#"

    def tick(self):
        self.t += 1
        t = self.t
        while self.actions and self.actions[0][1]["t"] == t:
            self.act(self.actions.pop(0)[1])
        while self.actions and self.actions[0][1]["t"] < t:
            self.actions.pop(0)
        for f in self.feeders:
            if (t - 1) % f["every"] == 0 and f["done"] < f["count"] and self.cell(f["x"], f["y"]) == ".":
                m = f["material"] if f["material"] != "mix" else ("sand" if f["done"] % 2 == 0 else "water")
                self.g[f["y"]][f["x"]] = m[0]
                self.n[m]["emitted"] += 1
                f["done"] += 1
        d = 1 if t % 2 else -1
        moved = set()
        for y in range(self.h - 1, -1, -1):
            xs = range(self.w) if d == 1 else range(self.w - 1, -1, -1)
            for x in xs:
                ch = self.g[y][x]
                if ch in PARTICLE and (x, y) not in moved:
                    self.move(x, y, ch, d, moved)
        for y in range(self.h):
            for x in range(self.w):
                if self.g[y][x] == "P" and self.cell(x, y + 1) == "w":
                    ty = y - 1
                    while self.cell(x, ty) == "P":
                        ty -= 1
                    if ty >= 0 and self.cell(x, ty) == ".":
                        self.g[y + 1][x], self.g[ty][x] = ".", "w"
                        self.dir[(x, ty)] = self.dir.pop((x, y + 1), 1)
                        self.pumped += 1

    def act(self, a):
        x, y, tool = a.get("x"), a.get("y"), a.get("tool")
        if not (isinstance(x, int) and isinstance(y, int) and 0 <= x < self.w and 0 <= y < self.h):
            self.ignored += 1
            return
        here = self.g[y][x]
        if tool == "erase" and here not in ".BX":
            self.dir.pop((x, y), None)
            if here in PARTICLE:
                self.n[PARTICLE[here]]["erased"] += 1
            self.g[y][x] = "."
        elif tool in PLACE and here == ".":
            self.g[y][x] = PLACE[tool]
            if tool in ("sand", "water"):
                self.n[tool]["placed"] += 1
        else:
            self.ignored += 1

    def move(self, x, y, ch, d, moved):
        m = PARTICLE[ch]
        if ch == "s":
            options = [(x, y + 1), (x + d, y + 1), (x - d, y + 1)]
        else:
            d = self.dir.pop((x, y), 1)
            options = [(x, y + 1), (x + d, y + 1), (x - d, y + 1), (x + d, y), (x - d, y)]
        for i, (nx, ny) in enumerate(options):
            tgt = self.cell(nx, ny)
            if ch == "w" and i == 0 and tgt == "f":
                nx, ny = x, y + 2
                tgt = self.cell(nx, ny)
                if tgt not in ".BX":
                    continue
            if tgt in "BX":
                self.n[m]["bin" if tgt == "B" else "drained"] += 1
                self.g[y][x] = "."
                return
            if tgt == "." or (ch == "s" and tgt == "w"):
                self.g[y][x], self.g[ny][nx] = tgt, ch
                moved.add((nx, ny))
                if tgt == "w":                                   # displaced water keeps its direction
                    moved.add((x, y))
                    self.dir[(x, y)] = self.dir.pop((nx, ny), 1)
                if ch == "w":
                    self.dir[(nx, ny)] = -d if nx == x - d else d
                return
        if ch == "w":
            self.dir[(x, y)] = d

    def result(self, snaps):
        for m in self.n.values():
            m["in_grid"] = 0
        for row in self.g:
            for ch in row:
                if ch in PARTICLE:
                    self.n[PARTICLE[ch]]["in_grid"] += 1
        return {"ticks": self.t, "grid": ["".join(r) for r in self.g], "counts": self.n, "ignored_actions": self.ignored,
                "pumped": self.pumped, "snapshots": snaps}


def run(c):
    m = Machine(c)
    want = set(c.get("snapshots", []))
    snaps = {}
    for _ in range(int(c["ticks"])):
        m.tick()
        if m.t in want:
            snaps[str(m.t)] = ["".join(r) for r in m.g]
    return m.result(snaps)


def write(res, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps(res, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "run":
        write(run(json.loads(Path(sys.argv[2]).read_text())), sys.argv[3])
    else:
        sys.exit("usage: reference_sim.py run IN.json OUT_DIR")
