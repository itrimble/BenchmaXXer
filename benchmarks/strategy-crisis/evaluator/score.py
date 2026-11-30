#!/usr/bin/env python3
"""Hidden scorer for benchmarks/strategy-crisis (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
Copies WORKSPACE, runs `bench/run.sh build` and `bench/run.sh trail` inside the sandbox image (see sandbox.py) on all
27 trails, split save/load runs and error cases, compares each turn record with reference_storm.py, and scores the
scripted 70 of the task's 100 points. Map/timeline clarity (20) and evidence (10) are judged ("manual").
"""
import argparse
import copy
import itertools
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference_storm as ref  # noqa: E402
from sandbox import Sandbox, add_args, claims, copy_workspace, read_json  # noqa: E402

MANUAL = {"map_timeline_replay_clarity": 20, "evidence": 10}
TRAILS = ["".join(t) for t in itertools.product("abc", repeat=3)]
SPLITS = ["split1", "split2", "split3"]


def inp(name):
    return json.loads((HERE / "inputs" / f"{name}.json").read_text())


def expected(names):
    """Reference result for one input or a sequence sharing one save store."""
    saves, out = {}, None
    for n in names:
        d = inp(n)
        st = None
        if "load" in d:
            if d["load"] not in saves:
                return {"error": "no_save"}
            st = copy.deepcopy(saves[d["load"]])
        try:
            recs, ign, st = ref.play(d["choices"], st)
        except ValueError as e:
            return {"error": "invalid_choice", "index": e.args[1]}
        if "save" in d:
            saves[d["save"]] = copy.deepcopy(st)
        out = ref.result(recs, ign, st)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    add_args(ap)
    a = ap.parse_args()
    box = Sandbox(a.image, a.unsafe_local)
    box.require("strategy-crisis", a.out, MANUAL)
    report = {"benchmark": "strategy-crisis", "checks": {}, "points": {}, "manual": MANUAL}
    with tempfile.TemporaryDirectory(prefix="storm-score-") as tmp:
        ws = Path(tmp) / "ws"
        copy_workspace(a.workspace, ws)
        code, log = box.run(ws, ["bash", "bench/run.sh", "build"], a.timeout * 2)
        build_ok = code == 0
        report["checks"]["build"] = {"pass": build_ok, "log": log[-600:]}

        def trail(name, save_dir, out_name=None):
            out = f".bench-out/{out_name or name}"
            code, log = box.run(ws, ["bash", "bench/run.sh", "trail", "@IN", out, save_dir], a.timeout,
                                inp=HERE / "inputs" / f"{name}.json")
            path = ws / out / "result.json"
            return read_json(path), (path.read_bytes() if path.exists() else None), code

        rec_ok = rec_total = end_ok = 0
        per, raw = {}, {}
        for t in TRAILS:
            want = expected([f"t_{t}"])
            got, data, code = trail(f"t_{t}", f".bench-out/saves-{t}")
            raw[t] = data
            gt = got.get("turns") if isinstance(got, dict) and isinstance(got.get("turns"), list) else []
            ok = sum(1 for i, w in enumerate(want["turns"]) if i < len(gt) and gt[i] == w)
            rec_ok, rec_total = rec_ok + ok, rec_total + len(want["turns"])
            fin = isinstance(got, dict) and all(got.get(k) == want[k] for k in ("ending", "score", "state", "ignored_choices"))
            end_ok += fin
            if ok < len(want["turns"]) or not fin:
                bad = next((i for i, w in enumerate(want["turns"]) if i >= len(gt) or gt[i] != w), None)
                per[t] = {"records": f"{ok}/{len(want['turns'])}", "ending_ok": fin, "exit": code,
                          "first_bad_turn": None if bad is None else {"got": gt[bad] if bad < len(gt) else None,
                                                                      "want": want["turns"][bad]}}
        report["checks"]["trails_with_differences"] = per
        # partial and over-long trails
        misc_ok = 0
        for n in ("partial_b", "over"):
            got = trail(n, f".bench-out/saves-{n}")[0]
            misc_ok += got == expected([n])
        # errors: exit 2 and the error object
        err_ok = 0
        for n in ("invalid", "noslot"):
            got, _, code = trail(n, f".bench-out/saves-{n}")
            err_ok += code == 2 and got == expected([n])
        # split runs sharing one SAVE_DIR; the second half must report every turn since the start
        split_ok = 0
        for s in SPLITS:
            trail(f"{s}_a", f".bench-out/saves-{s}")
            got = trail(f"{s}_b", f".bench-out/saves-{s}")[0]
            split_ok += got == expected([f"{s}_a", f"{s}_b"])
        report["checks"].update(misc=f"{misc_ok}/2", errors=f"{err_ok}/2", splits=f"{split_ok}/3")
        again = trail("t_bab", ".bench-out/saves-again", "t_bab-again")[1]
        det = raw.get("bab") is not None and again == raw["bab"]
        report["checks"]["determinism"] = det
        report["points"] = {
            "turn_records (30)": round(30 * rec_ok / rec_total, 1),
            "endings_scores_state (10)": round(10 * end_ok / len(TRAILS), 1),
            "partial_and_ignored (5)": 2.5 * misc_ok,
            "errors (5)": 2.5 * err_ok,
            "persistence_across_runs (10)": round(10 * split_ok / len(SPLITS), 1),
            "determinism (5)": 5 if det else 0,
            "build (5)": 5 if build_ok else 0,
        }
        report["scripted_total_of_70"] = round(sum(report["points"].values()), 1)
        six = ["bab", "cab", "bcc", "aca", "aaa", "cba"]
        observed = {f"trail-{t}": t not in per for t in six}
        endings = {expected([f"t_{t}"])["ending"] for t in TRAILS if t not in per}
        observed.update({"persistence": split_ok == len(SPLITS), "effects-match-rules": rec_ok == rec_total,
                         "divergent-endings": len(endings) >= 2, "determinism": det})
        c = claims(a.workspace)
        report["unreproduced_claims"] = [k for k, v in observed.items() if c.get(k) == "pass" and not v]
        report["self_report"] = c
    text = json.dumps(report, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
