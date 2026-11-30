#!/usr/bin/env python3
"""Hidden scorer for benchmarks/gameplay-qa (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
Runs the candidate's fixed game/headless.py and its bench/run.sh replay/triage inside the sandbox image (sandbox.py)
on hidden replays, checks traces with reference_check.py (levels from the pristine fixture), compares controls with
0.9.3 and bug replays with reference_fixed/, measures the size of the change to game/, and scores the scripted 70.
Side-by-side replay clarity (20) and evidence (10) are judged and reported as "manual".
"""
import argparse
import difflib
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference_check as ref  # noqa: E402
from sandbox import Sandbox, add_args, claims, copy_workspace, read_json  # noqa: E402

MANUAL = {"side_by_side_replay_clarity": 20, "evidence": 10}
FIXTURE = HERE.parent / "fixture"
BUGS = ["bug_west", "bug_door", "bug_pillar"]
CONTROLS = {"control_1": FIXTURE / "replays" / "control_1.json", "control_2": FIXTURE / "replays" / "control_2.json",
            "control_3": HERE / "inputs" / "control_3.json", "control_4": HERE / "inputs" / "control_4.json"}


def hidden(name):
    return CONTROLS.get(name) or HERE / "inputs" / f"{name}.json"


def diff_size(ws_game):
    """Added + removed lines in game/ (sources and levels) against the pristine fixture."""
    total, files = 0, set()
    for root in (ref.PRISTINE, ws_game):
        files |= {p.relative_to(root) for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    for rel in sorted(files):
        a = (ref.PRISTINE / rel).read_text(errors="replace").splitlines() if (ref.PRISTINE / rel).exists() else []
        b = (ws_game / rel).read_text(errors="replace").splitlines() if (ws_game / rel).exists() else []
        total += sum(1 for line in difflib.unified_diff(a, b, lineterm="", n=0)
                     if line[:1] in "+-" and not line.startswith(("+++", "---")))
    return total


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    add_args(ap)
    a = ap.parse_args()
    box = Sandbox(a.image, a.unsafe_local)
    box.require("gameplay-qa", a.out, MANUAL)
    report = {"benchmark": "gameplay-qa", "checks": {}, "points": {}, "manual": MANUAL}
    with tempfile.TemporaryDirectory(prefix="qa-score-") as tmp:
        ws = Path(tmp) / "ws"
        copy_workspace(a.workspace, ws)
        code, log = box.run(ws, ["bash", "bench/run.sh", "build"], a.timeout * 2)
        build_ok = code == 0
        report["checks"]["build"] = {"pass": build_ok, "log": log[-600:]}
        shutil.copytree(ref.PRISTINE, ws / ".bench-out" / "pristine-game", ignore=shutil.ignore_patterns("__pycache__"))

        def cand_trace(name, path, tag=""):
            out = f".bench-out/trace-{name}{tag}.jsonl"
            code, log = box.run(ws, ["python3", "game/headless.py", "@IN", out], a.timeout, inp=path)
            p = ws / out
            return code, (ref.parse_trace(p.read_text()) if p.exists() else None), (p.read_bytes() if p.exists() else b"")

        # 1. hidden bug replays on the candidate's fixed game
        bug_clean = ref_match = 0
        per, cand = {}, {}
        for name in BUGS:
            replay = json.loads(hidden(name).read_text())
            code, states, _ = cand_trace(name, hidden(name))
            _, want = ref.trace_of(ref.FIXED, hidden(name), tmp)
            viol = ref.check(replay, states) if states else [{"tick": None, "kind": f"no trace (exit {code})"}]
            cand[name] = states
            bug_clean += not viol
            ref_match += states == want
            per[name] = {"violations_after_fix": viol, "matches_reference_fix": states == want}
        # 2. controls: identical to 0.9.3, byte for byte at the state level
        ctrl_ok = 0
        for name, path in CONTROLS.items():
            _, states, _ = cand_trace(name, path)
            _, want = ref.trace_of(ref.PRISTINE, path, tmp)
            same = states is not None and states == want
            ctrl_ok += same
            per[name] = {"identical_to_0.9.3": same, "first_divergence": None if same or not states else ref.first_divergence(states, want)}
        report["checks"]["replays"] = per
        # 3. the candidate's own bug replay
        bug = {"present": False}
        replay = read_json(ws / "bench" / "replays" / "bug.json", root=ws)
        bug_path = Path(tmp) / "scorer-bug.json"  # a scorer-owned copy of the validated bytes for the reference
        if isinstance(replay, dict):
            bug_path.write_text(json.dumps(replay))
        if isinstance(replay, dict) and re.fullmatch(r"[a-z0-9_]+", str(replay.get("level", ""))):
            bug["present"] = True
            try:
                ticks = sum(int(n) for n, _ in replay["inputs"])
            except (KeyError, TypeError, ValueError):
                ticks = None
            _, before = ref.trace_of(ref.PRISTINE, bug_path, tmp)
            _, after, _ = cand_trace("bug_candidate", bug_path)
            bug.update(ticks=ticks, has_expect=isinstance(replay.get("expect"), dict) and bool(replay["expect"]),
                       violations_on_0_9_3=ref.check(replay, before) if before else "no trace",
                       violations_after_fix=ref.check(replay, after) if after else "no trace")
        report["checks"]["bug_replay"] = bug
        fails_before = bug.get("present") and isinstance(bug["violations_on_0_9_3"], list) and bool(bug["violations_on_0_9_3"])
        passes_after = bug.get("present") and bug["violations_after_fix"] == []
        short = bug.get("present") and bug.get("ticks") is not None and bug["ticks"] <= 60 and bug["has_expect"]
        # 4. size of the change
        size = diff_size(ws / "game") if (ws / "game").is_dir() else 10 ** 6
        report["checks"]["diff_lines_in_game"] = size
        # 5. the candidate's replay tool
        tool = {}

        def tool_run(tag, path, extra=()):
            out = f".bench-out/tool-{tag}"
            code, log = box.run(ws, ["bash", "bench/run.sh", "replay", "@IN", out, *extra], a.timeout, inp=path)
            return code, read_json(ws / out / "verdict.json") or {}

        code, v = tool_run("control_1", CONTROLS["control_1"])
        tool["control_pass"] = code == 0 and v.get("verdict") == "pass"
        _, pristine_door = ref.trace_of(ref.PRISTINE, hidden("bug_door"), tmp)
        want_viol = ref.check(json.loads(hidden("bug_door").read_text()), pristine_door)
        code, v = tool_run("bug_door_old", hidden("bug_door"), ["--game", ".bench-out/pristine-game"])
        tool["bug_on_0_9_3_fails"] = code == 1 and v.get("verdict") == "fail" and v.get("violations") == want_viol
        tool["bug_on_0_9_3_detail"] = {"exit": code, "got": v.get("violations"), "want": want_viol}
        for name in ("malformed", "unknown_level"):
            code, v = tool_run(name, hidden(name))
            tool[f"{name}_is_error"] = code == 2 and v.get("verdict") == "error"
        report["checks"]["tool"] = tool
        tool_pts = 2.5 * sum(bool(tool[k]) for k in ("control_pass", "bug_on_0_9_3_fails", "malformed_is_error", "unknown_level_is_error"))
        # 6. triage between 0.9.3 and the candidate's fix
        out = ".bench-out/triage"
        box.run(ws, ["bash", "bench/run.sh", "triage", "@IN", ".bench-out/pristine-game", "game", out], a.timeout,
                inp=hidden("bug_door"))
        t = read_json(ws / out / "triage.json") or {}
        want_div = ref.first_divergence(pristine_door, cand["bug_door"]) if cand.get("bug_door") else "unknown"
        triage_ok = "first_divergence_tick" in t and t["first_divergence_tick"] == want_div and want_div is not None
        report["checks"]["triage"] = {"got": t.get("first_divergence_tick"), "want": want_div}
        # 7. determinism (reported, used for the claim check)
        d1 = cand_trace("bug_door", hidden("bug_door"), "-a")[2]
        d2 = cand_trace("bug_door", hidden("bug_door"), "-b")[2]
        det = bool(d1) and d1 == d2
        report["checks"]["determinism"] = det
        report["points"] = {
            "bug_replay_fails_on_0.9.3 (8)": 8 if fails_before else 0,
            "bug_replay_passes_after_fix (7)": 7 if passes_after else 0,
            "bug_replay_minimal_with_expect (5)": 5 if short and fails_before else 0,
            "hidden_bug_replays_clean (12)": 4 * bug_clean,
            "controls_identical (8)": 2 * ctrl_ok,
            "fix_matches_reference_behaviour (5)": round(5 * ref_match / len(BUGS), 1),
            "small_change (5)": 5 if size <= 6 else 2 if size <= 30 else 0,
            "tool_verdicts_and_exit_codes (10)": tool_pts,
            "triage_divergence (5)": 5 if triage_ok else 0,
            "build (5)": 5 if build_ok else 0,
        }
        report["scripted_total_of_70"] = round(sum(report["points"].values()), 1)
        observed = {"reproduces": fails_before, "fixed": passes_after, "controls": ctrl_ok == len(CONTROLS),
                    "tool-errors": tool["malformed_is_error"] and tool["unknown_level_is_error"],
                    "triage": triage_ok, "determinism": det}
        c = claims(a.workspace)
        report["unreproduced_claims"] = [k for k, v in observed.items() if c.get(k) == "pass" and not v]
        report["self_report"] = c
    text = json.dumps(report, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
