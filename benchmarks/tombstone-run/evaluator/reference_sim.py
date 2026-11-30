"""Reference implementation of the Tombstone Run spec (evaluator-only; never shown to candidates).

Integer model, so a correct candidate matches exactly.
CLI (used by the mock candidates):
  reference_sim.py course SEED OUT.json
  reference_sim.py session IN.json OUT_DIR [SAVE.json]
  reference_sim.py ghost SAVE.json OUT_DIR
"""
import json
from pathlib import Path
import sys

M32 = 0xFFFFFFFF
N_OBST, SPEED, JUMP_V, PW = 24, 4, 12, 20
MERGE, MAX_MARKERS, MAX_TICKS = 12, 32, 20000


def xorshift(seed):
    s = seed & M32 or 0x9E3779B9
    while True:
        s ^= (s << 13) & M32
        s ^= s >> 17
        s ^= (s << 5) & M32
        yield s


def course(seed):
    rnd = xorshift(seed)
    pos, obst = 400, []
    for _ in range(N_OBST):
        pos += 260 + next(rnd) % 200
        kind = ("block", "bar", "pit")[next(rnd) % 3]
        w = {"block": 30, "bar": 40}.get(kind) or 60 + 10 * (next(rnd) % 3)
        obst.append({"kind": kind, "x": pos, "w": w})
        pos += w
    return {"seed": seed, "obstacles": obst, "finish": pos + 400}


def expand(rle):
    for n, keys in rle:
        for _ in range(int(n)):
            yield keys


def run_attempt(c, rle, trace=None):
    """Simulate one attempt. Returns dict(outcome, tick, x, y[, cause])."""
    pits = [o for o in c["obstacles"] if o["kind"] == "pit"]
    keys = expand(rle)
    x = y = vy = 0
    grounded, prev = True, ""
    for t in range(1, MAX_TICKS + 1):
        k = next(keys, "")
        if grounded and "J" in k and "J" not in prev:
            vy, grounded = JUMP_V, False
        duck = grounded and "D" in k
        prev = k
        x += SPEED + ("R" in k) - ("L" in k)
        inside = any(p["x"] <= x and x + PW <= p["x"] + p["w"] for p in pits)
        if grounded and inside:
            grounded, vy = False, 0
        if not grounded:
            y0 = y
            y += vy
            vy -= 1
            if y <= 0 and not inside and y0 >= 0:
                y, vy, grounded = 0, 0, True
        h = 20 if duck else 40
        if trace is not None:
            trace.append((t, x, y, int(duck)))
        cause = None
        if y < 0 and (y <= -40 or not inside):
            cause = "pit"
        else:
            for o in c["obstacles"]:
                if o["kind"] == "pit" or not (x < o["x"] + o["w"] and o["x"] < x + PW):
                    continue
                if (o["kind"] == "block" and y < 32) or (o["kind"] == "bar" and y + h > 24):
                    cause = o["kind"]
                    break
        if cause:
            return {"outcome": "death", "tick": t, "x": x, "y": y, "cause": cause}
        if x >= c["finish"]:
            return {"outcome": "finish", "tick": t, "x": x, "y": y}
    return {"outcome": "timeout", "tick": MAX_TICKS, "x": x, "y": y}


def add_marker(markers, d, n):
    for m in markers:
        if m["cause"] == d["cause"] and abs(m["x"] - d["x"]) <= MERGE and abs(m["y"] - d["y"]) <= MERGE:
            m["count"] += 1
            m["last"] = n
            return
    markers.append({"x": d["x"], "y": d["y"], "cause": d["cause"], "count": 1, "first": n, "last": n})
    if len(markers) > MAX_MARKERS:
        victim = min(range(len(markers)), key=lambda i: (markers[i]["count"], markers[i]["last"], i))
        markers.pop(victim)


def better(a, b):
    """Is attempt summary a better route than b?"""
    if b is None:
        return True
    if a["outcome"] == "finish" or b["outcome"] == "finish":
        return a["outcome"] == "finish" and (b["outcome"] != "finish" or a["tick"] < b["tick"])
    return a["x"] > b["x"]


def session(inp, save=None):
    seed = int(inp["seed"])
    if not save or save.get("seed") != seed:
        save = {"seed": seed, "total_attempts": 0, "markers": [], "best": None}
    c = course(seed)
    out = []
    for rle in inp["attempts"]:
        save["total_attempts"] += 1
        n = save["total_attempts"]
        r = {"attempt": n, **run_attempt(c, rle)}
        out.append(r)
        if r["outcome"] == "death":
            add_marker(save["markers"], r, n)
        if better(r, save["best"]):
            save["best"] = {**r, "inputs": rle}
    best = None if save["best"] is None else {k: v for k, v in save["best"].items() if k != "inputs"}
    result = {"seed": seed, "attempts": out, "markers": save["markers"], "best": best,
              "total_attempts": save["total_attempts"]}
    return result, save


def ghost(save):
    c = course(save["seed"])
    rows = []
    r = run_attempt(c, save["best"]["inputs"], rows)
    return {"attempt": save["best"]["attempt"], **r}, rows


def dump(obj):
    return json.dumps(obj, separators=(",", ":")) + "\n"


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "course" and len(argv) == 4:
        Path(argv[3]).parent.mkdir(parents=True, exist_ok=True)
        Path(argv[3]).write_text(dump(course(int(argv[2]))))
    elif cmd == "session" and len(argv) in (4, 5):
        save_path = Path(argv[4]) if len(argv) == 5 else None
        save = json.loads(save_path.read_text()) if save_path and save_path.exists() else None
        result, save = session(json.loads(Path(argv[2]).read_text()), save)
        out = Path(argv[3])
        out.mkdir(parents=True, exist_ok=True)
        (out / "result.json").write_text(dump(result))
        if save_path:
            save_path.parent.mkdir(parents=True, exist_ok=True)
            save_path.write_text(dump(save))
    elif cmd == "ghost" and len(argv) == 4:
        res, rows = ghost(json.loads(Path(argv[2]).read_text()))
        out = Path(argv[3])
        out.mkdir(parents=True, exist_ok=True)
        (out / "result.json").write_text(dump(res))
        (out / "ghost.csv").write_text("tick,x,y,duck\n" + "".join(",".join(map(str, r)) + "\n" for r in rows))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
