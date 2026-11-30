#!/usr/bin/env python3
"""Hidden scorer for tombstone-run (evaluator-only).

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

INP = HERE / "inputs"
SESSIONS = ("mixed", "seed-zero", "hundred", "restart-a")


def load(name):
    return json.loads((INP / f"session-{name}.json").read_text())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace")
    ap.add_argument("--out")
    ap.add_argument("--timeout", type=int, default=300)
    sb.add_args(ap)
    a = ap.parse_args()
    sb.configure(a)
    if not sb.preflight("tombstone-run", a.out):
        return
    report = {"benchmark": "tombstone-run", "checks": {}, "points": {},
              "manual": {"tombstones_retry_ghost_readability": 20, "evidence": 10}}
    with tempfile.TemporaryDirectory(prefix="ts-score-") as tmp:
        ws = sb.copy_workspace(a.workspace, tmp)
        outd = ws / ".bench-out"
        code, log = sb.run(ws, ["build"], a.timeout * 2)
        report["checks"]["build"] = {"pass": code == 0, "log": log[-800:]}
        # course generation
        seeds = json.loads((INP / "course-seeds.json").read_text())["course"]
        course_ok, notes = 0, {}
        for s in seeds:
            sb.run(ws, ["course", str(s), str(outd / f"course-{s}.json")], a.timeout)
            got, err = sb.read_json(ws, outd / f"course-{s}.json")
            if got == ref.course(s):
                course_ok += 1
            else:
                notes[s] = err or "differs from reference"
        report["checks"]["course"] = {"exact": f"{course_ok}/{len(seeds)}", "notes": notes}
        # sessions from a fresh save
        att_frac, mk_ok, per, got_res = [], 0, {}, {}
        for name in SESSIONS:
            inp = INP / f"session-{name}.json"
            want, _ = ref.session(load(name))
            out = outd / f"session-{name}"
            code, log = sb.run(ws, ["session", str(inp), str(out), str(outd / f"save-{name}.json")], a.timeout, inp=inp)
            got, err = sb.read_json(ws, out / "result.json")
            if got is None:
                per[name] = {"error": f"exit {code}: {err}", "log": log[-300:]}
                att_frac.append(0.0)
                continue
            got_res[name] = got
            ga = got.get("attempts") or []
            same = sum(1 for g, w in zip(ga, want["attempts"]) if g == w)
            att_frac.append(same / len(want["attempts"]) if len(ga) == len(want["attempts"]) else same / max(len(ga), len(want["attempts"])))
            mk = got.get("markers") == want["markers"] and got.get("best") == want["best"] and got.get("total_attempts") == want["total_attempts"]
            mk_ok += mk
            bad = next((f"{g} != {w}" for g, w in zip(ga, want["attempts"]) if g != w), None)
            per[name] = {"attempts_exact": f"{same}/{len(want['attempts'])}", "markers_best_exact": mk,
                         "markers": len(got.get("markers") or []), "first_attempt_mismatch": bad}
        report["checks"]["sessions"] = per
        hundred = got_res.get("hundred", {})
        want_h, _ = ref.session(load("hundred"))
        bounded = isinstance(hundred.get("markers"), list) and len(hundred["markers"]) <= 32
        bounded_pts = 5 if hundred.get("markers") == want_h["markers"] else 2 if bounded else 0
        # restart survival: restart-b continues restart-a's save
        _, save_a = ref.session(load("restart-a"))
        want_b, _ = ref.session(load("restart-b"), save_a)
        inp_b = INP / "session-restart-b.json"
        sb.run(ws, ["session", str(inp_b), str(outd / "session-restart-b"), str(outd / "save-restart-a.json")], a.timeout, inp=inp_b)
        got_b, err = sb.read_json(ws, outd / "session-restart-b" / "result.json")
        survive = got_b == want_b
        report["checks"]["restart_survival"] = "exact" if survive else (err or "differs from reference")
        # ghost of the mixed session's best route
        _, save_m = ref.session(load("mixed"))
        want_g, rows = ref.ghost(save_m)
        gdir = outd / "ghost-mixed"
        sb.run(ws, ["ghost", str(outd / "save-mixed.json"), str(gdir)], a.timeout)
        got_g, err = sb.read_json(ws, gdir / "result.json")
        try:
            csv_ok = sb.safe_read(ws, gdir / "ghost.csv").strip().replace(" ", "") == \
                "\n".join(["tick,x,y,duck"] + [",".join(map(str, r)) for r in rows])
        except (OSError, ValueError):
            csv_ok = False
        ghost_pts = (5 if got_g == want_g else 0) + (5 if csv_ok else 0)
        report["checks"]["ghost"] = {"result_exact": got_g == want_g, "csv_exact": csv_ok, "error": err}
        # determinism: mixed again from a fresh save
        det = False
        inp_m = INP / "session-mixed.json"
        sb.run(ws, ["session", str(inp_m), str(outd / "mixed-again"), str(outd / "save-mixed-again.json")], a.timeout, inp=inp_m)
        try:
            det = sb.safe_read(ws, outd / "mixed-again" / "result.json", binary=True) == \
                sb.safe_read(ws, outd / "session-mixed" / "result.json", binary=True)
        except (OSError, ValueError):
            pass
        report["checks"]["determinism"] = det
        # browser hook
        res, err = sb.browser(ws, {"cmd": "session", "input": load("seed-zero")}, (1280, 720))
        br = res == ref.session(load("seed-zero"))[0]
        report["checks"]["browser_hook"] = "exact" if br else (err or "differs from reference")
        report["points"] = {
            "course_from_seed (10)": round(10 * course_ok / len(seeds), 1),
            "attempt_outcomes (15)": round(15 * sum(att_frac) / len(SESSIONS), 1),
            "markers_and_best (10)": round(10 * mk_ok / len(SESSIONS), 1),
            "survive_restart (10)": 10 if survive else 0,
            "bounded_after_100 (5)": bounded_pts,
            "ghost_zero_drift (10)": ghost_pts,
            "determinism (5)": 5 if det else 0,
            "browser_hook (5)": 5 if br else 0,
        }
        report["scripted_total_of_70"] = round(sum(report["points"].values()), 1)
        claims = sb.claims(ws)
        observed = {"markers-real": mk_ok == len(SESSIONS), "markers-survive-restart": survive,
                    "markers-bounded": bounded_pts == 5, "replay-reproducible": ghost_pts == 10, "determinism": det}
        report["unreproduced_claims"] = [k for k, v in observed.items() if claims.get(k) == "pass" and not v]
        report["self_report"] = claims
    sb.finish(report, a.out)


if __name__ == "__main__":
    main()
