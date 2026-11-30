"""Reference for the Daily Dungeon spec (evaluator-only; never shown to candidates).

Exact parts: daily seed (FNV-1a), movement and torch rules, field of view. The generator here is ONE valid
generator (the candidate designs their own); `validate` checks the properties task.md demands of any generator.
CLI (used by the mock candidates):
  reference_sim.py gen SEED OUT.json | daily YYYY-MM-DD OUT.json | fov IN.json OUT.json | replay IN.json OUT.json
"""
from collections import deque
import json
from pathlib import Path
import sys

W, H = 48, 32
M32 = 0xFFFFFFFF
DIRS = {"U": (0, -1), "D": (0, 1), "L": (-1, 0), "R": (1, 0)}


def fnv1a(text):
    h = 0x811C9DC5
    for b in text.encode("utf-8"):
        h = ((h ^ b) * 0x01000193) & M32
    return h


def xorshift(seed):
    s = seed & M32 or 0x9E3779B9
    while True:
        s ^= (s << 13) & M32
        s ^= s >> 17
        s ^= (s << 5) & M32
        yield s


# ---------------------------------------------------------------- generator (one valid design)
def generate(seed):
    rnd = xorshift(seed)
    r = lambda n: next(rnd) % n  # noqa: E731
    while True:
        g = [["#"] * W for _ in range(H)]
        rooms = []
        for _ in range(11 + r(6)):
            w, h = 4 + r(8), 3 + r(5)
            x, y = 1 + r(W - w - 2), 1 + r(H - h - 2)
            rooms.append((x, y, w, h))
            for yy in range(y, y + h):
                for xx in range(x, x + w):
                    g[yy][xx] = "."
        rooms.sort(key=lambda q: q[0] + q[2] / 2)
        centre = lambda q: (q[0] + q[2] // 2, q[1] + q[3] // 2)  # noqa: E731
        links = [(i, i + 1) for i in range(len(rooms) - 1)] + [(0, len(rooms) - 1), (r(len(rooms)), r(len(rooms)))]
        for i, j in links:
            (x0, y0), (x1, y1) = centre(rooms[i]), centre(rooms[j])
            hfirst = r(2)
            for xx in range(min(x0, x1), max(x0, x1) + 1):
                g[y0 if hfirst else y1][xx] = "."
            for yy in range(min(y0, y1), max(y0, y1) + 1):
                g[yy][x1 if hfirst else x0] = "."
        cells = lambda q: [(xx, yy) for yy in range(q[1], q[1] + q[3]) for xx in range(q[0], q[0] + q[2])]  # noqa: E731
        sx, sy = centre(rooms[0])
        ex, ey = centre(rooms[-1])
        g[sy][sx], g[ey][ex] = "S", "E"
        middle = rooms[1:-1]
        for ch, n in (("r", 3), ("o", 2 + r(4))):
            for _ in range(n):
                q = middle[r(len(middle))]
                free = [c for c in cells(q) if g[c[1]][c[0]] == "."]
                if free:
                    c = free[r(len(free))]
                    g[c[1]][c[0]] = ch
        tiles = ["".join(row) for row in g]
        if all(validate({"width": W, "height": H, "tiles": tiles}, quick=True).values()):
            return {"seed": seed, "width": W, "height": H, "tiles": tiles}


# ---------------------------------------------------------------- properties every generator must meet
def find(tiles, ch):
    return [(x, y) for y, row in enumerate(tiles) for x, c in enumerate(row) if c == ch]


def bfs(tiles, start):
    dist = {start: 0}
    q = deque([start])
    while q:
        x, y = q.popleft()
        for dx, dy in DIRS.values():
            n = (x + dx, y + dy)
            if 0 <= n[1] < len(tiles) and 0 <= n[0] < len(tiles[0]) and tiles[n[1]][n[0]] != "#" and n not in dist:
                dist[n] = dist[(x, y)] + 1
                q.append(n)
    return dist


def disjoint_routes(tiles, s, e, need=2):
    """Number (capped at need) of S-E paths sharing no cell but S and E: max-flow with split cells."""
    def node(c, side):
        return (c, side)
    flow = {}

    def cap(u, v):
        (cu, su), (cv, sv) = u, v
        if cu == cv and su == 0 and sv == 1:
            base = need if cu in (s, e) else 1
        elif su == 1 and sv == 0 and abs(cu[0] - cv[0]) + abs(cu[1] - cv[1]) == 1:
            base = need
        else:
            base = 0
        return base - flow.get((u, v), 0) + flow.get((v, u), 0)

    def neigh(u):
        c, side = u
        out = [node(c, 1 - side)]
        for dx, dy in DIRS.values():
            n = (c[0] + dx, c[1] + dy)
            if 0 <= n[1] < len(tiles) and 0 <= n[0] < len(tiles[0]) and tiles[n[1]][n[0]] != "#":
                out.append(node(n, 1 - side))
        return out

    total, src, dst = 0, node(s, 0), node(e, 1)
    while total < need:
        prev = {src: None}
        q = deque([src])
        while q and dst not in prev:
            u = q.popleft()
            for v in neigh(u):
                if v not in prev and cap(u, v) > 0:
                    prev[v] = u
                    q.append(v)
        if dst not in prev:
            break
        v = dst
        while prev[v] is not None:
            u = prev[v]
            back = flow.get((v, u), 0)
            if back:
                flow[(v, u)] = back - 1
            else:
                flow[(u, v)] = flow.get((u, v), 0) + 1
            v = u
        total += 1
    return total


def tour_length(tiles):
    """Shortest walk S -> all three runes (any order) -> E, or None."""
    from itertools import permutations
    s, e, runes = find(tiles, "S")[0], find(tiles, "E")[0], find(tiles, "r")
    d = {p: bfs(tiles, p) for p in [s, *runes]}
    best = None
    for order in permutations(runes):
        pts = [s, *order, e]
        try:
            length = sum(d[a][b] for a, b in zip(pts, pts[1:]))
        except KeyError:
            continue
        best = length if best is None else min(best, length)
    return best


def validate(m, quick=False):
    t = m.get("tiles") if isinstance(m, dict) else None
    ok = {"shape": isinstance(t, list) and len(t) == H and all(isinstance(r, str) and len(r) == W for r in t)}
    if not ok["shape"]:
        return {**ok, "charset": False, "border": False, "counts": False, "reachable": False,
                "two_routes": False, "path_length": False, "floor_fraction": False}
    ok["charset"] = all(set(r) <= set("#.SEro") for r in t)
    ok["border"] = all(c == "#" for c in t[0] + t[-1]) and all(r[0] == "#" and r[-1] == "#" for r in t)
    n = {ch: sum(r.count(ch) for r in t) for ch in "SEro"}
    ok["counts"] = n["S"] == 1 and n["E"] == 1 and n["r"] == 3 and 2 <= n["o"] <= 6
    if not ok["counts"]:
        return {**ok, "reachable": False, "two_routes": False, "path_length": False, "floor_fraction": False}
    floor = sum(c != "#" for r in t[1:-1] for c in r[1:-1])
    ok["floor_fraction"] = 0.35 <= floor / ((W - 2) * (H - 2)) <= 0.65
    if quick and not ok["floor_fraction"]:
        return {**ok, "reachable": False}
    s, e = find(t, "S")[0], find(t, "E")[0]
    dist = bfs(t, s)
    ok["reachable"] = all(c in dist for ch in "Ero" for c in find(t, ch))
    ok["path_length"] = ok["reachable"] and dist[e] >= 30
    ok["two_routes"] = ok["reachable"] and (not quick or ok["path_length"]) and disjoint_routes(t, s, e) >= 2
    return ok


# ---------------------------------------------------------------- exact rules
def line(x0, y0, x1, y1):
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err, pts = dx + dy, []
    while True:
        pts.append((x0, y0))
        if x0 == x1 and y0 == y1:
            return pts
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def fov(tiles, px, py, radius):
    vis = []
    for y in range(max(0, py - radius), min(len(tiles), py + radius + 1)):
        for x in range(max(0, px - radius), min(len(tiles[0]), px + radius + 1)):
            if (x - px) ** 2 + (y - py) ** 2 <= radius * radius and all(tiles[cy][cx] != "#" for cx, cy in line(px, py, x, y)[1:-1]):
                vis.append([x, y])
    return vis


def replay(tiles, moves):
    t = [list(r) for r in tiles]
    (x, y), = find(tiles, "S")
    turns = bumps = runes = refill = ignored = 0
    escaped = False
    radius = lambda: max(2, 8 - (turns - refill) // 25)  # noqa: E731
    explored = {tuple(c) for c in fov(tiles, x, y, radius())}
    for ch in moves:
        if escaped or ch not in DIRS:
            ignored += 1
            continue
        nx, ny = x + DIRS[ch][0], y + DIRS[ch][1]
        if t[ny][nx] == "#":
            bumps += 1
            continue
        x, y, turns = nx, ny, turns + 1
        if t[y][x] == "r":
            runes, t[y][x] = runes + 1, "."
        elif t[y][x] == "o":
            refill, t[y][x] = turns, "."
        elif t[y][x] == "E" and runes == 3:
            escaped = True
        explored |= {tuple(c) for c in fov(tiles, x, y, radius())}
    return {"turns": turns, "bumps": bumps, "runes": runes, "escaped": escaped, "ignored": ignored, "pos": [x, y],
            "radius": radius(), "visible": len(fov(tiles, x, y, radius())), "explored": len(explored)}


def dump(obj):
    return json.dumps(obj, separators=(",", ":")) + "\n"


def main(argv):
    cmd, a1, out = (argv[1:4] + [None] * 3)[:3]
    if cmd == "gen":
        res = generate(int(a1))
    elif cmd == "daily":
        res = generate(fnv1a(a1))
        res["date"] = a1
    elif cmd == "fov":
        q = json.loads(Path(a1).read_text())
        res = {"visible": fov(q["tiles"], q["x"], q["y"], q["radius"])}
    elif cmd == "replay":
        q = json.loads(Path(a1).read_text())
        tiles = q["tiles"] if "tiles" in q else generate(int(q["seed"]))["tiles"]
        res = replay(tiles, q["moves"])
    else:
        sys.exit(__doc__)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(dump(res))


if __name__ == "__main__":
    main(sys.argv)
