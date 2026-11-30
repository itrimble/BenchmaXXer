"""Reference model for comfy-golf (evaluator-only).

The flight model is godot-golf's reference_sim.py with the bounce and roll constants made parameters
(conditions), generalised to data-driven holes, plus the starter's putting, swing modes and hole rules and the
extension the task asks for (water, penalty drop, island hole, dry_windy preset, caddie). With default conditions
and the island hole, shot() reproduces godot-golf's reference_sim.shot(); selftest.py checks that.
"""
import math

DT = 1.0 / 120.0
G = 9.81
K = 0.0040
ELEVATION = math.radians(24.0)
DEFAULT = {"roll_decel": 4.0, "bounce_h": 0.35, "bounce_v": 0.25}
GIMME_M = 3.0
MAX_STROKES = 10


def rect(kind, x0, x1, z0, z1):
    return {"kind": kind, "shape": "rect", "x0": x0, "x1": x1, "z0": z0, "z1": z1}


def circle(kind, cx, cz, r):
    return {"kind": kind, "shape": "circle", "cx": cx, "cz": cz, "r": r}


COURSES = {
    "meadow": [
        {"id": "meadow-1", "par": 3, "tee": [0, 0], "pin": [5, 112], "outside": "rough", "drop": None,
         "areas": [rect("tee", -8, 8, -4, 12), circle("green", 2, 110, 14), rect("fairway", -12, 12, 12, 95)]},
        {"id": "meadow-2", "par": 4, "tee": [0, 0], "pin": [-10, 250], "outside": "rough", "drop": None,
         "areas": [rect("tee", -8, 8, -4, 12), circle("green", -8, 248, 16), rect("fairway", -20, 20, 12, 235)]},
    ],
    "isla": [
        {"id": "isla-1", "par": 3, "tee": [0, 0], "pin": [3, 113], "outside": "water", "drop": [0, 70],
         "areas": [rect("tee", -10, 10, -5, 20), circle("green", 0, 110, 15), circle("drop", 0, 70, 4)]},
    ],
}

PRESETS = {
    "calm": ({"speed_mps": 0, "toward_deg": 0}, DEFAULT),
    "breezy": ({"speed_mps": 4, "toward_deg": 270}, DEFAULT),
    "dry_windy": ({"speed_mps": 8, "toward_deg": 120}, {"roll_decel": 3.0, "bounce_h": 0.45, "bounce_v": 0.3}),
}


def surface(hole, x, z):
    for a in hole["areas"]:
        if a["shape"] == "rect" and a["x0"] <= x <= a["x1"] and a["z0"] <= z <= a["z1"]:
            return a["kind"]
        if a["shape"] == "circle" and math.hypot(x - a["cx"], z - a["cz"]) <= a["r"]:
            return a["kind"]
    return hole["outside"]


def _fly(pos, vel, wind):
    x, y, z = pos
    vx, vy, vz = vel
    wx, wz = wind
    while True:
        rx, ry, rz = vx - wx, vy, vz - wz
        s = math.sqrt(rx * rx + ry * ry + rz * rz)
        vx, vy, vz = vx - K * s * rx * DT, vy + (-G - K * s * ry) * DT, vz - K * s * rz * DT
        nx, ny, nz = x + vx * DT, y + vy * DT, z + vz * DT
        if ny <= 0.0:
            f = y / (y - ny) if y != ny else 1.0
            return (x + f * (nx - x), z + f * (nz - z)), (vx, vy, vz)
        x, y, z = nx, ny, nz


def _roll(hole, start, ux, uz, dist):
    """Straight roll; stops at the first 1 cm step that is in water."""
    d, step = 0.0, 0.01
    while d < dist:
        nd = min(dist, d + step)
        if surface(hole, start[0] + ux * nd, start[1] + uz * nd) == "water":
            return nd, True
        d = nd
    return d, False


def shot(hole, lie, power, accuracy, wind, cond):
    lx, lz = lie
    aim = math.atan2(hole["pin"][0] - lx, hole["pin"][1] - lz)
    az = aim + math.radians(6.0 * accuracy)
    if surface(hole, lx, lz) == "green":
        v = 1.0 + 11.0 * power
        dist = v * v / (2.0 * cond["roll_decel"])
        d, wet = _roll(hole, (lx, lz), math.sin(az), math.cos(az), dist)
        rest = (lx + math.sin(az) * d, lz + math.cos(az) * d)
        return {"putt": True, "landing": [lx, lz], "carry_m": 0.0, "lateral_drift_m": 0.0, "roll_m": d,
                "rest": list(rest), "in_water": wet}
    v0 = 22.0 + 30.0 * power
    vel = (v0 * math.cos(ELEVATION) * math.sin(az), v0 * math.sin(ELEVATION), v0 * math.cos(ELEVATION) * math.cos(az))
    th = math.radians(wind.get("toward_deg", 0.0))
    w = (wind.get("speed_mps", 0.0) * math.sin(th), wind.get("speed_mps", 0.0) * math.cos(th))
    landing, v = _fly((lx, 0.0, lz), vel, w)
    carry = math.hypot(landing[0] - lx, landing[1] - lz)
    drift = (landing[0] - lx) * math.cos(aim) + (landing[1] - lz) * -math.sin(aim)
    res = {"putt": False, "landing": list(landing), "carry_m": carry, "lateral_drift_m": drift, "roll_m": 0.0,
           "rest": list(landing), "in_water": False}
    if surface(hole, *landing) == "water":
        res["in_water"] = True
        return res
    v = (v[0] * cond["bounce_h"], -cond["bounce_v"] * v[1], v[2] * cond["bounce_h"])
    second, v = _fly((landing[0], 0.0, landing[1]), v, w)
    if surface(hole, *second) == "water":
        res.update(rest=list(second), in_water=True)
        return res
    hs = math.hypot(v[0], v[2])
    dist = hs * hs / (2.0 * cond["roll_decel"])
    ux, uz = (v[0] / hs, v[2] / hs) if hs > 0 else (0.0, 0.0)
    d, wet = _roll(hole, second, ux, uz, dist)
    res.update(roll_m=d, rest=[second[0] + ux * d, second[1] + uz * d], in_water=wet)
    return res


def three_click(c):
    u = math.fmod(c[1] - c[0], 2.0)
    power = u if u <= 1 else 2 - u
    return power, max(-1.0, min(1.0, (c[2] - c[1] - 0.4) / 0.4))


def true_swing(s):
    y0 = s[0][2]
    peak = 0
    for i, p in enumerate(s):
        if p[2] > s[peak][2]:
            peak = i
    end = len(s) - 1
    for i in range(peak + 1, len(s)):
        if s[i][2] <= y0:
            end = i
            break
    power = max(0.0, min(1.0, (s[peak][2] - y0) / 300.0))
    if s[end][0] - s[peak][0] > 0.6:
        power *= 0.8
    return power, max(-1.0, min(1.0, (s[end][1] - s[peak][1]) / 150.0))


def swing_to_shot(sw):
    if sw["mode"] == "three_click":
        return three_click(sw["clicks"])
    if sw["mode"] == "true_swing":
        return true_swing(sw["samples"])
    return max(0.0, min(1.0, sw["power"])), max(-1.0, min(1.0, sw["accuracy"]))


def get_hole(course, n):
    return COURSES[course][n - 1]


def conditions(inp):
    wind, cond = PRESETS[inp.get("preset", "calm")]
    return inp.get("wind") or wind, cond


def play(inp):
    hole = get_hole(inp["course"], inp["hole"])
    wind, cond = conditions(inp)
    lie, strokes, total, penalties, holed, picked, used = list(hole["tee"]), [], 0, 0, False, False, 0
    for sw in inp.get("swings", []):
        if holed or picked:
            break
        used += 1
        p, a = swing_to_shot(sw)
        r = shot(hole, lie, p, a, wind, cond)
        total += 1
        pen = 1 if r["in_water"] else 0
        penalties += pen
        dist = None if r["in_water"] else math.hypot(r["rest"][0] - hole["pin"][0], r["rest"][1] - hole["pin"][1])
        strokes.append({"stroke": len(strokes) + 1, "lie": list(lie), "mode": sw["mode"], "power": p, "accuracy": a,
                        **r, "penalty_strokes": pen, "distance_to_pin_m": dist})
        if dist is not None and dist <= GIMME_M:
            holed, total = True, total + 1
            break
        if total + penalties >= MAX_STROKES:
            picked = True
            break
        lie = list(hole["drop"] or lie) if r["in_water"] else r["rest"]
    return {"hole": hole["id"], "par": hole["par"], "strokes": strokes, "penalties": penalties,
            "score": total + penalties, "holed": holed, "picked_up": picked, "finished": holed or picked,
            "ignored_swings": len(inp.get("swings", [])) - used}


ACCURACIES = [round(-1 + 0.1 * i, 1) for i in range(21)]


def caddie_eval(inp, power, accuracy=0.0):
    hole = get_hole(inp["course"], inp["hole"])
    wind, cond = conditions(inp)
    r = shot(hole, inp["lie"], power, accuracy, wind, cond)
    d = None if r["in_water"] else math.hypot(r["rest"][0] - hole["pin"][0], r["rest"][1] - hole["pin"][1])
    return d, r


def caddie(inp):
    """Power 0.00..1.00 x accuracy -1.0..1.0 in 0.1 steps; dry rest closest to the pin; ties: lower power, then
    smaller |accuracy|, then the negative one. No dry outcome: power and accuracy null."""
    best = None
    for i in range(101):
        for a in sorted(ACCURACIES, key=lambda v: (abs(v), v)):
            d, r = caddie_eval(inp, i / 100, a)
            if d is not None and (best is None or d < best[2] - 1e-12):
                best = (i / 100, a, d, r["rest"])
    if best is None:
        return {"power": None, "accuracy": None, "expected_rest": None, "expected_distance_m": None}
    return {"power": best[0], "accuracy": best[1], "expected_rest": best[3], "expected_distance_m": best[2]}
