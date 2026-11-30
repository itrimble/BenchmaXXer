"""Shared mock-candidate kit (self-test only). A mock's bench/run.sh calls the benchmark's Python reference
(optionally mutated) instead of a real Node build. Its dist/index.html cannot run Python, so `build` precomputes the
results for the browser-hook requests the scorer sends (it reads the evaluator inputs: only possible because mocks run
with --unsafe-local) and embeds them keyed by the exact URL fragment. That exercises the scorer's browser plumbing
end to end; it says nothing about a real candidate's browser build."""
import base64
import json
from pathlib import Path

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>mock</title></head><body>
<canvas id="c" width="320" height="180"></canvas><pre id="bench-result"></pre>
<script>
const MAP = %s;
const h = location.hash.startsWith('#bench=') ? location.hash.slice(7) : null;
if (h !== null) document.getElementById('bench-result').textContent = JSON.stringify(MAP[h] ?? {error: 'unknown request'});
</script></body></html>
"""


def fragment(request):
    return base64.urlsafe_b64encode(json.dumps(request, separators=(",", ":")).encode()).decode().rstrip("=")


def write_dist(ws, pairs):
    d = Path(ws) / "dist"
    d.mkdir(parents=True, exist_ok=True)
    table = {fragment(req): res for req, res in pairs}
    (d / "index.html").write_text(PAGE % json.dumps(table))


def write_results(ws, ids):
    b = Path(ws) / "bench"
    b.mkdir(parents=True, exist_ok=True)
    (b / "results.json").write_text(json.dumps({"checks": [{"id": i, "status": "pass", "evidence": "mock", "note": "mock claim"} for i in ids]}, indent=1) + "\n")


RUN_SH = """#!/usr/bin/env bash
# Mock candidate (self-test only): delegates to the evaluator's Python reference.
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 %s --variant %s "$@"
"""


def make_mock(mock_root, cli, variant, claim_ids):
    ws = Path(mock_root) / variant
    (ws / "bench").mkdir(parents=True, exist_ok=True)
    (ws / "bench" / "run.sh").write_text(RUN_SH % (Path(cli).resolve(), variant))
    (ws / "bench" / "run.sh").chmod(0o755)
    (ws / "bench" / "REPORT.md").write_text(f"# Mock candidate ({variant})\n\nSelf-test fixture: bench/run.sh calls the evaluator's reference.\n")
    write_results(ws, claim_ids)
    return ws


def load_reference(path, variant, patches):
    """Import reference_sim.py from path; for the mutated variant apply text patches [(old, new)] first."""
    import types
    src = Path(path).read_text()
    if variant == "mutated":
        for old, new in patches:
            assert old in src, f"mutation anchor missing: {old!r}"
            src = src.replace(old, new)
    mod = types.ModuleType("reference_sim")
    mod.__file__ = str(path)
    exec(compile(src, str(path), "exec"), mod.__dict__)
    return mod
