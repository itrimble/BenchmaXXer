#!/usr/bin/env python3
"""Hidden scorer for benchmarks/character-voice (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
Checks dialogue/graph.json (structure vs the task's graph, fact tokens, consistency), runs `bench/run.sh talk` and
`validate` inside the sandbox image (sandbox.py) on hidden paths and broken graphs, and compares steps and captions
with reference_dialogue.py. Scores the scripted 70 of 100; staying in character (20, blind audition, includes any
audio) and evidence (10) are judged and reported as "manual".
"""
import argparse
import copy
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference_dialogue as ref  # noqa: E402
from sandbox import Sandbox, add_args, claims, copy_workspace, read_json  # noqa: E402

MANUAL = {"in_character_blind_audition": 20, "evidence": 10}
PATHS = ["p1", "p2", "p3", "p4", "p5", "p_invalid", "p_after_end"]
SPLITS = ["s1", "s2"]
GRAPHS = ["valid", "bad_target", "no_fallback", "missing_return", "dup_orphan"]


def inp(name):
    return json.loads((HERE / "inputs" / f"{name}.json").read_text())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    add_args(ap)
    a = ap.parse_args()
    box = Sandbox(a.image, a.unsafe_local)
    box.require("character-voice", a.out, MANUAL)
    report = {"benchmark": "character-voice", "checks": {}, "points": {}, "manual": MANUAL}
    with tempfile.TemporaryDirectory(prefix="voice-score-") as tmp:
        ws = Path(tmp) / "ws"
        copy_workspace(a.workspace, ws)
        # the candidate's graph is data: read it before any candidate code runs
        graph = read_json(ws / "dialogue" / "graph.json", root=ws)
        graph = graph if isinstance(graph, dict) else {"start": None, "nodes": []}
        struct_ok = ref.structure(graph) == ref.structure(ref.SKELETON)
        missing, wrong, long_ = ref.content_problems(graph) if struct_ok or graph["nodes"] else (["no graph"], [], [])
        report["checks"]["graph"] = {"structure_matches_task": struct_ok, "missing_fact_tokens": missing[:10],
                                     "inconsistent_tokens": wrong[:10], "over_long_lines": long_[:10]}
        code, log = box.run(ws, ["bash", "bench/run.sh", "build"], a.timeout * 2)
        build_ok = code == 0
        report["checks"]["build"] = {"pass": build_ok, "log": log[-600:]}

        def talk(name, save_dir, out_name=None):
            out = f".bench-out/{out_name or name}"
            code, _ = box.run(ws, ["bash", "bench/run.sh", "talk", "@IN", out, save_dir], a.timeout,
                              inp=HERE / "inputs" / f"{name}.json")
            r, c = ws / out / "result.json", ws / out / "captions.json"
            return read_json(r), read_json(c), (r.read_bytes() + c.read_bytes() if r.exists() and c.exists() else None)

        def expected(names):
            saves, st = {}, None
            for n in names:
                d = inp(n)
                st = copy.deepcopy(saves[d["load"]]) if "load" in d else None
                st = ref.talk(ref.SKELETON, d["choices"], st)
                if "save" in d:
                    saves[d["save"]] = copy.deepcopy(st)
            return ref.result(st), ref.captions(graph, st["steps"])

        steps_ok = caps_ok = 0
        per, raw = {}, {}
        for name in PATHS:
            want_r, want_c = expected([name])
            got_r, got_c, data = talk(name, f".bench-out/saves-{name}")
            raw[name] = data
            s_ok, c_ok = got_r == want_r, got_c == want_c
            steps_ok, caps_ok = steps_ok + s_ok, caps_ok + c_ok
            per[name] = {"result_ok": s_ok, "captions_ok": c_ok}
            if not s_ok:
                per[name]["got_ending"] = (got_r or {}).get("ending")
                per[name]["want_ending"] = want_r["ending"]
            if not c_ok and isinstance(got_c, dict):
                gl, wl = got_c.get("lines") or [], want_c["lines"]
                bad = next((i for i in range(len(wl)) if i >= len(gl) or gl[i] != wl[i]), None)
                per[name]["first_caption_difference"] = {"got": gl[bad] if bad is not None and bad < len(gl) else None,
                                                         "want": wl[bad] if bad is not None else None}
        split_ok = 0
        for s in SPLITS:
            want_r, want_c = expected([f"{s}_a", f"{s}_b"])
            talk(f"{s}_a", f".bench-out/saves-{s}")
            got_r, got_c, _ = talk(f"{s}_b", f".bench-out/saves-{s}")
            ok = got_r == want_r and got_c == want_c
            split_ok += ok
            per[s] = {"split_ok": ok}
        report["checks"]["paths"] = per
        val_ok = 0
        vals = {}
        for g in GRAPHS:
            out = f".bench-out/validate-{g}"
            code, _ = box.run(ws, ["bash", "bench/run.sh", "validate", "@IN", out], a.timeout,
                              inp=HERE / "inputs" / "graphs" / f"{g}.json")
            got = read_json(ws / out / "validation.json") or {}
            want = ref.validate(json.loads((HERE / "inputs" / "graphs" / f"{g}.json").read_text()))
            ok = got.get("errors") == want and got.get("ok") == (not want)
            val_ok += ok
            vals[g] = {"ok": ok, "got": got.get("errors"), "want": want}
        report["checks"]["validate"] = vals
        again = talk("p4", ".bench-out/saves-p4-again", "p4-again")[2]
        det = raw.get("p4") is not None and again == raw["p4"]
        report["checks"]["determinism"] = det
        report["points"] = {
            "engine_results (20)": round(20 * steps_ok / len(PATHS), 1),
            "captions (10)": round(10 * caps_ok / len(PATHS), 1),
            "graph_structure (5)": 5 if struct_ok else 0,
            "fact_tokens_and_length (5)": 5 if struct_ok and not missing and not long_ else 0,
            "consistency (5)": 5 if struct_ok and not wrong else 0,
            "validator (10)": 2 * val_ok,
            "replay_after_reload (5)": 2.5 * split_ok,
            "determinism (5)": 5 if det else 0,
            "build (5)": 5 if build_ok else 0,
        }
        report["scripted_total_of_70"] = round(sum(report["points"].values()), 1)
        observed = {f"path-{i}": per[f"p{i}"]["result_ok"] and per[f"p{i}"]["captions_ok"] for i in range(1, 6)}
        observed.update({"clue-consistency": struct_ok and not missing and not wrong,
                         "branch-readiness": val_ok == len(GRAPHS),
                         "caption-alignment": caps_ok == len(PATHS),
                         "replay-after-reload": split_ok == len(SPLITS), "determinism": det})
        c = claims(a.workspace)
        report["unreproduced_claims"] = [k for k, v in observed.items() if c.get(k) == "pass" and not v]
        report["self_report"] = c
    text = json.dumps(report, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
