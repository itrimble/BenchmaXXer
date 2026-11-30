"""Reference implementation of the cpp-pinball table (evaluator-only; never shown to candidates).

Follows task.md. Where the task leaves the method open (how to stop tunnelling), this uses substeps of at most
0.5 cm with closest-point contact. Pinball is chaotic, so the scorer never compares long trajectories with this
file: it uses it only for short scenarios whose outcome (number of bumper hits, ramp, drain) is robust, and the
mock candidates use it to play whole games. CLI: reference.py scenario|game IN.json OUT_DIR | replay FILE OUT_DIR
"""
import json
import math
import os
import sys
import time

DT = 1.0 / 240.0
R = 1.25
VMAX = 720.0
G_GAME = (0.0, -120.0)
SEGMENTS = [((0, 20), (0, 100)), ((0, 100), (50, 100)), ((50, 100), (50, 20)),      # walls
            ((0, 20), (14, 12)), ((50, 20), (36, 12)),                               # inlanes
            ((8, 30), (8, 55)), ((42, 30), (42, 55))]                                # rails
BUMPERS = [(15.0, 70.0), (35.0, 70.0), (25.0, 82.0)]
BUMPER_R, BUMPER_KICK = 3.0, 150.0
REST = 0.6
PIVOTS = {"left": (14.0, 12.0), "right": (36.0, 12.0)}
FLIP_LEN, FLIP_MIN, FLIP_MAX, FLIP_W = 8.0, math.radians(-25), math.radians(25), 30.0
GATE_Y, GATE_X0, GATE_X1 = 40.0, 22.0, 28.0
RAMP_STEPS, RAMP_EXIT, RAMP_VEL = 120, (4.0, 60.0), (0.0, -100.0)
SERVE_POS, SERVE_GAP, SERVES = (25.0, 95.0), 120, 3
COMBO_WINDOW, COMBO_MAX = 480, 5
BASE = {"bumper0": 100, "bumper1": 100, "bumper2": 100, "ramp": 500}
SUBSTEP = 1000.0


def flipper_segment(side, theta):
    px, py = PIVOTS[side]
    dx = math.cos(theta) if side == "left" else -math.cos(theta)
    return (px, py), (px + FLIP_LEN * dx, py + FLIP_LEN * math.sin(theta))


def closest(p, a, b):
    ax, ay = a
    bx, by = b
    vx, vy = bx - ax, by - ay
    t = ((p[0] - ax) * vx + (p[1] - ay) * vy) / (vx * vx + vy * vy)
    t = max(0.0, min(1.0, t))
    return ax + t * vx, ay + t * vy


def clamp(v):
    s = math.hypot(*v)
    return [v[0] * VMAX / s, v[1] * VMAX / s] if s > VMAX else v


class Ball:
    def __init__(self, idx, pos, vel):
        self.idx, self.p, self.v = idx, list(pos), list(vel)
        self.state, self.ramp_left = "in_play", 0


class Table:
    def __init__(self, gravity=G_GAME):
        self.g = gravity
        self.theta = {"left": FLIP_MIN, "right": FLIP_MIN}
        self.omega = {"left": 0.0, "right": 0.0}
        self.held = {"left": False, "right": False}
        self.balls, self.events = [], []
        self.combo, self.last_event, self.score, self.max_combo = 0, None, 0, 0
        self.ramps = 0

    def add_ball(self, pos, vel):
        b = Ball(len(self.balls), pos, vel)
        self.balls.append(b)
        return b

    def event(self, step, ball, kind):
        if self.last_event is not None and step - self.last_event <= COMBO_WINDOW:
            self.combo = min(self.combo + 1, COMBO_MAX)
        else:
            self.combo = 1
        self.last_event = step
        pts = BASE[kind] * self.combo
        self.score += pts
        self.max_combo = max(self.max_combo, self.combo)
        self.events.append((step, ball.idx, kind, BASE[kind], self.combo, pts))
        if kind == "ramp":
            self.ramps += 1

    def move_flippers(self):
        for side in ("left", "right"):
            target = FLIP_MAX if self.held[side] else FLIP_MIN
            old = self.theta[side]
            delta = max(-FLIP_W * DT, min(FLIP_W * DT, target - old))
            self.theta[side] = old + delta
            rate = delta / DT
            self.omega[side] = rate if side == "left" else -rate   # counter-clockwise positive

    def collide(self, b, step):
        p, v = b.p, b.v
        for a, c in SEGMENTS:
            self._segment(p, v, a, c, (0.0, 0.0), None)
        for side in ("left", "right"):
            a, c = flipper_segment(side, self.theta[side])
            self._segment(p, v, a, c, PIVOTS[side], self.omega[side])
        for k, (cx, cy) in enumerate(BUMPERS):
            dx, dy = p[0] - cx, p[1] - cy
            d = math.hypot(dx, dy)
            if d < BUMPER_R + R:
                nx, ny = (dx / d, dy / d) if d > 1e-9 else (0.0, 1.0)
                p[0], p[1] = cx + nx * (BUMPER_R + R), cy + ny * (BUMPER_R + R)
                vn = v[0] * nx + v[1] * ny
                if vn < 0:
                    out = -vn + BUMPER_KICK
                    v[0], v[1] = v[0] - vn * nx + out * nx, v[1] - vn * ny + out * ny
                    self.event(step, b, f"bumper{k}")
        v[:] = clamp(v)

    @staticmethod
    def _segment(p, v, a, c, pivot, omega):
        q = closest(p, a, c)
        dx, dy = p[0] - q[0], p[1] - q[1]
        d = math.hypot(dx, dy)
        if d >= R:
            return
        if d > 1e-9:
            nx, ny = dx / d, dy / d
        else:
            sx, sy = c[0] - a[0], c[1] - a[1]
            L = math.hypot(sx, sy)
            nx, ny = -sy / L, sx / L
        p[0], p[1] = q[0] + nx * R, q[1] + ny * R
        sv = (0.0, 0.0) if omega is None else (-omega * (q[1] - pivot[1]), omega * (q[0] - pivot[0]))
        rx, ry = v[0] - sv[0], v[1] - sv[1]
        vn = rx * nx + ry * ny
        if vn < 0:
            rx, ry = rx - (1 + REST) * vn * nx, ry - (1 + REST) * vn * ny
            v[0], v[1] = sv[0] + rx, sv[1] + ry

    def step(self, step):
        self.move_flippers()
        for b in self.balls:
            if b.state == "ramp":
                b.ramp_left -= 1
                if b.ramp_left > 0:
                    continue
                b.state, b.p, b.v = "in_play", list(RAMP_EXIT), list(RAMP_VEL)
            if b.state != "in_play":
                continue
            x0, y0 = b.p
            b.v = clamp([b.v[0] + self.g[0] * DT, b.v[1] + self.g[1] * DT])
            n = max(1, math.ceil(math.hypot(*b.v) * DT / SUBSTEP))
            for _ in range(n):
                b.p[0] += b.v[0] * DT / n
                b.p[1] += b.v[1] * DT / n
                self.collide(b, step)
            x1, y1 = b.p
            if y0 < GATE_Y <= y1:
                xc = x0 + (x1 - x0) * (GATE_Y - y0) / (y1 - y0)
                if GATE_X0 <= xc <= GATE_X1:
                    self.event(step, b, "ramp")
                    b.state, b.ramp_left = "ramp", RAMP_STEPS
                    continue
            if y1 < 0:
                b.state = "drained"


def fmt(x):
    return f"{x:.4f}"


def events_csv(t):
    return "step,ball,kind,base,combo,points\n" + "".join(f"{s},{b},{k},{base},{c},{p}\n" for s, b, k, base, c, p in t.events)


def apply_inputs(t, by_step, step):
    for side, down in by_step.get(step, []):
        t.held[side] = down


def group_inputs(inputs):
    by = {}
    for e in inputs:
        by.setdefault(int(e["step"]), []).append((e["side"], bool(e["down"])))
    return by


def scenario(inp):
    t = Table(tuple(inp.get("gravity", G_GAME)))
    for b in inp["balls"]:
        t.add_ball(b["pos"], b["vel"])
    by = group_inputs(inp.get("inputs", []))
    rows = ["step,ball,x,y,vx,vy,state\n"]
    def snap(s):
        rows.extend(f"{s},{b.idx},{fmt(b.p[0])},{fmt(b.p[1])},{fmt(b.v[0])},{fmt(b.v[1])},{b.state}\n" for b in t.balls)
    snap(0)
    for s in range(1, int(inp["steps"]) + 1):
        apply_inputs(t, by, s)
        t.step(s)
        snap(s)
    res = {"score": t.score, "events": len(t.events), "drained": sum(b.state == "drained" for b in t.balls)}
    return t, "".join(rows), res


class Lcg:
    """64-bit LCG (Knuth MMIX constants); u() in [0, 1). The task lets candidates pick their own PRNG."""
    def __init__(self, seed):
        self.s = (seed * 6364136223846793005 + 1442695040888963407) & (2 ** 64 - 1)

    def u(self):
        self.s = (self.s * 6364136223846793005 + 1442695040888963407) & (2 ** 64 - 1)
        return (self.s >> 11) / float(1 << 53)


def game(inp):
    seed, steps = int(inp["seed"]), int(inp["steps"])
    inputs = sorted(({"step": int(e["step"]), "side": e["side"], "down": bool(e["down"])} for e in inp.get("inputs", [])),
                    key=lambda e: e["step"])
    t, rng = Table(G_GAME), Lcg(seed)
    serves, empty_since, extra_given = 0, None, 0

    def serve():
        t.add_ball(SERVE_POS, (-120.0 + 240.0 * rng.u(), 0.0))

    serve()
    serves = 1
    by = group_inputs(inputs)
    durations, s, game_over = [], 0, False
    for s in range(1, steps + 1):
        start = time.perf_counter()
        apply_inputs(t, by, s)
        if empty_since is not None and s - empty_since >= SERVE_GAP and serves < SERVES:
            serve()
            serves += 1
            empty_since = None
        t.step(s)
        while t.ramps // 3 > extra_given:
            extra_given += 1
            if sum(b.state != "drained" for b in t.balls) < 3:
                serve_extra = (-120.0 + 240.0 * rng.u(), 0.0)
                t.add_ball(SERVE_POS, serve_extra)
        active = sum(b.state != "drained" for b in t.balls)
        if active == 0 and empty_since is None:
            empty_since = s
        durations.append(time.perf_counter() - start)
        if active == 0 and serves >= SERVES:
            game_over = True
            break
    res = {"seed": seed, "steps_run": s, "score": t.score, "serves_used": serves,
           "balls_drained": sum(b.state == "drained" for b in t.balls), "game_over": game_over,
           "max_combo": t.max_combo}
    perf = {"mean_step_us": 1e6 * sum(durations) / max(1, len(durations)), "max_step_us": 1e6 * max(durations or [0])}
    return t, res, {"seed": seed, "steps": steps, "inputs": inputs}, perf


def write(out, name, text):
    with open(os.path.join(out, name), "w") as f:
        f.write(text)


def main(argv):
    cmd, src, out = argv[1], argv[2], argv[3]
    os.makedirs(out, exist_ok=True)
    inp = json.load(open(src))
    if cmd == "scenario":
        t, traj, res = scenario(inp)
        write(out, "trajectory.csv", traj)
        write(out, "events.csv", events_csv(t))
        write(out, "result.json", json.dumps(res, sort_keys=True))
    elif cmd in ("game", "replay"):
        t, res, replay, perf = game(inp)
        write(out, "result.json", json.dumps(res, sort_keys=True))
        write(out, "events.csv", events_csv(t))
        write(out, "replay.json", json.dumps(replay, sort_keys=True))
        write(out, "perf.json", json.dumps(perf))
    else:
        sys.exit("usage: reference.py scenario|game|replay IN.json OUT_DIR")


if __name__ == "__main__":
    main(sys.argv)
