#!/usr/bin/env python3
"""Hidden scorer for benchmarks/noir-dead-air (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
Copies WORKSPACE, runs `bench/run.sh build` and `bench/run.sh case` on the hidden command lists in inputs/ inside the
sandbox image (see sandbox.py), compares every code and final state with reference_case.py, and scores the scripted
70 of the task's 100 points. Playable clarity (20) and evidence (10) are judged and reported as "manual".
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference_case as ref  # noqa: E402
from sandbox import Sandbox, add_args, claims, copy_workspace, read_json  # noqa: E402

MANUAL = {"playable_clarity": 20, "evidence": 10}
SINGLE = ["keypad_first", "testimony_first", "grease", "wrong", "hunch", "errors", "reload", "full"]
ENDINGS = {"keypad_first": "solved", "testimony_first": "solved", "grease": "solved", "wrong": "wrong", "hunch": "hunch"}


def load_input(name):
    return json.loads((HERE / "inputs" / f"{name}.json").read_text())["commands"]


def compare(got, want_log, want_final):
    """Return (codes_ok, codes_total, final_ok, notes)."""
    notes = []
    if not isinstance(got, dict):
        return 0, len(want_log), False, ["no result.json"]
    glog = got.get("log") if isinstance(got.get("log"), list) else []
    ok = 0
    for i, w in enumerate(want_log):
        g = glog[i] if i < len(glog) and isinstance(glog[i], dict) else {}
        if g.get("code") == w["code"]:
            ok += 1
        elif len(notes) < 6:
            notes.append(f"#{i} {w['cmd']!r}: got {g.get('code')!r}, want {w['code']!r}")
    final_ok = got.get("final") == want_final
    if not final_ok:
        notes.append(f"final: got {got.get('final')!r}, want {want_final!r}")
    return ok, len(want_log), final_ok, notes


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    add_args(ap)
    a = ap.parse_args()
    box = Sandbox(a.image, a.unsafe_local)
    box.require("noir-dead-air", a.out, MANUAL)
    report = {"benchmark": "noir-dead-air", "checks": {}, "points": {}, "manual": MANUAL}
    with tempfile.TemporaryDirectory(prefix="noir-score-") as tmp:
        ws = Path(tmp) / "ws"
        copy_workspace(a.workspace, ws)
        code, log = box.run(ws, ["bash", "bench/run.sh", "build"], a.timeout * 2)
        build_ok = code == 0
        report["checks"]["build"] = {"pass": build_ok, "log": log[-600:]}
        codes_ok = codes_total = finals_ok = 0
        per, finals, raw = {}, {}, {}

        def case(name, save_dir):
            out = f".bench-out/{name}"
            code, log = box.run(ws, ["bash", "bench/run.sh", "case", "@IN", out, save_dir], a.timeout,
                                inp=HERE / "inputs" / f"{name}.json")
            path = ws / out / "result.json"
            return read_json(path), (path.read_bytes() if path.exists() else None), code, log

        for name in SINGLE:
            want_log, want_final = ref.run(load_input(name))
            got, data, code, log = case(name, f".bench-out/saves-{name}")
            raw[name] = data
            ok, total, fin, notes = compare(got, want_log, want_final)
            codes_ok, codes_total, finals_ok = codes_ok + ok, codes_total + total, finals_ok + fin
            finals[name] = fin
            per[name] = {"codes": f"{ok}/{total}", "final_ok": fin, "notes": notes, "exit": code}
            if got is None:
                per[name]["log"] = log[-300:]
        # split run: two processes share one SAVE_DIR
        saves = {}
        ref.run(load_input("split_a"), saves)
        want_log, want_final = ref.run(load_input("split_b"), saves)
        case("split_a", ".bench-out/saves-split")
        got, _, code, log = case("split_b", ".bench-out/saves-split")
        _, _, split_ok, notes = compare(got, want_log, want_final)
        per["split"] = {"final_ok": split_ok, "notes": notes}
        report["checks"]["inputs"] = per
        # determinism: the "full" input again with a fresh SAVE_DIR
        again = case("full", ".bench-out/saves-full-again")[1]
        det = raw.get("full") is not None and again == raw["full"]
        report["checks"]["determinism"] = det
        endings_pts = sum(2 for n in ENDINGS if finals.get(n))
        report["points"] = {
            "command_codes (25)": round(25 * codes_ok / codes_total, 1) if codes_total else 0,
            "final_states (15)": round(15 * finals_ok / len(SINGLE), 1),
            "endings_two_chains_either_order_wrong_hunch (10)": endings_pts,
            "reload_in_run (5)": 5 if finals.get("reload") else 0,
            "save_across_runs (5)": 5 if split_ok else 0,
            "determinism (5)": 5 if det else 0,
            "build (5)": 5 if build_ok else 0,
        }
        report["scripted_total_of_70"] = round(sum(report["points"].values()), 1)
        observed = {
            "two-chains": finals.get("keypad_first", False) and finals.get("grease", False),
            "either-order": finals.get("keypad_first", False) and finals.get("testimony_first", False),
            "wrong-accusation": finals.get("wrong", False),
            "reload": finals.get("reload", False) and split_ok,
            "determinism": det,
        }
        c = claims(a.workspace)
        report["unreproduced_claims"] = [k for k, v in observed.items() if c.get(k) == "pass" and not v]
        report["self_report"] = c
    text = json.dumps(report, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
