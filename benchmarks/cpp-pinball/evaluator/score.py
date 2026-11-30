#!/usr/bin/env python3
"""Hidden scorer for benchmarks/cpp-pinball (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
Copies WORKSPACE, runs bench/run.sh build/test/scenario/game/replay inside the sandbox image (sandbox.py) and
scores the scripted 80 of 100 points. Pinball is chaotic, so long trajectories are never compared with
reference.py: tunnelling is checked geometrically on the candidate's own trajectories, bumper/ramp outcomes of
short scenarios against the reference, scores by recomputing them from events.csv, and games by self-consistency
and byte-identical replays. Clarity of the playable result (10) and evidence (10) are manual.
"""
import argparse
import json
import math
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference as ref  # noqa: E402
import sandbox as sb  # noqa: E402

INPUTS = HERE / "inputs"
TUNNEL = sorted(p.stem for p in INPUTS.glob("t_*.json"))
GAMES = ["game_idle", "game_flippy"]
STATIC = ref.SEGMENTS + [ref.flipper_segment(s, ref.FLIP_MIN) for s in ("left", "right")]
MANUAL = {"clarity_of_playable_result": 10, "evidence": 10}


def parse_traj(text):
    """{ball: [(step, x, y, state)]} or None if malformed."""
    if text is None:
        return None
    lines = text.strip().splitlines()
    if not lines or lines[0].replace(" ", "") != "step,ball,x,y,vx,vy,state":
        return None
    by = {}
    try:
        for line in lines[1:]:
            s, b, x, y, _vx, _vy, st = line.split(",")
            by.setdefault(int(b), []).append((int(s), float(x), float(y), st.strip()))
    except ValueError:
        return None
    for pts in by.values():
        pts.sort()
    return by


def parse_events(text):
    if text is None:
        return None
    lines = text.strip().splitlines()
    if not lines or lines[0].replace(" ", "") != "step,ball,kind,base,combo,points":
        return None
    out = []
    try:
        for line in lines[1:]:
            s, b, k, base, c, p = line.split(",")
            out.append((int(s), int(b), k.strip(), int(base), int(c), int(p)))
    except ValueError:
        return None
    return out


def _cross(p, q, a, b):
    d = lambda o, x, y: (x[0] - o[0]) * (y[1] - o[1]) - (x[1] - o[1]) * (y[0] - o[0])
    return d(p, q, a) * d(p, q, b) < 0 and d(a, b, p) * d(a, b, q) < 0


def _trim(a, b, m=1.5):
    L = math.dist(a, b)
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    return (a[0] + ux * m, a[1] + uy * m), (b[0] - ux * m, b[1] - uy * m)


def tunnel_check(traj):
    """(violations, path length, drained count) over in-play moves of every ball."""
    viol, path, drained = [], 0.0, 0
    for b, pts in traj.items():
        drained += pts[-1][3] == "drained"
        for (s0, x0, y0, st0), (s1, x1, y1, st1) in zip(pts, pts[1:]):
            if st0 != "in_play" or st1 != "in_play":
                continue
            path += math.dist((x0, y0), (x1, y1))
            for a, c in STATIC:
                a2, c2 = _trim(a, c)
                if _cross((x0, y0), (x1, y1), a2, c2):
                    viol.append(f"ball {b} step {s1} crossed {a}-{tuple(round(v, 2) for v in c)}")
            if x1 < ref.R - 0.3 or x1 > 50 - ref.R + 0.3 or y1 > 100 - ref.R + 0.3:
                viol.append(f"ball {b} step {s1} outside the walls at ({x1:.2f},{y1:.2f})")
    return viol, path, drained


def recompute(events):
    """True if every event's base, combo and points follow the rules."""
    combo, last = 0, None
    for s, _b, k, base, c, p in events:
        if k not in ref.BASE or base != ref.BASE[k]:
            return False
        combo = min(combo + 1, ref.COMBO_MAX) if last is not None and s - last <= ref.COMBO_WINDOW else 1
        last = s
        if c != combo or p != base * combo:
            return False
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace")
    ap.add_argument("--out")
    sb.add_args(ap)
    a = ap.parse_args()
    err = sb.configure(a)
    if err:
        report = sb.fail_closed_report("cpp-pinball", err, 80, MANUAL)
        print(json.dumps(report, indent=2))
        if a.out:
            Path(a.out).write_text(json.dumps(report, indent=2) + "\n")
        sys.exit(2)
    report = {"benchmark": "cpp-pinball", "checks": {}, "points": {}, "manual": MANUAL}
    with tempfile.TemporaryDirectory(prefix="pinball-score-") as tmp:
        ws = sb.copy_workspace(a.workspace, tmp)
        root = ws / ".bench-out"
        code, log = sb.run(ws, ["build"], a.timeout * 2, no_display=True)
        build_ok = code == 0
        report["checks"]["build"] = {"pass": build_ok, "log": log[-800:]}
        code, log = sb.run(ws, ["test"], a.timeout * 2, no_display=True)
        test_ok = code == 0
        report["checks"]["test"] = {"pass": test_ok, "log": log[-800:]}

        consistency = []   # (name, ok) for every events.csv seen

        def scenario(name):
            inp = INPUTS / f"{name}.json"
            out = root / name
            code, log = sb.run(ws, ["scenario", str(inp), str(out)], a.timeout, inp=inp, no_display=True)
            traj = parse_traj(sb.try_read(ws, out / "trajectory.csv"))
            ev = parse_events(sb.try_read(ws, out / "events.csv"))
            try:
                res = json.loads(sb.try_read(ws, out / "result.json") or "null")
            except ValueError:
                res = None
            if ev is not None and isinstance(res, dict):
                consistency.append((name, recompute(ev) and res.get("score") == sum(e[5] for e in ev)))
            else:
                consistency.append((name, False))
            want_t, want_traj, want_res = ref.scenario(json.loads(inp.read_text()))
            return traj, ev, res, want_t, want_traj, want_res, code, log

        checks = {}
        t_pass = 0
        for name in TUNNEL:
            traj, ev, res, _wt, wtraj, wres, code, log = scenario(name)
            if traj is None:
                checks[name] = {"pass": False, "why": f"exit {code}: trajectory.csv missing or malformed", "log": log[-300:]}
                continue
            viol, path, drained = tunnel_check(traj)
            _, wpath, wdrained = tunnel_check(parse_traj(wtraj))
            ok = not viol and drained == wdrained and path >= 0.5 * wpath
            t_pass += ok
            checks[name] = {"pass": ok, "violations": viol[:3], "path_cm": round(path), "ref_path_cm": round(wpath),
                            "drained": drained, "ref_drained": wdrained}

        # single bumper hit
        _, ev, res, *_ = scenario("bumper_single")
        bumps = [e for e in (ev or []) if e[2].startswith("bumper")]
        single_ok = len(bumps) == 1 and bumps[0][2] == "bumper2" and isinstance(res, dict) and res.get("drained") == 1
        checks["bumper_single"] = {"pass": single_ok, "bumper_events": len(bumps)}
        # multiball: three balls, three bumpers, the same step
        _, ev, res, *_ = scenario("multiball")
        bumps = [e for e in (ev or []) if e[2].startswith("bumper")]
        multi_ok = (len(bumps) == 3 and sorted((e[1], e[2]) for e in bumps) == [(0, "bumper0"), (1, "bumper1"), (2, "bumper2")]
                    and max(e[0] for e in bumps) - min(e[0] for e in bumps) <= 1)
        checks["multiball"] = {"pass": multi_ok, "bumper_events": [(e[0], e[1], e[2]) for e in bumps][:6]}
        # two balls hit the same bumper in the same step: two events, not one
        _, ev, res, *_ = scenario("multiball_same")
        bumps = [e for e in (ev or []) if e[2].startswith("bumper")]
        same_ok = (sorted((e[1], e[2]) for e in bumps) == [(0, "bumper0"), (1, "bumper0")]
                   and abs(bumps[0][0] - bumps[1][0]) <= 1)
        checks["multiball_same_bumper"] = {"pass": same_ok, "bumper_events": [(e[0], e[1], e[2]) for e in bumps][:6]}
        # rally between two bumpers: count within 10% of the reference, no repeated hit within 3 steps
        _, ev, res, wt, *_ = scenario("pingpong")
        bumps = [e for e in (ev or []) if e[2].startswith("bumper")]
        want_n = sum(1 for e in wt.events if e[2].startswith("bumper"))
        repeats = [(x[0], y[0]) for x, y in zip(bumps, bumps[1:]) if x[1] == y[1] and x[2] == y[2] and y[0] - x[0] <= 3]
        rally_ok = abs(len(bumps) - want_n) <= max(1, 0.1 * want_n) and not repeats and ev is not None
        checks["pingpong"] = {"pass": rally_ok, "bumper_events": len(bumps), "reference": want_n, "repeats": repeats[:3]}
        # ramp: one event, out of play, back at the exit 120 steps later
        traj, ev, res, *_ = scenario("ramp")
        ramps = [e for e in (ev or []) if e[2] == "ramp"]
        ramp_ok = False
        if len(ramps) == 1 and traj and 0 in traj:
            k = ramps[0][0]
            rows = {s: (x, y, st) for s, x, y, st in traj[0]}
            mid, back = rows.get(k + 60), rows.get(k + 120)
            ramp_ok = bool(mid and mid[2] == "ramp" and back and back[2] == "in_play" and
                           math.dist(back[:2], ref.RAMP_EXIT) <= 1.5)
        checks["ramp"] = {"pass": ramp_ok, "ramp_events": len(ramps)}
        # flipper saves
        saves = {}
        for name in ("save_left", "save_right"):
            traj, *_ = scenario(name)
            top = max((y for s, x, y, st in (traj or {}).get(0, [])), default=None)
            saves[name] = top is not None and top >= 40
        checks["flipper_saves"] = saves

        # games: determinism, replay, consistency
        det = rep = 0
        games = {}
        for name in GAMES:
            inp = INPUTS / f"{name}.json"
            outs = [root / f"{name}-{i}" for i in (0, 1)]
            for o in outs:
                sb.run(ws, ["game", str(inp), str(o)], a.timeout, inp=inp, no_display=True)
            sb.run(ws, ["replay", str(outs[0] / "replay.json"), str(root / f"{name}-replay")], a.timeout, no_display=True)
            files = {}
            for tag, o in (("first", outs[0]), ("second", outs[1]), ("replay", root / f"{name}-replay")):
                files[tag] = tuple(sb.try_read(ws, o / f, True) for f in ("result.json", "events.csv"))
            ok_first = None not in files["first"]
            d = ok_first and files["first"] == files["second"]
            r = ok_first and files["first"] == files["replay"]
            det, rep = det + d, rep + r
            try:
                res = json.loads(files["first"][0]) if ok_first else None
            except ValueError:
                res = None
            ev = parse_events(files["first"][1].decode("utf-8", "replace")) if ok_first else None
            cons = ev is not None and isinstance(res, dict) and recompute(ev) and res.get("score") == sum(e[5] for e in ev)
            consistency.append((name, cons))
            rules = isinstance(res, dict) and res.get("serves_used", 9) <= 3 and (not res.get("game_over") or res.get("serves_used") == 3)
            games[name] = {"deterministic": d, "replay_identical": r, "score_consistent": cons, "rules_sane": rules,
                           "result": res}
        checks["games"] = games
        cons_ok = sum(ok for _, ok in consistency)
        checks["score_consistency"] = [n for n, ok in consistency if not ok]
        report["checks"]["scenarios"] = checks

        report["points"] = {
            "no_tunnelling (25)": round(25 * t_pass / len(TUNNEL), 1),
            "bumper_single (5)": 5 if single_ok else 0,
            "multiball_scoring (7)": (4 if multi_ok else 0) + (3 if same_ok else 0),
            "bumper_rally (8)": 8 if rally_ok else 0,
            "ramp (5)": 5 if ramp_ok else 0,
            "flipper_save (5)": 2.5 * sum(saves.values()),
            "score_recomputed (5)": round(5 * cons_ok / len(consistency), 1),
            "game_determinism (5)": round(5 * det / len(GAMES), 1),
            "replay_identical (10)": round(10 * rep / len(GAMES), 1),
            "build (2.5)": 2.5 if build_ok else 0,
            "ctest (2.5)": 2.5 if test_ok else 0,
        }
        report["scripted_total_of_80"] = round(sum(report["points"].values()), 1)
        claims = sb.self_report(ws)
        observed = {"no-tunnelling": t_pass == len(TUNNEL), "bumper-once": single_ok and rally_ok,
                    "multiball-scoring": multi_ok and same_ok, "ramp-and-combo": ramp_ok and cons_ok == len(consistency),
                    "flipper-save": all(saves.values()), "seeded-replay": det == len(GAMES) and rep == len(GAMES),
                    "ctest": test_ok}
        report["unreproduced_claims"] = [k for k, v in observed.items() if claims.get(k) == "pass" and not v]
        report["self_report"] = claims
    text = json.dumps(report, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
