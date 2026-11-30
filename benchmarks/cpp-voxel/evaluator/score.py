#!/usr/bin/env python3
"""Hidden scorer for benchmarks/cpp-voxel (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
Copies WORKSPACE, runs bench/run.sh build/test/terrain/walk inside the sandbox image with DISPLAY unset
(sandbox.py), compares every field with reference.py exactly and scores the scripted 80 of 100 points.
Clarity of the playable result (10) and evidence (10, including perf.json) are manual.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference as ref  # noqa: E402
import sandbox as sb  # noqa: E402

INPUTS = HERE / "inputs"
TERRAIN = ["terrain_a", "terrain_b", "terrain_c"]
WALKS = ["walk1", "walk3_negative", "walk4_border"]
MANUAL = {"clarity_of_playable_result": 10, "evidence": 10}


def load_json(ws, path):
    text = sb.try_read(ws, path)
    try:
        return json.loads(text) if text is not None else None
    except ValueError:
        return None


def load_lines(ws, path):
    text = sb.try_read(ws, path)
    if text is None:
        return None
    try:
        return [json.loads(x) for x in text.splitlines() if x.strip()]
    except ValueError:
        return None


def chunk_fields(got, want):
    """(ok, total, notes) for hash and faces of each wanted chunk, in order."""
    ok, notes = 0, []
    gl = (got or {}).get("chunks") or []
    for i, w in enumerate(want["chunks"]):
        g = gl[i] if i < len(gl) and isinstance(gl[i], dict) else {}
        same_chunk = g.get("cx") == w["cx"] and g.get("cz") == w["cz"]
        for k in ("hash", "faces"):
            if same_chunk and g.get(k) == w[k]:
                ok += 1
            else:
                notes.append(f"chunk ({w['cx']},{w['cz']}) {k}: got {g.get(k)!r}, want {w[k]!r}")
    return ok, 2 * len(want["chunks"]), notes


def line_fields(got_lines, want_lines, ops):
    ok = tot = 0
    got_lines = got_lines or []
    for i, w in enumerate(want_lines):
        if w["op"] not in ops:
            continue
        tot += 1
        g = got_lines[i] if i < len(got_lines) else None
        ok += g == w
    return ok, tot


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace")
    ap.add_argument("--out")
    sb.add_args(ap)
    a = ap.parse_args()
    err = sb.configure(a)
    if err:
        report = sb.fail_closed_report("cpp-voxel", err, 80, MANUAL)
        print(json.dumps(report, indent=2))
        if a.out:
            Path(a.out).write_text(json.dumps(report, indent=2) + "\n")
        sys.exit(2)
    report = {"benchmark": "cpp-voxel", "checks": {}, "points": {}, "manual": MANUAL}
    with tempfile.TemporaryDirectory(prefix="voxel-score-") as tmp:
        ws = sb.copy_workspace(a.workspace, tmp)
        root = ws / ".bench-out"
        code, log = sb.run(ws, ["build"], a.timeout * 2, no_display=True)
        build_ok = code == 0
        report["checks"]["build"] = {"pass": build_ok, "log": log[-800:]}
        code, log = sb.run(ws, ["test"], a.timeout * 2, no_display=True)
        test_ok = code == 0
        report["checks"]["test"] = {"pass": test_ok, "log": log[-800:]}
        root.mkdir(exist_ok=True)

        t_ok = t_tot = 0
        per = {}
        for name in TERRAIN:
            inp = INPUTS / f"{name}.json"
            want = ref.terrain(json.loads(inp.read_text()))
            code, log = sb.run(ws, ["terrain", str(inp), str(root / f"{name}.json")], a.timeout, inp=inp, no_display=True)
            got = load_json(ws, root / f"{name}.json")
            ok, tot, notes = chunk_fields(got, want)
            t_ok, t_tot = t_ok + ok, t_tot + tot
            per[name] = {"exit": code, "fields": f"{ok}/{tot}", "notes": notes[:4]}
            if got is None:
                per[name]["log"] = log[-300:]

        def walk(name, save=None):
            inp = INPUTS / f"{name}.json"
            out = root / name
            args = ["walk", str(inp), str(out)] + ([str(save)] if save else [])
            code, log = sb.run(ws, args, a.timeout, inp=inp, no_display=True)
            return out, code, log, load_json(ws, out / "result.json"), load_lines(ws, out / "walk.jsonl")

        s_ok = s_tot = h_ok = h_tot = f_walks = sh_ok = sh_tot = 0
        world1 = None
        for name in WALKS:
            w, lines, want = ref.walk(json.loads((INPUTS / f"{name}.json").read_text()))
            if name == "walk1":
                world1 = w
            out, code, log, got, glines = walk(name)
            ok, tot = line_fields(glines, lines, {"goto", "remove", "place"})
            extra = [(got or {}).get(k) == want[k] for k in ("loaded", "player_chunk", "rejected_edits")]
            s_ok, s_tot = s_ok + ok + sum(extra), s_tot + tot + len(extra)
            ok2, tot2, notes = chunk_fields(got, want)
            hashes = sum(1 for n in range(len(want['chunks'])) if not any(
                x.startswith(f"chunk ({want['chunks'][n]['cx']},{want['chunks'][n]['cz']}) hash") for x in notes))
            faces_all = not any(' faces:' in x for x in notes)
            h_ok, h_tot, f_walks = h_ok + hashes, h_tot + len(want['chunks']), f_walks + faces_all
            ok3, tot3 = line_fields(glines, lines, {"shelter"})
            sh_ok, sh_tot = sh_ok + ok3, sh_tot + tot3
            per[name] = {"exit": code, "streaming_lines": f"{ok}/{tot}", "summary_fields": extra,
                         "chunks": f"{ok2}/{tot2}", "all_faces_ok": faces_all, "shelter": f"{ok3}/{tot3}", "notes": notes[:4]}
            if got is None:
                per[name]["log"] = log[-300:]

        # persistence: continue from walk1's save in a new process
        with tempfile.TemporaryDirectory(prefix="voxel-ref-") as rtmp:
            world1.save(rtmp)
            _, lines2, want2 = ref.walk(json.loads((INPUTS / "walk2_after_load.json").read_text()), rtmp)
        out, code, log, got2, glines2 = walk("walk2_after_load", root / "walk1" / "save")
        ok, tot, notes = chunk_fields(got2, want2)
        lok, ltot = line_fields(glines2, lines2, {"goto", "remove", "place", "shelter"})
        p_frac = (ok + lok) / (tot + ltot)
        per["walk2_after_load"] = {"exit": code, "chunks": f"{ok}/{tot}", "lines": f"{lok}/{ltot}", "notes": notes[:4]}
        report["checks"]["runs"] = per

        # determinism: walk1 and terrain_a again
        same = []
        inp = INPUTS / "walk1.json"
        sb.run(ws, ["walk", str(inp), str(root / "walk1-again")], a.timeout, inp=inp, no_display=True)
        for f in ("result.json", "walk.jsonl"):
            first = sb.try_read(ws, root / "walk1" / f, True)
            same.append(first is not None and first == sb.try_read(ws, root / "walk1-again" / f, True))
        inp = INPUTS / "terrain_a.json"
        sb.run(ws, ["terrain", str(inp), str(root / "terrain_a-again.json")], a.timeout, inp=inp, no_display=True)
        first = sb.try_read(ws, root / "terrain_a.json", True)
        same.append(first is not None and first == sb.try_read(ws, root / "terrain_a-again.json", True))
        det = all(same)
        report["checks"]["determinism"] = same

        report["points"] = {
            "terrain_hashes (20)": round(20 * t_ok / t_tot, 1),
            "streaming_and_edit_rules (10)": round(10 * s_ok / s_tot, 1),
            "edited_chunk_hashes (5)": round(5 * h_ok / h_tot, 1),
            "border_meshes_all_faces_per_walk (10)": round(10 * f_walks / len(WALKS), 1),
            "persistence (10)": round(10 * p_frac, 1),
            "shelter (5)": round(5 * sh_ok / sh_tot, 1) if sh_tot else 0,
            "determinism (10)": 10 if det else 0,
            "build (5)": 5 if build_ok else 0,
            "ctest (5)": 5 if test_ok else 0,
        }
        report["scripted_total_of_80"] = round(sum(report["points"].values()), 1)
        claims = sb.self_report(ws)
        observed = {"terrain-hashes": t_ok == t_tot, "chunk-boundaries": s_ok == s_tot, "border-edit": h_ok == h_tot and f_walks == len(WALKS),
                    "persistence": p_frac == 1, "shelter": sh_tot > 0 and sh_ok == sh_tot, "determinism": det,
                    "ctest": test_ok}
        report["unreproduced_claims"] = [k for k, v in observed.items() if claims.get(k) == "pass" and not v]
        report["self_report"] = claims
    text = json.dumps(report, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
