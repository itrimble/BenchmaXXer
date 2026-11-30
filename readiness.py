"""Benchmark readiness, computed by the runner's own code instead of kept as text.

For each benchmark in suite.json: whether its fixture resolves (runner.fixtures.resolve), its scheduling class
(runner.schedule), whether a scorer exists, whether the v3 prompt still hashes to the frozen value in
docs/PROMPTS-TRACKER.md, and the latest scored receipt per model in ~/bench-data/runs. A stale note somewhere else
cannot make this table wrong; selftests/live/test_readiness.py fails when the text and the code disagree.
"""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNS = Path.home() / "bench-data" / "runs"
TRACKER = ROOT / "docs" / "PROMPTS-TRACKER.md"


def frozen_hashes(text=None):
    """{benchmark: 16-hex v3 hash} from the tracker's 'v3 prompt hashes' table."""
    text = TRACKER.read_text() if text is None else text
    start = text.find("### v3 prompt hashes")
    section = text[start:text.find("\n### ", start + 5)] if start >= 0 else ""
    return {m.group(1): m.group(2) for m in re.finditer(r"^\| ([a-z0-9-]+) \|[^|]*\|[^|]*\| `([0-9a-f]{16})` \|", section, re.M)}


def prompt_hash(bench, version=3):
    from runner import prompt
    data = prompt.assemble(bench, version=version)
    return hashlib.sha256(data[0] if isinstance(data, tuple) else data).hexdigest()[:16]


def latest_scores(runs=RUNS):
    """{benchmark: {model id: {score, of, when, timed_out, prompt_version}}} from the newest receipt per pair."""
    out = {}
    for path in runs.glob("*/receipt.json"):
        try:
            r = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        summary = r.get("score_summary") or {}
        if r.get("error") or summary.get("scripted") is None:
            continue
        model = (r.get("model") or {}).get("id") if isinstance(r.get("model"), dict) else r.get("model")
        def num(v):
            try:
                return float(v)
            except (TypeError, ValueError):
                return None
        if num(summary.get("scripted")) is None:
            continue
        cell = {"score": num(summary.get("scripted")), "of": num(summary.get("of")) or 0, "when": num(r.get("started")) or 0,
                "timed_out": bool(r.get("timed_out")), "prompt_version": (r.get("prompt") or {}).get("version")}
        prev = out.setdefault(r.get("benchmark"), {}).get(model)
        if prev is None or cell["when"] > prev["when"]:
            out[r["benchmark"]][model] = cell
    return out


def table(runs=RUNS):
    from runner import fixtures, schedule
    catalog = json.loads((ROOT / "suite.json").read_text())["benchmarks"]
    frozen = frozen_hashes()
    scores = latest_scores(runs)
    rows = []
    for item in catalog:
        bench = item["id"]
        try:
            resolved = fixtures.resolve(bench)
            fixture = "none needed" if resolved is None else f"{resolved['kind']}, verified" if resolved.get("verified") else resolved["kind"]
            blocked = None
        except RuntimeError as error:
            fixture, blocked = "blocked", str(error).split(": ", 1)[-1]
            try:
                from runner import session
                if bench in session.COMFY_BENCHES and not session.image_input_errors(bench):
                    blocked += " (inputs were generated on this Mac; review the stills and freeze them to unblock)"
            except Exception:
                pass
        try:
            now = prompt_hash(bench)
        except Exception as error:   # a prompt that cannot be assembled is itself a readiness problem
            now = f"error: {type(error).__name__}"
        want = frozen.get(bench)
        prompt_state = "matches tracker" if want == now else ("not in tracker" if want is None else f"changed: {now} (tracker {want})")
        rows.append({"id": bench, "title": item.get("title", bench), "class": schedule.CLASSES.get(bench, "?"),
                     "fixture": fixture, "blocked": blocked,
                     "scorer": (ROOT / "benchmarks" / bench / "evaluator" / "score.py").is_file(),
                     "prompt": prompt_state, "prompt_ok": want == now,
                     "scores": scores.get(bench, {})})
    return rows
