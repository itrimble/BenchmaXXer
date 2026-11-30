"""Mock godot-golf candidate (runner self-test only, not a Godot project): the task's shot model in Python.

Usage: golf_sim.py shots|replay IN.json OUT_DIR [--flip-wind]
--flip-wind reverses the wind (the "bad" mock: the crosswind drift sign is wrong).
"""
import json
import math
import os
import sys

DT, G, K = 1.0 / 120.0, 9.81, 0.0040
ELEV = math.radians(24.0)
PIN, TEE, DROP = (3.0, 113.0), (0.0, 0.0, 0.0), (0.0, 0.0, 70.0)


def area(x, z):
    if -10.0 <= x <= 10.0 and -5.0 <= z <= 20.0:
        return "tee"
    if math.hypot(x, z - 110.0) <= 15.0:
        return "green"
    if math.hypot(x, z - 70.0) <= 4.0:
        return "drop"
    return "water"


def fly(pos, vel, wind, rows, n, t):
    x, y, z = pos
    vx, vy, vz = vel
    while True:
        rx, ry, rz = vx - wind[0], vy, vz - wind[1]
        s = math.sqrt(rx * rx + ry * ry + rz * rz)
        vx, vy, vz = vx - K * s * rx * DT, vy + (-G - K * s * ry) * DT, vz - K * s * rz * DT
        nx, ny, nz = x + vx * DT, y + vy * DT, z + vz * DT
        t += DT
        if ny <= 0.0:
            f = y / (y - ny) if y != ny else 1.0
            cx, cz = x + f * (nx - x), z + f * (nz - z)
            rows.append((n, t, cx, 0.0, cz))
            return (cx, 0.0, cz), (vx, vy, vz), t
        x, y, z = nx, ny, nz
        rows.append((n, t, x, y, z))


def shot(lie, p, a, speed, toward, n, rows):
    lx, _, lz = lie
    aim = math.atan2(PIN[0] - lx, PIN[1] - lz)
    az = aim + math.radians(6.0 * a)
    v0 = 22.0 + 30.0 * p
    vel = (v0 * math.cos(ELEV) * math.sin(az), v0 * math.sin(ELEV), v0 * math.cos(ELEV) * math.cos(az))
    th = math.radians(toward)
    wind = (speed * math.sin(th), speed * math.cos(th))
    rows.append((n, 0.0, lx, 0.0, lz))
    land, v, t = fly(lie, vel, wind, rows, n, 0.0)
    out = {"landing": list(land), "carry_m": math.hypot(land[0] - lx, land[2] - lz),
           "lateral_drift_m": (land[0] - lx) * math.cos(aim) - (land[2] - lz) * math.sin(aim),
           "bounces": 0, "roll_m": 0.0, "rest": list(land), "in_water": False}
    if area(land[0], land[2]) == "water":
        out["in_water"] = True
        return out
    second, v, t = fly(land, (v[0] * 0.35, -0.25 * v[1], v[2] * 0.35), wind, rows, n, t)
    out["bounces"] = 1
    if area(second[0], second[2]) == "water":
        out.update(rest=list(second), in_water=True)
        return out
    hs = math.hypot(v[0], v[2])
    dist = hs * hs / 8.0
    ux, uz = (v[0] / hs, v[2] / hs) if hs else (0.0, 0.0)
    d = 0.0
    while d < dist:
        d = min(dist, d + 0.01)
        if area(second[0] + ux * d, second[2] + uz * d) == "water":
            out["in_water"] = True
            break
    out.update(roll_m=d, rest=[second[0] + ux * d, 0.0, second[2] + uz * d])
    rows.append((n, t, out["rest"][0], 0.0, out["rest"][2]))
    return out


def challenge(inp, flip):
    w = inp.get("wind") or {}
    speed, toward = float(w.get("speed_mps", 0)), float(w.get("toward_deg", 0)) + (180.0 if flip else 0.0)
    rows, attempts, lie, pens = [], [], TEE, 0
    for i, s in enumerate(inp["shots"][:3], start=1):
        r = shot(lie, float(s["power"]), float(s["accuracy"]), speed, toward, i, rows)
        pen = 1 if r["in_water"] else 0
        pens += pen
        dist = None if r["in_water"] else math.hypot(r["rest"][0] - PIN[0], r["rest"][2] - PIN[1])
        attempts.append({"attempt": i, "lie": list(lie), "power": s["power"], "accuracy": s["accuracy"], **r,
                         "penalty_strokes": pen, "distance_to_pin_m": dist})
        lie = DROP if r["in_water"] else TEE
    dists = [a["distance_to_pin_m"] for a in attempts if a["distance_to_pin_m"] is not None]
    return {"seed": inp.get("seed"), "attempts": attempts, "total_strokes": len(attempts) + pens,
            "best_distance_m": min(dists) if dists else None, "challenge_over": len(attempts) == 3,
            "ignored_shots": max(0, len(inp["shots"]) - 3)}, rows


def main():
    mode, src, out = sys.argv[1:4]
    if mode not in ("shots", "replay"):
        sys.exit(f"unknown mode {mode}")
    result, rows = challenge(json.load(open(src)), "--flip-wind" in sys.argv)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "result.json"), "w") as f:
        json.dump(result, f, indent=1, sort_keys=True)
    with open(os.path.join(out, "trajectory.csv"), "w") as f:
        f.write("attempt,t,x,y,z\n")
        f.writelines(f"{n},{t:.6f},{x:.4f},{y:.4f},{z:.4f}\n" for n, t, x, y, z in rows)


if __name__ == "__main__":
    main()
