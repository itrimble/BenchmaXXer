"""Reference implementation of the Godot golf task's shot model (evaluator-only; never shown to candidates).

It follows task.md literally. Where the text leaves a choice (which velocity a bounce applies to, how a roll that
reaches water is cut), the choice is the simplest reading, and the scorer's tolerance (1.5% or 0.5 m) covers the
alternatives a careful implementation could defensibly make.
"""
import math

DT = 1.0 / 120.0
G = 9.81
K = 0.0040
ELEVATION = math.radians(24.0)
PIN = (3.0, 113.0)          # (x, z)
TEE = (0.0, 0.0, 0.0)
DROP = (0.0, 0.0, 70.0)
ROLL_DECEL = 4.0
BOUNCE_H, BOUNCE_V = 0.35, 0.25


def area(x, z):
    if -10.0 <= x <= 10.0 and -5.0 <= z <= 20.0:
        return "tee"
    if math.hypot(x, z - 110.0) <= 15.0:
        return "green"
    if math.hypot(x, z - 70.0) <= 4.0:
        return "drop"
    return "water"


def _fly(pos, vel, wind, rows, attempt, t):
    """Integrate until the first step with y <= 0. Returns the interpolated contact point, velocity, time."""
    x, y, z = pos
    vx, vy, vz = vel
    wx, wz = wind
    while True:
        rx, ry, rz = vx - wx, vy, vz - wz
        speed = math.sqrt(rx * rx + ry * ry + rz * rz)
        ax, ay, az = -K * speed * rx, -G - K * speed * ry, -K * speed * rz
        vx, vy, vz = vx + ax * DT, vy + ay * DT, vz + az * DT       # semi-implicit Euler: velocity first
        nx, ny, nz = x + vx * DT, y + vy * DT, z + vz * DT
        t += DT
        if ny <= 0.0:
            f = y / (y - ny) if y != ny else 1.0
            cx, cz = x + f * (nx - x), z + f * (nz - z)
            rows.append((attempt, round(t, 6), cx, 0.0, cz))
            return (cx, 0.0, cz), (vx, vy, vz), t
        x, y, z = nx, ny, nz
        rows.append((attempt, round(t, 6), x, y, z))


def shot(lie, power, accuracy, wind_speed, toward_deg, attempt=1, rows=None):
    rows = [] if rows is None else rows
    lx, _, lz = lie
    phi = math.atan2(PIN[0] - lx, PIN[1] - lz)                     # aim, clockwise from +z towards +x
    az = phi + math.radians(6.0 * accuracy)
    v0 = 22.0 + 30.0 * power
    vel = (v0 * math.cos(ELEVATION) * math.sin(az), v0 * math.sin(ELEVATION), v0 * math.cos(ELEVATION) * math.cos(az))
    th = math.radians(toward_deg)
    wind = (-wind_speed * math.sin(th), wind_speed * math.cos(th))
    rows.append((attempt, 0.0, lx, 0.0, lz))
    landing, v, t = _fly(lie, vel, wind, rows, attempt, 0.0)
    carry = math.hypot(landing[0] - lx, landing[2] - lz)
    rx, rz = math.cos(phi), -math.sin(phi)                         # right-hand normal of the aim line
    drift = (landing[0] - lx) * rx + (landing[2] - lz) * rz
    res = {"landing": landing, "carry_m": carry, "lateral_drift_m": drift, "bounces": 0, "roll_m": 0.0,
           "rest": landing, "in_water": False}
    if area(landing[0], landing[2]) == "water":
        res["in_water"] = True
        return res
    # one bounce, then fly to the second contact
    v = (v[0] * BOUNCE_H, -BOUNCE_V * v[1], v[2] * BOUNCE_H)
    second, v, t = _fly(landing, v, wind, rows, attempt, t)
    res["bounces"] = 1
    if area(second[0], second[2]) == "water":
        res.update(rest=second, in_water=True)
        return res
    # roll in a straight line, decelerating; stop at water if it gets there first
    hs = math.hypot(v[0], v[2])
    dist = hs * hs / (2.0 * ROLL_DECEL)
    ux, uz = (v[0] / hs, v[2] / hs) if hs > 0 else (0.0, 0.0)
    step, d = 0.01, 0.0
    while d < dist:
        nd = min(dist, d + step)
        if area(second[0] + ux * nd, second[2] + uz * nd) == "water":
            res["in_water"] = True
            d = nd
            break
        d = nd
    rest = (second[0] + ux * d, 0.0, second[2] + uz * d)
    res.update(roll_m=d, rest=rest)
    return res


def challenge(inp):
    wind = inp.get("wind") or {}
    speed, toward = float(wind.get("speed_mps", 0.0)), float(wind.get("toward_deg", 0.0))
    attempts, lie, penalties = [], TEE, 0
    for i, s in enumerate(inp["shots"][:3], start=1):
        r = shot(lie, float(s["power"]), float(s["accuracy"]), speed, toward, attempt=i)
        pen = 1 if r["in_water"] else 0
        penalties += pen
        dist = None if r["in_water"] else math.hypot(r["rest"][0] - PIN[0], r["rest"][2] - PIN[1])
        attempts.append({"attempt": i, "lie": list(lie), **r, "penalty_strokes": pen, "distance_to_pin_m": dist})
        lie = DROP if r["in_water"] else TEE
    dists = [a["distance_to_pin_m"] for a in attempts if a["distance_to_pin_m"] is not None]
    return {"seed": inp.get("seed"), "attempts": attempts, "total_strokes": len(attempts) + penalties,
            "best_distance_m": min(dists) if dists else None, "challenge_over": len(attempts) == 3,
            "ignored_shots": max(0, len(inp["shots"]) - 3)}


if __name__ == "__main__":
    for p in (0.3, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 1.0):
        for w in ((0, 0), (8, 90), (8, 270), (6, 180)):
            r = shot(TEE, p, 0.0, *w)
            print(f"p={p:.2f} wind={w} carry={r['carry_m']:.1f} drift={r['lateral_drift_m']:+.2f} "
                  f"rest_z={r['rest'][2]:.1f} roll={r['roll_m']:.1f} water={r['in_water']}")
