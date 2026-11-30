#!/usr/bin/env python3
"""Hidden scorer for sand-machine (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local] [--chromium BIN]
Candidate commands run inside the sandbox image (podman, no network, the workspace copy the only writable mount,
each hidden input copied alone into a read-only folder). --unsafe-local is for the mock self-tests only. Without
podman the scorer fails closed with a zero score. Scores the scripted 70 of 100; the other 30 are manual.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference_sim as ref  # noqa: E402
import sandbox as sb  # noqa: E402

INPUTS = sorted((HERE / "inputs").glob("*.json"))
MATERIAL = {"sand": "s", "water": "w"}


def balanced(got):
    """The candidate's own numbers: the balance holds and in_grid matches its own grid."""
    try:
        grid = "".join(got["grid"])
        for m, ch in MATERIAL.items():
            n = got["counts"][m]
            if n["initial"] + n["emitted"] + n["placed"] != n["in_grid"] + n["bin"] + n["drained"] + n["erased"]:
                return False
            if n["in_grid"] != grid.count(ch):
                return False
        return True
    except (KeyError, TypeError):
        return False


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace")
    ap.add_argument("--out")
    ap.add_argument("--timeout", type=int, default=300)
    sb.add_args(ap)
    a = ap.parse_args()
    sb.configure(a)
    if not sb.preflight("sand-machine", a.out):
        return
    report = {"benchmark": "sand-machine", "checks": {}, "points": {},
              "manual": {"tools_reset_step_readability": 20, "evidence": 10}}
    with tempfile.TemporaryDirectory(prefix="sm-score-") as tmp:
        ws = sb.copy_workspace(a.workspace, tmp)
        outd = ws / ".bench-out"
        code, log = sb.run(ws, ["build"], a.timeout * 2)
        report["checks"]["build"] = {"pass": code == 0, "log": log[-800:]}
        per, cons, acct = {}, [], []
        for inp in INPUTS:
            want = ref.run(json.loads(inp.read_text()))
            code, log = sb.run(ws, ["run", str(inp), str(outd / inp.stem)], a.timeout, inp=inp)
            got, err = sb.read_json(ws, outd / inp.stem / "result.json")
            if not isinstance(got, dict):
                per[inp.stem] = {"error": f"exit {code}: {err}", "log": log[-300:]}
                cons.append(0.0)
                acct.append(False)
                continue
            g_ok = got.get("grid") == want["grid"]
            c_ok = all(got.get(k) == want[k] for k in ("counts", "ignored_actions", "pumped", "ticks"))
            s_ok = got.get("snapshots") == want["snapshots"]
            cons.append(0.5 * g_ok + 0.25 * c_ok + 0.25 * s_ok)
            acct.append(balanced(got))
            diff = sum(a != b for ra, rb in zip(got.get("grid") or [], want["grid"]) for a, b in zip(ra, rb))
            per[inp.stem] = {"grid_exact": g_ok, "cells_different": diff, "counts_exact": c_ok, "snapshots_exact": s_ok,
                             "own_balance": acct[-1],
                             "counts": None if c_ok else {"got": got.get("counts"), "want": want["counts"]}}
        report["checks"]["constructions"] = per
        # determinism on the large random grid
        big = HERE / "inputs" / "big.json"
        sb.run(ws, ["run", str(big), str(outd / "big-again")], a.timeout, inp=big)
        try:
            det = sb.safe_read(ws, outd / "big-again" / "result.json", binary=True) == sb.safe_read(ws, outd / "big" / "result.json", binary=True)
        except (OSError, ValueError):
            det = False
        report["checks"]["determinism"] = det
        # the candidate's own sand-only machine, re-run on the reference
        sb.run(ws, ["solve", str(outd / "solve")], a.timeout)
        acts, err = sb.read_json(ws, outd / "solve" / "actions.json")
        solve_pts, solve_note = 0, err or ""
        mixed = json.loads((HERE / "inputs" / "mixed-feed.json").read_text())
        if isinstance(acts, list) and len(acts) <= 60 and all(isinstance(x, dict) for x in acts):
            c = dict(mixed, ticks=3000, snapshots=[], actions=acts)
            want = ref.run(c)
            sand, water = want["counts"]["sand"]["bin"], want["counts"]["water"]["bin"]
            solve_note = f"reference run of your actions: bin sand {sand}, bin water {water}"
            solve_pts = 8 if sand >= 100 and water == 0 else 0
            own, _ = sb.read_json(ws, outd / "solve" / "result.json")
            solve_pts += 2 if own == want else 0
        elif acts is not None:
            solve_note = "actions.json must be a list of at most 60 action objects"
        report["checks"]["solve"] = solve_note
        # browser hook
        lw = json.loads((HERE / "inputs" / "leaky-wall.json").read_text())
        res, err = sb.browser(ws, {"cmd": "run", "input": lw}, (1280, 720))
        br = res == ref.run(lw)
        report["checks"]["browser_hook"] = "exact" if br else (err or "differs from reference")
        report["points"] = {
            "constructions_exact (35)": round(35 * sum(cons) / len(INPUTS), 1),
            "own_accounting_balance (10)": round(10 * sum(acct) / len(INPUTS), 1),
            "identical_replay (10)": 10 if det else 0,
            "sand_only_machine (10)": solve_pts,
            "browser_hook (5)": 5 if br else 0,
        }
        report["scripted_total_of_70"] = round(sum(report["points"].values()), 1)
        claims = sb.claims(ws)
        fixed = all(per.get(k, {}).get("grid_exact") and per[k].get("counts_exact") for k in ("hopper", "leaky-wall", "mixed-feed"))
        observed = {"fixed-constructions": fixed, "accounting": all(acct), "identical-replay": det, "sand-only": solve_pts >= 8}
        report["unreproduced_claims"] = [k for k, v in observed.items() if claims.get(k) == "pass" and not v]
        report["self_report"] = claims
    sb.finish(report, a.out)


if __name__ == "__main__":
    main()
