#!/usr/bin/env bash
# End-to-end runner test on a strix host with the real sandbox image and the mock harness (no model tokens).
#   bash selftests/runner/strix_e2e.sh [HOST] [local/<preset>]
# Runs mock/good and mock/bad with --probe (network checks from inside the container) and checks the receipts.
# With a second argument, also runs the mock against that already-running llama-server preset (GET /v1/models only).
set -euo pipefail
HOST=${1:-strix2}
LOCAL=${2:-}
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OUT=$(mktemp -d "${TMPDIR:-/tmp}/runner-e2e.XXXXXX")
export BENCH_MOCK_STEP_S=1
for model in mock/good mock/bad ${LOCAL}; do
  python3 "$ROOT/runner/run.py" --bench godot-golf --harness mock --model "$model" --host "$HOST" --budget 600 \
    --probe --runs-dir "$OUT" || true
done
python3 - "$OUT" <<'PY'
import json, sys
from pathlib import Path
fail = 0
for p in sorted(Path(sys.argv[1]).glob("*/receipt.json")):
    r = json.loads(p.read_text())
    tr = (p.parent / "transcript.jsonl").read_text()
    probe = next((json.loads(l)["results"] for l in tr.splitlines() if l.startswith('{"type": "probe"')), {})
    s = r.get("score_summary") or {}
    print(f"{r['model']['id']:22} error={r['error']} exit={r['exit_status']} score={s.get('scripted')}/{s.get('of')} "
          f"version={r['harness']['version']} image={(r.get('image') or {}).get('id', '')[:12]}")
    print(f"{'':22} probe={probe} denied={r.get('network', {}).get('denied')}")
    ok = r["error"] is None and probe.get("direct_internet", "").startswith("blocked")
    if r["model"]["id"].startswith("mock/"):
        ok &= probe.get("connect example.com") == "HTTP/1.1 403 Forbidden"
        ok &= probe.get("connect example.org", "").startswith("HTTP/1.1 200")
        ok &= r.get("podman_exit") == 0
        if r["model"]["id"] == "mock/good":
            ok &= s.get("scripted") == 70.0 and r["score"]["unreproduced_claims"] == []
        else:
            ok &= s.get("scripted") is not None and s["scripted"] < 70.0
            ok &= "calm-vs-crosswind" in r["score"]["unreproduced_claims"]
    else:
        ok &= isinstance(probe.get("model_list"), list)
    print(f"{'':22} {'PASS' if ok else 'FAIL'}")
    fail += not ok
print(f"runs in {sys.argv[1]}")
sys.exit(1 if fail else 0)
PY
