#!/usr/bin/env python3
"""Hidden scorer for benchmarks/godot-blackout (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
Runs `bench/run.sh state` on the hidden action scripts in inputs/, compares every snapshot with reference_state.py,
checks door/power interlocks on every snapshot, determinism, the exported Linux build (run by the scorer itself) and
both autonomous routes, and scores the scripted 78 of 100 points. Encounter feedback (12) and evidence (10) are manual.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import benchlib as bl  # noqa: E402
import reference_state as ref  # noqa: E402

KEYS = ("event", "player", "power", "rail_live", "lights", "doors", "encounter", "drones", "health", "deaths",
        "checkpoint", "escaped")
WEIGHTS = {"regular_route": 8, "blackout_route": 10, "restore": 9, "rail_death": 6, "checkpoint_reload": 8,
           "hold_interrupt": 8}
BINARY = "build/linux/blackout.x86_64"
MIN_ROUTE_FRAMES = 300  # a walked escape, not a teleport; stated in task.md since prompt v2


def compare(got, want):
    if not isinstance(got, list):
        return 0, ["states missing or not a list"]
    ok, notes = 0, []
    for i, w in enumerate(want):
        g = got[i] if i < len(got) and isinstance(got[i], dict) else {}
        bad = [k for k in KEYS if g.get(k) != w[k]]
        if not isinstance(g.get("t"), (int, float)) or abs(g["t"] - w["t"]) > 0.02:
            bad.append("t")
        ok += not bad
        if bad:
            notes.append(f"step {w['step']} ({w['action']}): " + ", ".join(f"{k} {g.get(k)!r} want {w[k]!r}" for k in bad[:3]))
    if len(got) != len(want):
        notes.append(f"{len(got)} snapshots, want {len(want)}")
    return ok, notes


def interlocks(states):
    errs = []
    for s in states:
        if not isinstance(s, dict):
            continue
        d = s.get("doors") or {}
        p = s.get("power")
        if d.get("main_gate") == "open" and d.get("emergency_stair") == "open":
            errs.append(f"step {s.get('step')}: both doors open")
        if d.get("main_gate") == "open" and p != "REGULAR":
            errs.append(f"step {s.get('step')}: main gate open on {p}")
        if d.get("emergency_stair") == "open" and p != "EMERGENCY":
            errs.append(f"step {s.get('step')}: stair open on {p}")
        if s.get("rail_live") != (p == "REGULAR"):
            errs.append(f"step {s.get('step')}: rail_live {s.get('rail_live')} on {p}")
    return errs


def resolution_is_1280x720(val):
    """Accept [1280, 720], '1280x720'/'1280×720', or {'width': 1280, 'height': 720}."""
    if val == [1280, 720]:
        return True
    if isinstance(val, str):
        norm = val.lower().replace("×", "x").replace(" ", "")
        return norm == "1280x720"
    if isinstance(val, dict):
        return val.get("width") == 1280 and val.get("height") == 720
    return False


def route_ok(r, mode, csv_rows):
    fm = r.get("frame_ms") or {}
    frames = r.get("frames")
    return (r.get("escaped") == mode
            and str(r.get("engine_version", "")).startswith("4.7")
            and resolution_is_1280x720(r.get("resolution"))
            and "compat" in str(r.get("renderer", "")).lower()
            and isinstance(frames, int) and not isinstance(frames, bool) and frames >= MIN_ROUTE_FRAMES
            and len(csv_rows) >= frames
            and all(isinstance(fm.get(k), (int, float)) for k in ("mean", "p95", "max")))


def states_of(ws, out):
    data = bl.safe_json(ws, out / "states.json")
    return data.get("states") if isinstance(data, dict) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    bl.add_args(ap)
    a = ap.parse_args()
    report = {"benchmark": "godot-blackout", "checks": {}, "points": {}, "manual": {"encounter_feedback": 12, "evidence": 10}}
    refusal = bl.configure(a)
    if refusal:
        report["error"], report["scripted_total_of_78"] = refusal, 0
        bl.finish(report, {}, a.workspace, a.out)
        return
    C = report["checks"]
    with tempfile.TemporaryDirectory(prefix="blackout-score-") as tmp:
        ws = bl.copy_workspace(a.workspace, tmp)
        root = ws / ".bench-out"
        root.mkdir(parents=True, exist_ok=True)
        code, log = bl.run(ws, ["build"], a.timeout * 2)
        C["build"] = {"pass": code == 0, "log": log[-500:]}
        state_timeout = min(a.timeout, 120)
        frac, all_states, per = {}, [], {}
        for name in WEIGHTS:
            inp = HERE / "inputs" / f"{name}.json"
            want = ref.run(json.loads(inp.read_text()))
            rc, log = bl.run(ws, ["state", str(inp), str(root / name)], state_timeout, inputs=[inp])
            got = states_of(ws, root / name)
            ok, notes = compare(got, want)
            frac[name] = ok / len(want)
            all_states += got if isinstance(got, list) else []
            per[name] = {"exit": rc, "match": f"{ok}/{len(want)}", "notes": notes[:5], "log": log[-200:] if rc else ""}
        C["scripts"] = per
        lock = interlocks(all_states)
        C["interlocks"] = {"snapshots": len(all_states), "violations": lock[:6]}
        inp = HERE / "inputs" / "blackout_route.json"
        bl.run(ws, ["state", str(inp), str(root / "again")], state_timeout, inputs=[inp])
        first = states_of(ws, root / "blackout_route")
        det = first is not None and states_of(ws, root / "again") == first
        C["deterministic"] = det
        # packaged build: the scorer runs the exported binary itself
        ecode, elog = bl.run(ws, ["export"], a.timeout * 2)
        pk = {}
        try:
            bl.safe_read(ws, ws / BINARY, binary=True)[:4]
            exists = True
        except OSError:
            exists = False
        for name in ("blackout_route", "checkpoint_reload"):
            inp = HERE / "inputs" / f"{name}.json"
            out = root / f"pk_{name}"
            if exists:
                bl.run(ws, [str(ws / BINARY), "--headless", "--", "--state", str(inp), str(out)], state_timeout, inputs=[inp], raw=True)
            got = states_of(ws, out)
            pk[name] = got is not None and got == states_of(ws, root / name) and compare(got, ref.run(json.loads(inp.read_text())))[0] == len(got)
        C["packaged"] = {"export_exit": ecode, "binary": exists, "matches": pk, "log": elog[-300:]}
        # autonomous routes in a window (virtual display)
        routes = {}
        for mode in ("regular", "emergency"):
            out = root / f"route_{mode}"
            cmd = ["bash", "-c", "if command -v Xvfb >/dev/null && [ ! -S /tmp/.X11-unix/X99 ]; then "
                   "Xvfb :99 -screen 0 1920x1080x24 >/dev/null 2>&1 & sleep 2; fi; export DISPLAY=${DISPLAY:-:99}; "
                   "exec bash bench/run.sh route \"$0\" \"$1\"", mode, str(out)]
            rc, log = bl.run(ws, cmd, a.timeout, raw=True)
            r = bl.safe_json(ws, out / "route.json") or {}
            try:
                rows = bl.safe_read(ws, out / "frametimes.csv").strip().splitlines()
            except OSError:
                rows = []
            good = route_ok(r, mode, rows)
            routes[mode] = {"ok": good, "exit": rc, "route": {k: r.get(k) for k in ("escaped", "engine_version", "renderer", "resolution", "frames", "frame_ms")},
                            "log": log[-200:] if not good else ""}
        C["routes"] = routes
        report["points"] = {f"{k} ({w})": round(w * frac[k], 1) for k, w in WEIGHTS.items()}
        report["points"].update({
            "interlocks on every snapshot (8)": 8 if all_states and not lock else 0,
            "deterministic (6)": 6 if det else 0,
            "packaged build agrees (8)": 4 * sum(pk.values()),
            "autonomous routes (7)": 3.5 * sum(r["ok"] for r in routes.values()),
        })
        report["scripted_total_of_78"] = round(sum(report["points"].values()), 1)
        observed = {"power-states": frac["blackout_route"] == 1 and frac["restore"] == 1, "door-interlocks": not lock and bool(all_states),
                    "checkpoint-reload": frac["rail_death"] == 1 and frac["checkpoint_reload"] == 1,
                    "encounter": frac["hold_interrupt"] == 1, "deterministic": det, "packaged-build": all(pk.values()),
                    "routes": all(r["ok"] for r in routes.values())}
    bl.finish(report, observed, a.workspace, a.out)


if __name__ == "__main__":
    main()
