#!/usr/bin/env bash
# Local checks for the manual's serve path. No SSH, no model load, no GPU job.
set -euo pipefail

suite=$(cd -- "$(dirname -- "$0")/../.." && pwd)
bosgame=${BOSGAME_ROOT:-$HOME/projects/bosgame}
webui=${WEBUI_ROOT:-$HOME/projects/aibenchmarksuite-fixtures-judging}

python3 -m py_compile "$suite/bench.py" "$suite/library.py" "$suite/fleet.py" "$suite/probe_host.py"
bash -n "$suite/scripts/host-prep.sh"
bash -n "$suite/docs/manual/build-manual.sh"
bash -n "$bosgame/guide/setup-fleet.sh"
bash -n "$bosgame/guide/scripts/model-serve.sh"
bash -n "$bosgame/guide/scripts/rpc.sh"
bash -n "$bosgame/guide/scripts/halogen-serve.sh"
python3 -m py_compile "$bosgame/guide/scripts/fleet_inventory.py"

python3 - "$bosgame" "$suite" "$webui" << 'PY'
import sys
from pathlib import Path

bosgame, suite, webui = map(Path, sys.argv[1:4])
needle = "ttm.pages_limit=31457280"
for path in (bosgame / "guide/scripts/m5-ai.sh", bosgame / "guide/index.html"):
    if needle not in path.read_text():
        raise SystemExit(f"missing {needle} in {path}")
print(f"ok {needle} in m5-ai.sh and guide/index.html")

banned = "GGML_CUDA_ENABLE_UNIFIED_MEMORY"
bind = "0.0.0.0"
serve = [
    bosgame / "guide/scripts/model-serve.sh",
    bosgame / "guide/models/presets.tsv",
    bosgame / "guide/scripts/halogen-serve.sh",
    suite / "fleet.py",
    webui / "fleet.py",
]
for path in serve:
    text = path.read_text()
    if banned in text:
        raise SystemExit(f"{banned} is set in {path}")
    if bind in text:
        raise SystemExit(f"{bind} appears in {path}")
print("ok serve path has no unified-memory switch and no 0.0.0.0 bind")

manual = suite / "docs/manual"
for path in list((manual / "src").glob("*.md")) + [manual / "render_figures.py", manual / "manual.css"]:
    if "169.254" in path.read_text():
        raise SystemExit(f"link-local address in {path.name}")
print("ok manual sources have no link-local address")
PY

dirty=0
for repo in "$suite" "$bosgame" "$webui"; do
  if [[ -n $(git -C "$repo" status --porcelain 2>/dev/null || true) ]]; then
    echo "warning: dirty worktree: $repo"
    dirty=1
  fi
done
if [[ $dirty -eq 0 ]]; then
  echo "ok all three checkouts are clean"
fi

echo "check-sources: ok"
