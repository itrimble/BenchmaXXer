#!/usr/bin/env python3
"""Hidden scorer for benchmarks/comfy-golf (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
Candidate commands run in the sandbox image via podman (no network, the workspace copy the only writable mount,
each hidden input copied alone into a read-only /inputs). No podman -> fail closed, 0 points. --unsafe-local is
for mock self-tests only. Scores the scripted 80 of 100; playable clarity (10) and evidence (10) are manual.
"""
import argparse
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2] / "tools" / "evalkit"))
import golf_model as gm  # noqa: E402
import sandbox as sb  # noqa: E402

TOL_REL, TOL_ABS = 0.015, 0.5
INP = HERE / "inputs"
PRISTINE_TESTS = HERE.parent / "fixture" / "tests"
MANUAL = {"playable_clarity": 10, "evidence": 10}
GROUPS = {
    "meadow_regression (15)": (15, ["meadow-three-click", "meadow-mixed-modes", "meadow-wind-override"]),
    "island_hole (20)": (20, ["calm", "cross90", "cross270", "water-drop", "putt-off-green", "pick-up", "isla-true-swing"]),
    "dry_windy (8)": (8, ["meadow-dry-windy", "isla-dry-windy"]),
}


def close(a, b):
    return isinstance(a, (int, float)) and not isinstance(a, bool) and abs(a - b) <= max(TOL_ABS, TOL_REL * abs(b))


def pair(v):
    return v if isinstance(v, list) and len(v) == 2 else [None, None]


def compare_round(got, want):
    """Return (physics fraction, rule errors, notes)."""
    errs, notes, ok, total = [], [], 0, 0
    if not isinstance(got, dict):
        return 0.0, ["no result"], []
    for k in ("score", "penalties", "holed", "picked_up", "ignored_swings"):
        if got.get(k) != want[k]:
            errs.append(f"{k}: got {got.get(k)!r}, want {want[k]!r}")
    gs = got.get("strokes") if isinstance(got.get("strokes"), list) else []
    if len(gs) != len(want["strokes"]):
        errs.append(f"strokes: got {len(gs)}, want {len(want['strokes'])}")
    for g, w in zip(gs, want["strokes"]):
        n = w["stroke"]
        g = g if isinstance(g, dict) else {}
        for k in ("in_water", "penalty_strokes", "putt"):
            if g.get(k) != w[k]:
                errs.append(f"stroke {n} {k}: got {g.get(k)!r}, want {w[k]!r}")
        if not all(close(a, b) for a, b in zip(pair(g.get("lie")), w["lie"])):
            errs.append(f"stroke {n} lie: got {g.get('lie')}, want {w['lie']}")
        if (g.get("distance_to_pin_m") is None) != (w["distance_to_pin_m"] is None):
            errs.append(f"stroke {n} distance_to_pin_m null-ness differs")
        checks = [("carry_m", g.get("carry_m"), w["carry_m"]), ("lateral_drift_m", g.get("lateral_drift_m"), w["lateral_drift_m"]),
                  ("roll_m", g.get("roll_m"), w["roll_m"])]
        for key in ("landing", "rest"):
            for i in (0, 1):
                checks.append((f"{key}[{i}]", pair(g.get(key))[i], w[key][i]))
        if w["distance_to_pin_m"] is not None:
            checks.append(("distance_to_pin_m", g.get("distance_to_pin_m"), w["distance_to_pin_m"]))
        for key, gv, wv in checks:
            total += 1
            if close(gv, wv):
                ok += 1
            elif len(notes) < 6:
                notes.append(f"stroke {n} {key}: got {gv}, want {wv:.3f}")
    return (ok / total if total else 0.0), errs, notes


def read_json(ws, rel):
    try:
        return json.loads(sb.safe_read(ws, ws / rel))
    except (OSError, ValueError):
        return None


def fixture_points(ws):
    pts, notes = 0.0, []
    tee = read_json(ws, "fixtures/island-tee.json")
    try:
        sw = tee["swings"]
        assert tee["course"] == "isla" and tee["hole"] == 1 and tee.get("preset", "calm") == "calm" and "wind" not in tee
        assert len(sw) == 1 and sw[0]["mode"] == "direct" and sw[0]["power"] == 0.8 and sw[0]["accuracy"] == 0
        w = gm.play(tee)["strokes"][0]
        assert close(tee["expect"]["carry_m"], w["carry_m"])
        assert all(close(a, b) for a, b in zip(pair(tee["expect"]["landing"]), w["landing"]))
        pts += 2.5
    except (AssertionError, KeyError, TypeError, IndexError) as e:
        notes.append(f"island-tee fixture: {type(e).__name__} {e}")
    wet = read_json(ws, "fixtures/island-water.json")
    try:
        assert wet["course"] == "isla" and wet["hole"] == 1
        r = gm.play(wet)
        assert r["strokes"][0]["in_water"] and len(r["strokes"]) >= 2 and r["strokes"][1]["lie"] == [0, 70]
        assert wet["expect"]["penalties"] == r["penalties"] == 1 and wet["expect"]["second_lie"] == [0, 70]
        pts += 2.5
    except (AssertionError, KeyError, TypeError, IndexError) as e:
        notes.append(f"island-water fixture: {type(e).__name__} {e}")
    return pts, notes


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace")
    ap.add_argument("--out")
    ap.add_argument("--timeout", type=int, default=120)
    sb.add_args(ap)
    a = ap.parse_args()
    sb.configure(a)
    err = sb.preflight()
    if err:
        report = sb.fail_closed_report("comfy-golf", err, MANUAL)
    else:
        report = {"benchmark": "comfy-golf", "checks": {}, "points": {}, "manual": MANUAL}
        pts, checks = report["points"], report["checks"]
        with tempfile.TemporaryDirectory(prefix="comfygolf-score-") as tmp:
            ws = Path(tmp) / "ws"
            sb.copy_workspace(a.workspace, ws)
            code, log = sb.run(ws, ["build"], a.timeout * 3)
            build_ok = code == 0
            checks["build"] = {"exit": code, "log": log[-500:]}
            code, log = sb.run(ws, ["test"], a.timeout * 3)
            test_ok = code == 0
            checks["test"] = {"exit": code, "log": log[-500:]}
            results, per = {}, {}
            for f in sorted(INP.glob("round-*.json")):
                name = f.stem[6:]
                rel = f".bench-out/round/{name}.json"
                code, log = sb.run(ws, ["round", "{IN}", rel], a.timeout, inp=f)
                got = read_json(ws, rel)
                frac, errs, notes = compare_round(got, gm.play(json.loads(f.read_text())))
                results[name] = (rel, got, frac, errs)
                per[name] = {"physics": round(frac, 3), "rule_errors": errs, "notes": notes, "exit": code}
            checks["rounds"] = per
            full = {k: v[2] == 1.0 and not v[3] for k, v in results.items()}
            for label, (weight, names) in GROUPS.items():
                vals = [results[n][2] * (1.0 if not results[n][3] else 0.5) for n in names]
                pts[label] = round(weight * sum(vals) / len(vals), 2)
            cad_pts, cad = 0.0, {}
            cfiles = sorted(INP.glob("caddie-*.json"))
            for f in cfiles:
                rel = f".bench-out/caddie/{f.stem}.json"
                code, log = sb.run(ws, ["caddie", "{IN}", rel], a.timeout, inp=f)
                inp, got = json.loads(f.read_text()), read_json(ws, rel)
                best = gm.caddie(inp)
                d = None
                try:
                    p, acc = got["power"], got["accuracy"]
                    if best["power"] is None:
                        good = exp_ok = p is None and acc is None
                    else:
                        assert isinstance(p, (int, float)) and 0 <= p <= 1 and isinstance(acc, (int, float)) and -1 <= acc <= 1
                        d, _ = gm.caddie_eval(inp, p, acc)
                        good = d is not None and d <= best["expected_distance_m"] + 0.5
                        exp_ok = d is not None and close(got.get("expected_distance_m"), d)
                except (AssertionError, KeyError, TypeError):
                    good = exp_ok = False
                cad_pts += (0.5 * good + 0.5 * (good and exp_ok))
                cad[f.stem] = {"got": got, "best": [best["power"], best["accuracy"], best["expected_distance_m"]],
                               "distance_at_got_power": d, "pass": good and exp_ok}
            pts["caddie (7)"] = round(7 * cad_pts / len(cfiles), 2)
            checks["caddie"] = cad
            fx, fx_notes = fixture_points(ws)
            pts["fixtures (5)"] = fx
            checks["fixtures"] = fx_notes or "ok"
            # determinism and replay on the island calm input
            det = rep = False
            if results.get("calm", (None, None))[1] is not None:
                first = sb.safe_read(ws, ws / results["calm"][0], binary=True)
                f = INP / "round-calm.json"
                sb.run(ws, ["round", "{IN}", ".bench-out/again.json"], a.timeout, inp=f)
                sb.run(ws, ["replay", "{IN}", ".bench-out/replay.json"], a.timeout, inp=f)
                for rel, flag in ((".bench-out/again.json", "det"), (".bench-out/replay.json", "rep")):
                    try:
                        same = sb.safe_read(ws, ws / rel, binary=True) == first
                    except OSError:
                        same = False
                    det, rep = (same, rep) if flag == "det" else (det, same)
            sign_ok = False
            try:
                dr = {k: results[k][1]["strokes"][0]["lateral_drift_m"] for k in ("calm", "cross90", "cross270")}
                sign_ok = dr["cross90"] > dr["calm"] + 0.5 and dr["cross270"] < dr["calm"] - 0.5
            except (KeyError, IndexError, TypeError):
                pass
            # the original starter tests must still pass: restore them over the copy and run the suite again
            for t in PRISTINE_TESTS.glob("*.test.js"):
                shutil.copy(t, ws / "tests" / t.name)
            code, log = sb.run(ws, ["test"], a.timeout * 3)
            pristine_ok = code == 0
            checks["pristine_starter_tests"] = {"exit": code, "log": log[-400:]}
            pts["own_tests (3)"] = 3 if test_ok else 0
            pts["starter_tests_unchanged (2)"] = 2 if pristine_ok else 0
            pts["build (4)"] = 4 if build_ok else 0
            pts["determinism (6)"] = 6 if det else 0
            pts["replay_identical (6)"] = 6 if rep else 0
            pts["drift_sign (4)"] = 4 if sign_ok else 0
            checks.update(determinism=det, replay_identical=rep, drift_sign=sign_ok)
        report["scripted_total"] = round(sum(pts.values()), 2)
        report["scripted_max"] = 80
        observed = {"existing-suite": build_ok and test_ok and pristine_ok,
                    "swing-modes": full.get("meadow-mixed-modes", False), "crosswind": sign_ok,
                    "water-drop": full.get("water-drop", False), "finish-hole": full.get("calm", False),
                    "dry-windy": full.get("meadow-dry-windy", False) and full.get("isla-dry-windy", False),
                    "caddie": all(v["pass"] for v in cad.values()), "replay": rep}
        claims = {}
        try:
            for c in json.loads(sb.safe_read(a.workspace, Path(a.workspace) / "bench" / "results.json")).get("checks", []):
                claims[c.get("id")] = c.get("status")
        except (OSError, ValueError, AttributeError):
            claims = {"_error": "bench/results.json missing or invalid"}
        report["self_report"] = claims
        report["unreproduced_claims"] = [k for k, v in observed.items() if claims.get(k) == "pass" and not v]
    text = json.dumps(report, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n")
    print(text)
    return 2 if err else 0


if __name__ == "__main__":
    sys.exit(main())
