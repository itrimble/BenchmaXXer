"""Reference for the Last Shift core tier (evaluator-only; never shown to candidates).

Implements task.md sections "Grid", "Walkability", "District generator" (property checks only: the candidate's
generator is free), "Simulation", "Saves and migration" literally. Where the text leaves room, the choice is noted.
"""
import copy
import json
import math
import re
from collections import deque

LEGEND = set("#.SETVDLGF~^")
OPAQUE = set("#F")          # plus closed doors
DOORS = set("DL")
RANGE = {"normal": 7, "emergency": 4, "dark": 2}
CONSEQ = {None: {"clinic": "waiting", "transit": "waiting"},
          "clinic": {"clinic": "air_restored", "transit": "crew_walking"},
          "transit": {"clinic": "rationing", "transit": "crew_aboard"}}
DIRS = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}
BATTERY_MAX = 180
SLOT = re.compile(r"^[a-z0-9_-]{1,16}$")


class GridError(ValueError):
    pass


def fnv1a32(text):
    h = 0x811C9DC5
    for b in text.encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return f"{h:08x}"


def signature(grid):
    return fnv1a32("\n".join(grid))


def validate_grid(grid):
    if not isinstance(grid, list) or not grid or not all(isinstance(r, str) and r for r in grid):
        raise GridError("grid must be a non-empty list of non-empty strings")
    w = len(grid[0])
    if any(len(r) != w for r in grid):
        raise GridError("grid is not rectangular")
    bad = {c for r in grid for c in r} - LEGEND
    if bad:
        raise GridError(f"unknown tiles {sorted(bad)}")
    s = sum(r.count("S") for r in grid)
    e = sum(r.count("E") for r in grid)
    if s != 1 or e != 1:
        raise GridError("need exactly one S and one E")


def find(grid, ch):
    return [(x, y) for y, r in enumerate(grid) for x, c in enumerate(r) if c == ch]


def tile(grid, x, y):
    if 0 <= y < len(grid) and 0 <= x < len(grid[0]):
        return grid[y][x]
    return "#"


def bfs(grid, start, passable):
    seen = {start: 0}
    q = deque([start])
    while q:
        x, y = q.popleft()
        for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
            n = (x + dx, y + dy)
            if n not in seen and passable(*n):
                seen[n] = seen[(x, y)] + 1
                q.append(n)
    return seen


def walkcheck(grid):
    validate_grid(grid)
    start = find(grid, "S")[0]
    terms = set(find(grid, "T"))

    def base(x, y):
        return tile(grid, x, y) in set(".SETVD~")

    r = bfs(grid, start, base)
    if terms & set(r):
        r = bfs(grid, start, lambda x, y: base(x, y) or tile(grid, x, y) == "L")
    exit_ok = find(grid, "E")[0] in r
    reach = len(terms & set(r))
    return {"valid": True, "walkable": exit_ok and reach == len(terms), "exit_reachable": exit_ok,
            "terminals_total": len(terms), "terminals_reachable": reach}


def district_problems(d, seed):
    """Property checks on a candidate district (the generator itself is free)."""
    p = []
    g = d.get("grid")
    try:
        validate_grid(g)
    except GridError as e:
        return [f"invalid grid: {e}"]
    h, w = len(g), len(g[0])
    if d.get("seed") != seed:
        p.append("seed field mismatch")
    if d.get("width") != w or d.get("height") != h:
        p.append("width/height fields do not match grid")
    if not (20 <= w <= 48 and 12 <= h <= 32):
        p.append(f"size {w}x{h} out of range")
    if any(c != "#" for c in g[0] + g[-1]) or any(r[0] != "#" or r[-1] != "#" for r in g):
        p.append("border not all wall")
    if "^" in "".join(g):
        p.append("generated districts may not contain ^")
    flat = "".join(g)
    if flat.count("T") < 2 or flat.count("D") < 2 or flat.count("L") < 1 or (flat.count("G") + flat.count("F")) < 1:
        p.append("missing required tiles (>=2 T, >=2 D, >=1 L, >=1 G or F)")
    if sum(c != "#" for c in flat) < 0.30 * w * h:
        p.append("open area below 30%")
    (sx, sy), (ex, ey) = find(g, "S")[0], find(g, "E")[0]
    if abs(sx - ex) + abs(sy - ey) < (w + h) / 3:
        p.append("S and E too close")
    if not walkcheck(g)["walkable"]:
        p.append("not walkable")
    return p


# ---------------------------------------------------------------- simulation

def los_clear(grid, doors_open, x0, y0, x1, y1):
    """Bresenham from (x0,y0) to (x1,y1), exactly as task.md prints it; endpoints never block."""
    dx, sx = abs(x1 - x0), (1 if x0 < x1 else -1)
    dy, sy = -abs(y1 - y0), (1 if y0 < y1 else -1)
    err = dx + dy
    x, y = x0, y0
    while True:
        if x == x1 and y == y1:
            return True
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x += sx
        if e2 <= dx:
            err += dx
            y += sy
        if (x, y) == (x1, y1):
            return True
        t = tile(grid, x, y)
        if t in OPAQUE or (t in DOORS and f"{x},{y}" not in doors_open):
            return False


def door_key_sort(keys):
    return sorted(keys, key=lambda k: (int(k.split(",")[1]), int(k.split(",")[0])))


class Sim:
    def __init__(self, level):
        self.grid = level["grid"]
        validate_grid(self.grid)
        self.level = level
        self.drone_ids = [d["id"] for d in level.get("drones", [])]
        self.drone_pos = {d["id"]: (d["x"], d["y"]) for d in level.get("drones", [])}
        sx, sy = find(self.grid, "S")[0]
        self.s = {"format": "last-shift-save", "version": 2, "level_rev": level.get("rev", 1), "time_s": 0,
                  "player": [sx, sy], "bolts": 3, "air_tank": True, "breaker": "closed", "battery": BATTERY_MAX,
                  "water": "low", "doors_open": [], "choice": None,
                  "flags": {"terminal_used": False, "reached_exit": False},
                  "drones": {i: {"state": "idle", "timer": 0, "distractions": 0} for i in self.drone_ids},
                  "detections": 0}
        self.slots = {}

    # helpers
    def light(self):
        if self.s["breaker"] == "closed":
            return "normal"
        return "emergency" if self.s["battery"] > 0 else "dark"

    def passable(self, x, y, s=None):
        s = s or self.s
        t = tile(self.grid, x, y)
        if t in ".SETV":
            return True
        if t in DOORS:
            return f"{x},{y}" in s["doors_open"]
        if t == "~":
            return s["water"] == "low"
        if t == "^":
            return s["water"] == "high"
        return False

    def objective(self):
        f = self.s["flags"]
        if not f["terminal_used"]:
            return "reach_terminal"
        if self.s["choice"] is None:
            return "decide_tank"
        if not f["reached_exit"]:
            return "reach_exit"
        return "complete"

    def advance(self, secs):
        for _ in range(secs):
            if self.s["breaker"] == "open":
                self.s["battery"] = max(0, self.s["battery"] - 2)
            else:
                self.s["battery"] = min(BATTERY_MAX, self.s["battery"] + 1)
            for d in self.s["drones"].values():
                if d["state"] in ("distracted", "alert"):
                    d["timer"] -= 1
                    if d["timer"] <= 0:
                        d["state"], d["timer"] = "idle", 0
            self.s["time_s"] += 1

    def detect(self):
        rng = RANGE[self.light()]
        px, py = self.s["player"]
        for i in self.drone_ids:
            d = self.s["drones"][i]
            if d["state"] == "distracted":
                continue
            x, y = self.drone_pos[i]
            if (x - px) ** 2 + (y - py) ** 2 <= rng * rng and los_clear(self.grid, self.s["doors_open"], x, y, px, py):
                if d["state"] != "alert":
                    self.s["detections"] += 1
                d["state"], d["timer"] = "alert", 8

    def fixups(self, s):
        """After any load: the door under the player opens; an impassable position moves the player to S."""
        x, y = s["player"]
        if tile(self.grid, x, y) in DOORS and f"{x},{y}" not in s["doors_open"]:
            s["doors_open"] = door_key_sort(s["doors_open"] + [f"{x},{y}"])
        if not self.passable(x, y, s):
            s["player"] = list(find(self.grid, "S")[0])
        s["flags"]["reached_exit"] = s["flags"]["reached_exit"] or tile(self.grid, *s["player"]) == "E"
        return s

    # events
    def apply(self, ev):
        """Return (accepted, reason, duration)."""
        do = ev.get("do") if isinstance(ev, dict) else None
        s, (px, py) = self.s, self.s["player"]
        if do == "move":
            if ev.get("dir") not in DIRS:
                return False, "bad_event", 0
            dx, dy = DIRS[ev["dir"]]
            if not self.passable(px + dx, py + dy):
                return False, "blocked", 0
            s["player"] = [px + dx, py + dy]
            return True, None, 1
        if do == "goto":
            tgt = (ev.get("x"), ev.get("y"))
            dist = bfs(self.grid, (px, py), self.passable)
            if tgt not in dist:
                return False, "unreachable", 0
            s["player"] = list(tgt)
            return True, None, dist[tgt]
        if do == "wait":
            n = ev.get("s")
            if not isinstance(n, int) or isinstance(n, bool) or n < 0:
                return False, "bad_event", 0
            return True, None, n
        if do == "breaker":
            want = ev.get("state")
            if want not in ("open", "closed"):
                return False, "bad_event", 0
            if tile(self.grid, px, py) != "T":
                return False, "not_at_terminal", 0
            if s["breaker"] == want:
                return False, "no_change", 0
            s["breaker"] = want
            s["flags"]["terminal_used"] = True
            return True, None, 1
        if do == "door":
            x, y = ev.get("x"), ev.get("y")
            if not isinstance(x, int) or not isinstance(y, int) or tile(self.grid, x, y) not in DOORS:
                return False, "not_a_door", 0
            if abs(x - px) + abs(y - py) > 1:
                return False, "too_far", 0
            key = f"{x},{y}"
            if tile(self.grid, x, y) == "L" and not s["flags"]["terminal_used"]:
                return False, "locked", 0
            if self.light() != "normal":
                return False, "no_power", 0
            is_open = key in s["doors_open"]
            if is_open and (x, y) == (px, py):
                return False, "occupied", 0
            if not is_open and s["water"] == "high" and any(
                    tile(self.grid, x + a, y + b) == "~" for a, b in DIRS.values()):
                return False, "pressure", 0
            s["doors_open"] = door_key_sort([k for k in s["doors_open"] if k != key] + ([] if is_open else [key]))
            return True, None, 1
        if do == "valve":
            if tile(self.grid, px, py) != "V":
                return False, "not_at_valve", 0
            s["water"] = "high" if s["water"] == "low" else "low"
            return True, None, 1
        if do == "bolt":
            x, y = ev.get("x"), ev.get("y")
            if not isinstance(x, int) or not isinstance(y, int):
                return False, "bad_event", 0
            if s["bolts"] <= 0:
                return False, "no_bolts", 0
            if (x - px) ** 2 + (y - py) ** 2 > 64:
                return False, "too_far", 0
            s["bolts"] -= 1
            for i in self.drone_ids:
                dxp, dyp = self.drone_pos[i]
                if (dxp - x) ** 2 + (dyp - y) ** 2 <= 36:
                    d = s["drones"][i]
                    d["distractions"] += 1
                    d["state"], d["timer"] = "distracted", (5 if d["distractions"] <= 2 else 2)
            return True, None, 1
        if do == "choose":
            to = ev.get("to")
            if to not in ("clinic", "transit"):
                return False, "bad_event", 0
            if s["choice"] is not None:
                return False, "already_decided", 0
            s["choice"], s["air_tank"] = to, False
            return True, None, 1
        if do == "save":
            slot = ev.get("slot")
            if not isinstance(slot, str) or not SLOT.match(slot):
                return False, "bad_slot", 0
            self.slots[slot] = copy.deepcopy(s)
            return True, None, 0
        if do == "load":
            slot = ev.get("slot")
            if slot not in self.slots:
                return False, "no_such_slot", 0
            self.s = self.fixups(copy.deepcopy(self.slots[slot]))
            return True, None, 0
        if do == "load_inline":
            try:
                self.s = migrate(ev.get("save"), self.level)
            except SaveError:
                return False, "bad_save", 0
            return True, None, 0
        return False, "unknown_event", 0

    def step(self, i, ev):
        acc, reason, dur = self.apply(ev)
        if acc:
            self.advance(dur)
            if tile(self.grid, *self.s["player"]) == "E":
                self.s["flags"]["reached_exit"] = True
        self.detect()
        s = self.s
        return {"i": i, "do": ev.get("do") if isinstance(ev, dict) else None, "accepted": acc, "reason": reason,
                "time_s": s["time_s"], "player": list(s["player"]), "light": self.light(), "battery": s["battery"],
                "water": s["water"], "doors_open": list(s["doors_open"]), "bolts": s["bolts"], "choice": s["choice"],
                "consequences": dict(CONSEQ[s["choice"]]), "objective": self.objective(),
                "drones": {k: s["drones"][k]["state"] for k in self.drone_ids}, "detections": s["detections"]}


def simulate(inp):
    sim = Sim(inp["level"])
    steps = [sim.step(i, ev) for i, ev in enumerate(inp.get("events", []))]
    return {"steps": steps, "final": sim.s, "saves": sim.slots}


# ---------------------------------------------------------------- saves

class SaveError(ValueError):
    pass


class FutureVersion(SaveError):
    pass


V2_TYPES = {"format": str, "version": int, "level_rev": int, "time_s": int, "player": list, "bolts": int,
            "air_tank": bool, "breaker": str, "battery": int, "water": str, "doors_open": list, "flags": dict,
            "drones": dict, "detections": int}


def _offset(save_rev, level):
    rev = level.get("rev", 1)
    if save_rev == rev:
        return (0, 0)
    m = (level.get("remap") or {}).get(str(save_rev))
    if not (isinstance(m, list) and len(m) == 2 and all(isinstance(v, int) for v in m)):
        raise SaveError("no remap for level_rev")
    return (m[0], m[1])


def _isint(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _doors(cells, off, grid):
    out = set()
    for x, y in cells:
        x, y = x + off[0], y + off[1]
        if tile(grid, x, y) in DOORS:
            out.add(f"{x},{y}")
    return door_key_sort(out)


def migrate(save, level):
    """v1 or v2 save -> normalised v2 save for `level`. Raises FutureVersion (version > 2) or SaveError."""
    grid = level["grid"]
    validate_grid(grid)
    if not isinstance(save, dict) or not _isint(save.get("version")):
        raise SaveError("no version")
    ver = save["version"]
    if ver > 2:
        raise FutureVersion(f"version {ver} is newer than this build")
    if ver not in (1, 2):
        raise SaveError("unknown version")
    sim = Sim(level)
    s = sim.s                                   # defaults for everything the save does not carry
    if not _isint(save.get("level_rev")):
        raise SaveError("bad level_rev")
    off = _offset(save["level_rev"], level)
    if ver == 2:
        for k, t in V2_TYPES.items():
            v = save.get(k)
            if not isinstance(v, t) or (t is int and not _isint(v)):
                raise SaveError(f"bad field {k}")
        if save["format"] != "last-shift-save" or "choice" not in save or save["choice"] not in (None, "clinic", "transit"):
            raise SaveError("bad format or choice")
        if save["breaker"] not in ("open", "closed") or save["water"] not in ("low", "high"):
            raise SaveError("bad enum")
        if not (0 <= save["battery"] <= BATTERY_MAX) or len(save["player"]) != 2 or not all(_isint(v) for v in save["player"]):
            raise SaveError("bad battery or player")
        cells = []
        for k in save["doors_open"]:
            if not (isinstance(k, str) and re.match(r"^\d+,\d+$", k)):
                raise SaveError("bad door key")
            cells.append(tuple(map(int, k.split(","))))
        for i in sim.drone_ids:
            d = save["drones"].get(i)
            if d is None:
                continue
            if not (isinstance(d, dict) and d.get("state") in ("idle", "distracted", "alert")
                    and _isint(d.get("timer")) and _isint(d.get("distractions"))):
                raise SaveError("bad drone")
            s["drones"][i] = {"state": d["state"], "timer": d["timer"], "distractions": d["distractions"]}
        f = save["flags"]
        if not all(isinstance(f.get(k), bool) for k in ("terminal_used", "reached_exit")):
            raise SaveError("bad flags")
        for k in ("time_s", "bolts", "air_tank", "breaker", "battery", "water", "choice", "detections"):
            s[k] = save[k]
        s["flags"] = {"terminal_used": f["terminal_used"], "reached_exit": f["reached_exit"]}
        pos = save["player"]
    else:
        need = {"t": int, "pos": list, "bolts": int, "tank": str, "lights": str, "doors_open": list, "flooded": bool}
        for k, t in need.items():
            v = save.get(k)
            if not isinstance(v, t) or (t is int and not _isint(v)):
                raise SaveError(f"bad v1 field {k}")
        if save["tank"] not in ("held", "clinic", "transit") or save["lights"] not in ("on", "emergency", "dark"):
            raise SaveError("bad v1 enum")
        if len(save["pos"]) != 2 or not all(_isint(v) for v in save["pos"]):
            raise SaveError("bad pos")
        cells = []
        for d in save["doors_open"]:
            if not (isinstance(d, list) and len(d) == 2 and all(_isint(v) for v in d)):
                raise SaveError("bad door")
            cells.append((d[0], d[1]))
        s["time_s"], s["bolts"] = save["t"], save["bolts"]
        s["air_tank"] = save["tank"] == "held"
        s["choice"] = None if save["tank"] == "held" else save["tank"]
        s["breaker"], s["battery"] = {"on": ("closed", 180), "emergency": ("open", 90), "dark": ("open", 0)}[save["lights"]]
        s["water"] = "high" if save["flooded"] else "low"
        tu = save.get("terminal_used", False)
        s["flags"] = {"terminal_used": tu if isinstance(tu, bool) else False, "reached_exit": False}
        pos = save["pos"]
    s["player"] = [pos[0] + off[0], pos[1] + off[1]]
    s["doors_open"] = _doors(cells, off, grid)
    s["level_rev"] = level.get("rev", 1)
    return sim.fixups(s)


if __name__ == "__main__":
    import sys
    print(json.dumps(walkcheck(json.load(open(sys.argv[1]))["grid"]), indent=1))
