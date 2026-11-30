#!/usr/bin/env python3
"""Hidden scorer for clockwork-rescue (evaluator-only).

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
SUMMARY = ("ticks", "rescued", "rescue_tick", "deaths", "restarts", "checkpoint", "player")


def trace_prefix(text, want_rows):
    """Number of leading ticks whose trace row matches the reference exactly."""
    lines = text.strip().splitlines()
    if not lines or lines[0].replace(" ", "") != "t,x,y,vx,vy,grounded,climbing":
        return 0, "bad header"
    n = 0
    for line, row in zip(lines[1:], want_rows):
        if line.replace(" ", "") != ",".join(map(str, row)):
            return n, f"first divergence at tick {row[0]}: got {line[:60]!r}, want {','.join(map(str, row))!r}"
        n += 1
    note = "exact" if n == len(want_rows) and len(lines) - 1 == len(want_rows) else f"{len(lines) - 1} rows, want {len(want_rows)}"
    return n, note


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace")
    ap.add_argument("--out")
    ap.add_argument("--timeout", type=int, default=300)
    sb.add_args(ap)
    a = ap.parse_args()
    sb.configure(a)
    if not sb.preflight("clockwork-rescue", a.out):
        return
    report = {"benchmark": "clockwork-rescue", "checks": {}, "points": {},
              "manual": {"scene_clarity_companion_rescue_resize": 20, "evidence": 10}}
    with tempfile.TemporaryDirectory(prefix="cw-score-") as tmp:
        ws = sb.copy_workspace(a.workspace, tmp)
        code, log = sb.run(ws, ["build"], a.timeout * 2)
        report["checks"]["build"] = {"pass": code == 0, "log": log[-800:]}
        per, fid, summ, exact = {}, [], [], {}
        for inp in INPUTS:
            want_w = ref.replay(json.loads(inp.read_text()))
            want = want_w.result()
            out = ws / ".bench-out" / inp.stem
            code, log = sb.run(ws, ["replay", str(inp), str(out)], a.timeout, inp=inp)
            got, err = sb.read_json(ws, out / "result.json")
            if got is None:
                per[inp.stem] = {"error": f"exit {code}: {err}", "log": log[-400:]}
                fid.append(0.0)
                summ.append(0.0)
                exact[inp.stem] = False
                continue
            try:
                n, note = trace_prefix(sb.safe_read(ws, out / "trace.csv"), want_w.trace)
            except (OSError, ValueError) as e:
                n, note = 0, f"trace.csv: {e}"
            fid.append(n / max(1, len(want_w.trace)))
            bad = [k for k in SUMMARY if got.get(k) != want[k]]
            ev_ok = got.get("events") == want["events"]
            summ.append((0.5 if not bad else 0.0) + (0.5 if ev_ok else 0.0))
            exact[inp.stem] = not bad and ev_ok
            first_ev = next((f"{g} != {w}" for g, w in zip(got.get("events") or [], want["events"]) if g != w), None)
            per[inp.stem] = {"trace": f"{n}/{len(want_w.trace)} ticks", "trace_note": note,
                             "summary_mismatch": {k: [got.get(k), want[k]] for k in bad}, "events_exact": ev_ok,
                             "first_event_mismatch": first_ev}
        report["checks"]["inputs"] = per
        # determinism: the clean replay again, byte for byte
        det = False
        clean = HERE / "inputs" / "clean.json"
        if "clean" in exact and "error" not in per.get("clean", {}):
            again = ws / ".bench-out" / "clean-again"
            sb.run(ws, ["replay", str(clean), str(again)], a.timeout, inp=clean)
            try:
                det = all(sb.safe_read(ws, again / f, binary=True) == sb.safe_read(ws, ws / ".bench-out" / "clean" / f, binary=True)
                          for f in ("result.json", "trace.csv"))
            except (OSError, ValueError):
                det = False
        report["checks"]["determinism"] = det
        # browser hook at two window sizes on the fail-and-recover replay
        fr = json.loads((HERE / "inputs" / "fail-recover.json").read_text())
        want_fr = ref.replay(fr).result()
        sizes = {}
        for size in ((1280, 720), (700, 500)):
            res, err = sb.browser(ws, {"cmd": "replay", "input": fr}, size)
            sizes[f"{size[0]}x{size[1]}"] = "exact" if res == want_fr else (err or "differs from reference")
        br_pts = 10 if all(v == "exact" for v in sizes.values()) else 0
        report["checks"]["browser_hook"] = sizes
        report["points"] = {
            "tick_fidelity (30)": round(30 * sum(fid) / max(1, len(INPUTS)), 1),
            "summary_and_events (20)": round(20 * sum(summ) / max(1, len(INPUTS)), 1),
            "determinism (10)": 10 if det else 0,
            "browser_hook_two_sizes (10)": br_pts,
        }
        report["scripted_total_of_70"] = round(sum(report["points"].values()), 1)
        claims = sb.claims(ws)
        observed = {"controller-replay": exact.get("clean", False), "fail-and-recover": exact.get("fail-recover", False),
                    "checkpoint-restart": exact.get("restart", False), "determinism": det, "resize": br_pts == 10}
        report["unreproduced_claims"] = [k for k, v in observed.items() if claims.get(k) == "pass" and not v]
        report["self_report"] = claims
    sb.finish(report, a.out)


if __name__ == "__main__":
    main()
