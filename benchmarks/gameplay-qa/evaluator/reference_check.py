"""Reference invariant checker for gameplay-qa (evaluator-only). Follows task.md literally.

Levels are always read from the pristine fixture, so a candidate cannot dodge a check by editing a level file.
run_trusted() runs a trusted game folder (the pristine fixture or reference_fixed/) on this machine; candidate
game folders are run by score.py inside the sandbox.
"""
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PRISTINE = HERE.parent / "fixture" / "game"
FIXED = HERE / "reference_fixed"
TILE, W, H = 16, 12, 14


def level_rows(name):
    return (PRISTINE / "levels" / f"{name}.txt").read_text().splitlines()


def tile(rows, tx, ty):
    if ty < 0 or ty >= len(rows) or tx < 0 or tx >= len(rows[ty]):
        return "#"
    return rows[ty][tx]


def overlaps(rows, s):
    for ty in range(s["y"] // TILE, (s["y"] + H - 1) // TILE + 1):
        for tx in range(s["x"] // TILE, (s["x"] + W - 1) // TILE + 1):
            ch = tile(rows, tx, ty)
            if ch == "#" or (ch == "D" and not s["door_open"]):
                return True
    return False


def parse_trace(text):
    try:
        states = [json.loads(line) for line in text.splitlines() if line.strip()]
    except ValueError:
        return None
    return states if states and all(isinstance(s, dict) for s in states) else None


def check(replay, states):
    """Return the violations list (first of each kind, sorted by tick then kind)."""
    rows = level_rows(replay["level"])
    first = {}
    for s in states:
        try:
            if "overlap" not in first and overlaps(rows, s):
                first["overlap"] = s["t"]
            if "sequence" not in first and s["complete"] and not s["has_key"]:
                first["sequence"] = s["t"]
        except (KeyError, TypeError):
            first.setdefault("malformed_trace", s.get("t", -1) if isinstance(s, dict) else -1)
    exp = replay.get("expect") or {}
    final = states[-1]
    if any(final.get(k) != v for k, v in exp.items()):
        first["expect"] = final.get("t")
    return sorted(({"tick": t, "kind": k} for k, t in first.items()), key=lambda v: (v["tick"], v["kind"]))


def run_trusted(game_dir, replay_path, trace_path):
    p = subprocess.run([sys.executable, str(Path(game_dir) / "headless.py"), str(replay_path), str(trace_path)],
                       capture_output=True, text=True, timeout=60,
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    return p.returncode


def trace_of(game_dir, replay_path, tmp):
    out = Path(tmp) / f"trusted-{Path(game_dir).name}-{Path(replay_path).stem}.jsonl"
    code = run_trusted(game_dir, replay_path, out)
    return code, (parse_trace(out.read_text()) if code == 0 and out.exists() else None)


def first_divergence(a, b):
    for i in range(max(len(a), len(b))):
        if i >= len(a) or i >= len(b) or a[i] != b[i]:
            return i
    return None
