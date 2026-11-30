#!/usr/bin/env python3
"""Hidden scorer for benchmarks/last-shift-fps, core tier (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
Candidate commands run in the sandbox image via podman (no network, workspace copy the only writable mount, each
hidden input copied alone into a read-only /inputs). No podman -> fail closed with 0 points. --unsafe-local is for
mock self-tests only. Scores the scripted 50 of 100; the stretch tier (40) and evidence (10) are manual.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2] / "tools" / "evalkit"))
import core_ref as ref  # noqa: E402
import sandbox as sb  # noqa: E402

INP = HERE / "inputs"
STEP_FIELDS = ["i", "do", "accepted", "reason", "time_s", "player", "light", "battery", "water", "doors_open", "bolts",
               "choice", "consequences", "objective", "drones", "detections"]
MANUAL = {"stretch_playable_game": 40, "evidence": 10}


def load_json(ws, rel):
    try:
        return json.loads(sb.safe_read(ws, ws / rel))
    except (OSError, ValueError):
        return None


def score_district(ws, timeout, pts, checks):
    seeds = json.loads((INP / "seeds.json").read_text())
    all_seeds = seeds["public"] + seeds["hidden"]
    props_ok = flag_ok = sig_ok = 0
    sigs, per = {}, {}
    raw = {}
    for s in all_seeds:
        rel = f".bench-out/district/{s}.json"
        code, log = sb.run(ws, ["district", str(s), rel], timeout)
        d = load_json(ws, rel)
        if not isinstance(d, dict):
            per[s] = f"no output (exit {code}): {log[-200:]}"
            continue
        raw[s] = sb.safe_read(ws, ws / rel, binary=True)
        probs = ref.district_problems(d, s)
        if not probs:
            props_ok += 1
        try:
            truth = ref.walkcheck(d["grid"])["walkable"]
            flag_ok += d.get("walkable") is truth
            want_sig = ref.signature(d["grid"])
            sig_ok += d.get("signature") == want_sig
            sigs[s] = want_sig
        except (ref.GridError, KeyError, TypeError):
            pass
        per[s] = probs or "ok"
    n = len(all_seeds)
    det = 0
    for s in (1, 7, 4294967295):
        rel = f".bench-out/district-again/{s}.json"
        sb.run(ws, ["district", str(s), rel], timeout)
        try:
            det += s in raw and sb.safe_read(ws, ws / rel, binary=True) == raw[s]
        except OSError:
            pass
    distinct = len(set(sigs.values()))
    report = load_json(ws, "bench/seeds.json") or {}
    rep_ok = False
    try:
        rows = {r["seed"]: r for r in report.get("seeds", [])}
        rep_ok = all(s in rows and rows[s].get("signature") == sigs.get(s) and rows[s].get("walkable") is True
                     for s in seeds["public"]) and report.get("least_readable") in seeds["public"]
    except (AttributeError, TypeError, KeyError):
        pass
    pts["district_properties (6)"] = round(6 * props_ok / n, 2)
    pts["district_walkable_flag (2)"] = round(2 * flag_ok / n, 2)
    pts["district_signature (2)"] = round(2 * sig_ok / n, 2)
    pts["district_determinism (2)"] = round(2 * det / 3, 2)
    pts["district_distinct (1)"] = 1 if distinct >= n - 1 else 0
    pts["seed_report (1)"] = 1 if rep_ok else 0
    checks["district"] = {"per_seed": per, "distinct_signatures": distinct, "deterministic_reruns": det,
                          "seed_report_matches": rep_ok}
    return props_ok == n and sig_ok == n, props_ok == n and flag_ok == n


def score_walk(ws, timeout, pts, checks):
    files = sorted(INP.glob("walk-*.json"))
    ok, per = 0, {}
    for f in files:
        rel = f".bench-out/walk/{f.stem}.json"
        code, log = sb.run(ws, ["walkcheck", "{IN}", rel], timeout, inp=f)
        try:
            want = ref.walkcheck(json.loads(f.read_text())["grid"])
        except ref.GridError:
            want = None
        exists = (ws / rel).exists() or (ws / rel).is_symlink()
        if want is None:
            good = code == 2 and not exists
            per[f.stem] = "ok" if good else f"want exit 2 and no output, got exit {code}, output {'present' if exists else 'absent'}"
        else:
            got = load_json(ws, rel)
            good = isinstance(got, dict) and all(got.get(k) == v for k, v in want.items())
            per[f.stem] = "ok" if good else {"got": got, "want": want, "exit": code}
        ok += good
    pts["walkcheck (6)"] = round(6 * ok / len(files), 2)
    checks["walkcheck"] = per
    return ok == len(files)


def compare_trace(got, want):
    """Step-level: a step counts only if every field matches (errors propagate, as they would for a player)."""
    good = 0
    notes = []
    gsteps = got.get("steps") if isinstance(got, dict) else None
    gsteps = gsteps if isinstance(gsteps, list) else []
    for k, w in enumerate(want["steps"]):
        g = gsteps[k] if k < len(gsteps) and isinstance(gsteps[k], dict) else {}
        bad = [f for f in STEP_FIELDS if g.get(f) != w[f]]
        good += not bad
        for f in bad[:2]:
            if len(notes) < 8:
                notes.append(f"step {k} ({w['do']}) {f}: got {g.get(f)!r}, want {w[f]!r}")
    return good, len(want["steps"]), notes


def score_sim(ws, timeout, pts, checks):
    files = sorted(INP.glob("sim-*.json"))
    fracs = []
    per, reg, observed = {}, {}, {}
    for f in files:
        name = f.stem[4:]
        out = f".bench-out/sim/{name}"
        code, log = sb.run(ws, ["sim", "{IN}", out], timeout, inp=f)
        want = ref.simulate(json.loads(f.read_text()))
        got = load_json(ws, f"{out}/trace.json")
        good, total, notes = compare_trace(got, want)
        persisted = isinstance(got, dict) and got.get("final") == want["final"] and all(
            load_json(ws, f"{out}/saves/{slot}.json") == snap for slot, snap in want["saves"].items())
        if not persisted:
            notes.append("final state or a save file differs")
        good, total = good + persisted, total + 1
        full = good == total
        per[name] = {"steps_correct": f"{good}/{total}", "exit": code, "notes": notes}
        observed[name] = full
        if name.startswith("reg-"):
            reg[name] = full
        else:
            fracs.append(good / total)
    pts["sim_steps (12)"] = round(12 * sum(fracs) / len(fracs), 2) if fracs else 0
    for name in ("reg-blackout-reload", "reg-glass-sight", "reg-door-reload"):
        pts[f"{name} (2)"] = 2 if reg.get(name) else 0
    checks["sim"] = per
    return observed


def score_migrate(ws, timeout, pts, checks):
    files = sorted(INP.glob("migrate-*.json"))
    ok, per = 0, {}
    for f in files:
        rel = f".bench-out/migrate/{f.stem}.json"
        code, log = sb.run(ws, ["migrate", "{IN}", rel], timeout, inp=f)
        d = json.loads(f.read_text())
        exists = (ws / rel).exists() or (ws / rel).is_symlink()
        try:
            want, want_code = ref.migrate(d["save"], d["level"]), 0
        except ref.FutureVersion:
            want, want_code = None, 3
        except ref.SaveError:
            want, want_code = None, 2
        if want is None:
            good = code == want_code and not exists
            per[f.stem] = "ok" if good else f"want exit {want_code} without output, got exit {code}"
        else:
            got = load_json(ws, rel)
            good = code == 0 and got == want
            per[f.stem] = "ok" if good else {"exit": code, "got": got, "want": want}
        ok += good
    pts["migrate (8)"] = round(8 * ok / len(files), 2)
    checks["migrate"] = per
    return ok == len(files)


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
        report = sb.fail_closed_report("last-shift-fps", err, MANUAL)
    else:
        report = {"benchmark": "last-shift-fps", "checks": {}, "points": {}, "manual": MANUAL}
        pts, checks = report["points"], report["checks"]
        with tempfile.TemporaryDirectory(prefix="lastshift-score-") as tmp:
            ws = Path(tmp) / "ws"
            sb.copy_workspace(a.workspace, ws)
            code, log = sb.run(ws, ["build"], a.timeout * 5)
            checks["build"] = {"exit": code, "log": log[-600:]}
            pts["build (2)"] = 2 if code == 0 else 0
            code, log = sb.run(ws, ["test"], a.timeout * 5)
            checks["test"] = {"exit": code, "log": log[-600:]}
            pts["own_tests (2)"] = 2 if code == 0 else 0
            sig_good, gen_good = score_district(ws, a.timeout, pts, checks)
            walk_good = score_walk(ws, a.timeout, pts, checks)
            sim_obs = score_sim(ws, a.timeout, pts, checks)
            mig_good = score_migrate(ws, a.timeout, pts, checks)
        report["scripted_total"] = round(sum(pts.values()), 2)
        report["scripted_max"] = 50
        observed = {"walkability": walk_good, "generator-seeds-1-20": gen_good, "signature": sig_good,
                    "sim-power": sim_obs.get("power"), "sim-doors-water": sim_obs.get("doors-water"),
                    "sim-drones-glass": sim_obs.get("bolts"), "sim-choice-persistence": sim_obs.get("choice"),
                    "save-migration": mig_good and sim_obs.get("inline-v1"),
                    "regression-blackout-reload": sim_obs.get("reg-blackout-reload"),
                    "regression-glass-sight": sim_obs.get("reg-glass-sight"),
                    "regression-door-reload": sim_obs.get("reg-door-reload")}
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
    return 0 if not err else 2


if __name__ == "__main__":
    sys.exit(main())
