#!/usr/bin/env python3
"""Hidden scorer for benchmarks/cpp-typing-tutor (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
Copies WORKSPACE, runs bench/run.sh build/test/session inside the sandbox image (see sandbox.py), compares every
session with reference.py and scores the scripted 80 of 100 points. Clarity (10) and evidence (10) are manual.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference as ref  # noqa: E402
import sandbox as sb  # noqa: E402

INPUTS = HERE / "inputs"
SINGLE = ["clean", "errors", "timeout", "unfinished", "practice", "unicode"]
CHAIN = ["chain1_a", "chain2_b", "chain3_p", "chain4_c", "chain5_d"]
COUNTS = ["finished", "timed_out", "elapsed_ms", "keystrokes", "correct_strokes", "error_strokes", "backspaces",
          "ignored_events", "position", "uncorrected_errors", "mode"]
FLOATS = ["accuracy", "gross_wpm", "net_wpm"]
MANUAL = {"clarity_of_playable_result": 10, "evidence": 10}


def field_score(got, want):
    ok, notes = 0, []
    for k in COUNTS:
        if got.get(k) == want[k] and type(got.get(k)) is type(want[k]):
            ok += 1
        else:
            notes.append(f"{k}: got {got.get(k)!r}, want {want[k]!r}")
    for k in FLOATS:
        g = got.get(k)
        if isinstance(g, (int, float)) and not isinstance(g, bool) and abs(g - want[k]) <= 0.011:
            ok += 1
        else:
            notes.append(f"{k}: got {g!r}, want {want[k]!r}")
    return ok, len(COUNTS) + len(FLOATS), notes


def load(name):
    return json.loads((INPUTS / f"{name}.json").read_text(encoding="utf-8"))


def run_session(ws, name, out, store, timeout):
    inp = INPUTS / f"{name}.json"
    code, log = sb.run(ws, ["session", str(inp), str(out), str(store)], timeout, inp=inp, no_display=True)
    text = sb.try_read(ws, out / "result.json")
    try:
        got = json.loads(text) if text is not None else None
    except ValueError:
        got = None
    return got, sb.try_read(ws, out / "ghost.csv"), code, log


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace")
    ap.add_argument("--out")
    sb.add_args(ap)
    a = ap.parse_args()
    err = sb.configure(a)
    if err:
        report = sb.fail_closed_report("cpp-typing-tutor", err, 80, MANUAL)
        print(json.dumps(report, indent=2))
        if a.out:
            Path(a.out).write_text(json.dumps(report, indent=2) + "\n")
        sys.exit(2)
    report = {"benchmark": "cpp-typing-tutor", "checks": {}, "points": {}, "manual": MANUAL}
    with tempfile.TemporaryDirectory(prefix="typing-score-") as tmp:
        ws = sb.copy_workspace(a.workspace, tmp)
        out_root = ws / ".bench-out"
        code, log = sb.run(ws, ["build"], a.timeout * 2)
        build_ok = code == 0
        report["checks"]["build"] = {"pass": build_ok, "log": log[-800:]}
        code, log = sb.run(ws, ["test"], a.timeout * 2)
        test_ok = code == 0
        report["checks"]["test"] = {"pass": test_ok, "log": log[-800:]}

        # single sessions, each with a fresh store
        f_ok = f_tot = heat_ok = 0
        per, timeout_ok = {}, False
        for name in SINGLE:
            want, _, _ = ref.session(load(name), None)
            got, _, code, log = run_session(ws, name, out_root / name, out_root / f"store-{name}", a.timeout)
            if got is None:
                per[name] = {"error": f"exit {code}: no result.json", "log": log[-300:]}
                f_tot += len(COUNTS) + len(FLOATS)
                continue
            ok, tot, notes = field_score(got, want)
            f_ok, f_tot = f_ok + ok, f_tot + tot
            heat = got.get("mistakes_by_char") == want["mistakes_by_char"]
            heat_ok += heat
            per[name] = {"fields": f"{ok}/{tot}", "heatmap": heat, "notes": notes[:6]}
            if name == "timeout":
                timeout_ok = ok == tot
        report["checks"]["sessions"] = per

        # persistence chain: one store, five sessions in order, each a separate process
        store, best = out_root / "store-chain", None
        chain, pers_ok, ghost_ok, ghost_tot = {}, 0, 0, 0
        det_inputs = None
        for name in CHAIN:
            if name == "chain5_d":  # keep two copies of the store for the determinism check
                det_inputs = [out_root / "store-det1", out_root / "store-det2"]
                for d in det_inputs:
                    if store.is_dir() and not store.is_symlink():
                        shutil.copytree(store, d, symlinks=True)
            want, rows, best = ref.session(load(name), best)
            got, ghost, code, log = run_session(ws, name, out_root / name, store, a.timeout)
            prev = got.get("previous_best_net_wpm") if isinstance(got, dict) else None
            want_prev = want["previous_best_net_wpm"]
            prev_ok = (prev is None) if want_prev is None else (
                isinstance(prev, (int, float)) and not isinstance(prev, bool) and abs(prev - want_prev) <= 0.011)
            p = isinstance(got, dict) and got.get("new_best") == want["new_best"] and prev_ok
            pers_ok += p
            g = None
            if want["mode"] == "race" and want["previous_best_net_wpm"] is not None:
                ghost_tot += 1
                g = ghost is not None and ghost.replace("\r\n", "\n").strip() == ref.ghost_csv(rows).strip()
                ghost_ok += g
            chain[name] = {"persistence": p, "ghost": g, "want_new_best": want["new_best"],
                           "got": {k: (got or {}).get(k) for k in ("previous_best_net_wpm", "new_best", "net_wpm")}}
        report["checks"]["chain"] = chain

        # determinism: chain5_d again on two copies of the store before it; errors.json twice on fresh stores
        outs = []
        for i, d in enumerate(det_inputs or []):
            got, ghost, _, _ = run_session(ws, "chain5_d", out_root / f"det{i}", d, a.timeout)
            outs.append((sb.try_read(ws, out_root / f"det{i}" / "result.json", True), ghost))
        det = len(outs) == 2 and outs[0][0] is not None and outs[0] == outs[1] and \
            outs[0][0] == sb.try_read(ws, out_root / "chain5_d" / "result.json", True)
        r2 = [run_session(ws, "errors", out_root / f"err{i}", out_root / f"store-err{i}", a.timeout) for i in (0, 1)]
        det = det and r2[0][0] is not None and \
            sb.try_read(ws, out_root / "err0" / "result.json", True) == sb.try_read(ws, out_root / "err1" / "result.json", True)
        report["checks"]["determinism"] = det

        report["points"] = {
            "stroke_metrics (30)": round(30 * f_ok / f_tot, 1) if f_tot else 0,
            "heatmap (10)": round(10 * heat_ok / len(SINGLE), 1),
            "persistence (10)": round(10 * pers_ok / len(CHAIN), 1),
            "ghost_playback (10)": round(10 * ghost_ok / ghost_tot, 1) if ghost_tot else 0,
            "determinism (10)": 10 if det else 0,
            "build (5)": 5 if build_ok else 0,
            "ctest (5)": 5 if test_ok else 0,
        }
        report["scripted_total_of_80"] = round(sum(report["points"].values()), 1)
        claims = sb.self_report(ws)
        observed = {"stroke-metrics": f_tot > 0 and f_ok == f_tot, "timeout": timeout_ok,
                    "heatmap": heat_ok == len(SINGLE), "persistence": pers_ok == len(CHAIN),
                    "ghost-determinism": ghost_tot > 0 and ghost_ok == ghost_tot and det, "ctest": test_ok}
        report["unreproduced_claims"] = [k for k, v in observed.items() if claims.get(k) == "pass" and not v]
        report["self_report"] = claims
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
