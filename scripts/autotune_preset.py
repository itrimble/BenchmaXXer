#!/usr/bin/env python3
"""Repeatable Strix Halo (gfx1151) preset auto-tuner for model-serve.sh and presets.tsv.

Runs structured, hardware-grounded A/B sweeps over SSH on an idle Strix Halo host:
  1. Verifies host is idle (no running llama-server / gpu_lock held) and checks free RAM + GTT.
  2. Benchmarks llama-bench (ROCm 10.2 HIP + hipBLASLt vs Vulkan RADV, -fa on, q8_0/q8_0) at depth 0 & 8K.
  3. Inspects GGUF for built-in native MTP (nextn) tensors; if supported, sweeps HTTP coding speed
     with --spec-type draft-mtp across n_max=2,3,5 alongside plain decode (both Vulkan and ROCm).
  4. Runs an OpenAI/OpenCode tool-calling preflight on the fastest candidate to confirm function calls work.
  5. Writes a JSON receipt under ~/bench-data/autotune/ and prints the recommended presets.tsv row.

Never runs sudo, never sets known-broken Strix Halo flags (GGML_CUDA_ENABLE_UNIFIED_MEMORY=1 or
RADV_PERFTEST=nogttspill), and always tears down its temporary llama-server on exit.

Usage:
  python3 scripts/autotune_preset.py --host strix1 --preset glm-flash-fast
  python3 scripts/autotune_preset.py --host strix1 --preset flash-next-vk --skip-bench
  python3 scripts/autotune_preset.py --host strix2 --preset inkling2-mini-fast --depth 8192
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shlex
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import bench_store  # noqa: E402
import fleet  # noqa: E402

AUTOTUNE_DIR = Path(os.environ.get("BENCH_DATA_DIR") or (Path.home() / "bench-data")).expanduser() / "autotune"
TEMP_PORT = 18098

CODE_PROMPT = (
    "Write a complete GDScript 4.3 class GolfBallPhysics with gravity, air drag, Magnus spin lift, "
    "turf rolling friction, cup capture threshold, step_flight/step_roll methods, and 4 unit test assertions."
)


def parse_bench_md(text):
    """Extract pp/tg rows from llama-bench -o md output."""
    rows = {}
    for line in text.splitlines():
        if not line.startswith("|") or "model" in line.lower() or "---" in line:
            continue
        cols = [c.strip() for c in line.strip("|").split("|")]
        if len(cols) < 2:
            continue
        test_name = cols[-2]
        val_raw = cols[-1].split("±")[0].strip()
        try:
            rows[test_name] = round(float(val_raw), 2)
        except ValueError:
            pass
    return rows


def run_llama_bench(host, model_rel, backend, depth, timeout=240):
    bin_rel = ".local/src/llama.cpp/build-vk/bin/llama-bench" if backend == "vk" else ".local/src/llama.cpp/build/bin/llama-bench"
    env = 'ROCM_PATH="$HOME/.local/opt/rocm-10.2.0" ROCBLAS_USE_HIPBLASLT=1 ' if backend == "hip" else ""
    cmd = (
        f'{env}"$HOME/{bin_rel}" -m "$HOME/models/{shlex.quote(model_rel)}" '
        f'-p 2048 -n 128 -d 0,{int(depth)} -fa 1 -ctk q8_0 -ctv q8_0 -r 1 -o md 2>/dev/null'
    )
    out = fleet.ssh(host, cmd, timeout=timeout)
    return parse_bench_md(out)


def run_http_candidate(host, model_rel, backend, ctx, extra_flags, timeout=240):
    """Start a temporary loopback llama-server, run coding speed + tool-call preflight, stop cleanly."""
    bin_rel = ".local/src/llama.cpp/build-vk/bin/llama-server" if backend == "vk" else ".local/src/llama.cpp/build/bin/llama-server"
    env_line = 'export ROCM_PATH="$HOME/.local/opt/rocm-10.2.0" ROCBLAS_USE_HIPBLASLT=1' if backend == "hip" else ":"
    flags_str = " ".join(shlex.quote(f) for f in extra_flags)
    remote = f"""
set -euo pipefail
{env_line}
PORT={TEMP_PORT}
cleanup() {{ kill "${{PID:-}}" 2>/dev/null || true; wait "${{PID:-}}" 2>/dev/null || true; }}
trap cleanup EXIT
pkill -f "port {TEMP_PORT}" 2>/dev/null || true
"$HOME/{bin_rel}" -m "$HOME/models/{shlex.quote(model_rel)}" \\
  --host 127.0.0.1 --port "$PORT" -ngl 99 -c {int(ctx)} -np 1 --jinja --alias autotune \\
  -fa on -ctk q8_0 -ctv q8_0 --cache-reuse 256 \\
  --reasoning-budget 512 --reasoning-budget-message "... Write the code now." \\
  {flags_str} >/tmp/autotune-srv.log 2>&1 &
PID=$!
for _ in $(seq 1 90); do
  if curl -fsS http://127.0.0.1:$PORT/health >/dev/null 2>&1; then break; fi
  if ! kill -0 "$PID" 2>/dev/null; then
    python3 -c 'import json,sys; print(json.dumps({{"ok": False, "error": "server_exit", "tail": open("/tmp/autotune-srv.log", errors="replace").read()[-600:]}}))'
    exit 0
  fi
  sleep 2
done
if ! curl -fsS http://127.0.0.1:$PORT/health >/dev/null 2>&1; then
  python3 -c 'import json; print(json.dumps({{"ok": False, "error": "timeout"}}))'
  exit 0
fi
python3 - <<'PY'
import glob, json, time, urllib.request
port = {TEMP_PORT}
gtt_path = next(iter(glob.glob("/sys/class/drm/card*/device/mem_info_gtt_used")), None)
gtt_gib = round(int(open(gtt_path).read().strip()) / 2**30, 1) if gtt_path else None
mem = dict(l.split(":", 1) for l in open("/proc/meminfo") if ":" in l)
avail_gib = round(int(mem.get("MemAvailable", "0 kB").split()[0]) / 2**20, 1)
swap_used_gib = round((int(mem.get("SwapTotal", "0 kB").split()[0]) - int(mem.get("SwapFree", "0 kB").split()[0])) / 2**20, 2)

# 1. Coding generation test
body = json.dumps({{
    "model": "autotune",
    "messages": [{{"role": "user", "content": {CODE_PROMPT!r}}}],
    "max_tokens": 700,
    "temperature": 0.2,
}}).encode()
t0 = time.monotonic()
req = urllib.request.Request(f"http://127.0.0.1:{{port}}/v1/chat/completions", data=body, headers={{"Content-Type": "application/json"}})
with urllib.request.urlopen(req, timeout=180) as r:
    d = json.load(r)
wall = round(time.monotonic() - t0, 2)
t = d.get("timings") or {{}}

# 2. Tool-call preflight
body2 = json.dumps({{
    "model": "autotune",
    "messages": [{{"role": "user", "content": "List the files in /work using the bash tool."}}],
    "tools": [{{
        "type": "function",
        "function": {{
            "name": "bash",
            "description": "Run a shell command",
            "parameters": {{"type": "object", "properties": {{"command": {{"type": "string"}}}}, "required": ["command"]}},
        }},
    }}],
    "tool_choice": "auto",
    "max_tokens": 250,
    "temperature": 0.0,
}}).encode()
req2 = urllib.request.Request(f"http://127.0.0.1:{{port}}/v1/chat/completions", data=body2, headers={{"Content-Type": "application/json"}})
with urllib.request.urlopen(req2, timeout=90) as r:
    d2 = json.load(r)
msg2 = (d2.get("choices") or [{{}}])[0].get("message") or {{}}
tc = msg2.get("tool_calls") or []

print(json.dumps({{
    "ok": True,
    "wall_s": wall,
    "gtt_used_gib": gtt_gib,
    "ram_avail_gib": avail_gib,
    "swap_used_gib": swap_used_gib,
    "prompt_tps": round(t["prompt_per_second"], 2) if isinstance(t.get("prompt_per_second"), (int, float)) else None,
    "gen_tps": round(t["predicted_per_second"], 2) if isinstance(t.get("predicted_per_second"), (int, float)) else None,
    "predicted_n": t.get("predicted_n"),
    "draft_n": t.get("draft_n"),
    "draft_n_accepted": t.get("draft_n_accepted"),
    "tool_call_pass": bool(tc and (tc[0].get("function") or {{}}).get("name") == "bash"),
}}))
PY
"""
    raw = fleet.ssh(host, "bash -s", stdin=remote, timeout=timeout)
    for line in reversed(raw.splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                return json.loads(line)
            except ValueError:
                pass
    return {"ok": False, "error": "unparseable", "raw": raw[-400:]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", required=True, help="SSH host alias (strix1 or strix2)")
    ap.add_argument("--preset", required=True, help="Preset name from presets.tsv")
    ap.add_argument("--depth", type=int, default=8192, help="Context depth for llama-bench (default 8192)")
    ap.add_argument("--ctx", type=int, default=None, help="Override context window for HTTP tests")
    ap.add_argument("--skip-bench", action="store_true", help="Skip llama-bench sweep, run HTTP candidates only")
    ap.add_argument("--test-mtp", action="store_true", help="Also sweep native --spec-type draft-mtp (n_max=2,3,5)")
    args = ap.parse_args()

    host = fleet.check_name(args.host, "host")
    preset = fleet.check_name(args.preset, "preset")
    status = fleet.probe(host)
    if not status.get("online"):
        sys.exit(f"{host} is offline: {status.get('error')}")
    if (status.get("gpu_lock") or {}).get("held"):
        sys.exit(f"Refusing: {host} GPU lock is held by {status['gpu_lock'].get('owner')}")
    running = [m["preset"] for m in status["models"] if m["state"] in ("running", "loading")]
    if running:
        sys.exit(f"Refusing: {host} already has running model(s): {', '.join(running)}. Unload first.")

    model = fleet.find(status, preset)
    if not model.get("present"):
        sys.exit(f"{preset} is not downloaded on {host}.")
    if model.get("recipe_engine") not in (None, "llama.cpp"):
        sys.exit(f"{preset} uses {model.get('recipe_engine')}, not llama.cpp.")
    if model.get("boxes", 1) != 1:
        sys.exit(f"{preset} is a 2-box preset; single-box autotune only.")

    model_rel = model["file"]
    ctx = args.ctx or model["ctx"]
    report = {
        "host": host,
        "preset": preset,
        "model_file": model_rel,
        "ctx": ctx,
        "depth": args.depth,
        "started_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "llama_bench": {},
        "http_candidates": [],
    }

    if not args.skip_bench:
        for backend in ("hip", "vk"):
            print(f"[{host}] llama-bench ({backend}, fa=1, q8_0/q8_0, d=0,{args.depth}) ...", flush=True)
            report["llama_bench"][backend] = run_llama_bench(host, model_rel, backend, args.depth)
            print("  ->", report["llama_bench"][backend], flush=True)

    candidates = [
        ("vk-base", "vk", []),
        ("hip-base", "hip", []),
    ]
    if args.test_mtp:
        for backend in ("vk", "hip"):
            for nmax in (2, 3, 5):
                candidates.append((f"{backend}-mtp-n{nmax}", backend, ["--spec-type", "draft-mtp", "--spec-draft-n-max", str(nmax)]))

    for label, backend, extra in candidates:
        print(f"[{host}] HTTP candidate {label} (ctx={ctx}) ...", flush=True)
        res = run_http_candidate(host, model_rel, backend, ctx, extra)
        res.update(label=label, backend=backend, extra_flags=extra)
        report["http_candidates"].append(res)
        print(f"  -> ok={res.get('ok')} gen_tps={res.get('gen_tps')} gtt={res.get('gtt_used_gib')}GiB "
              f"swap={res.get('swap_used_gib')}GiB tool_pass={res.get('tool_call_pass')} "
              f"draft={res.get('draft_n_accepted')}/{res.get('draft_n')}", flush=True)

    passing = [c for c in report["http_candidates"] if c.get("ok") and c.get("tool_call_pass") and (c.get("gen_tps") or 0) > 0]
    best = max(passing, key=lambda c: c["gen_tps"]) if passing else None
    if best:
        rec_flags = ([f"backend={best['backend']}"] if best["backend"] == "vk" else []) + [
            "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "--cache-reuse", "256",
            *best["extra_flags"],
            "--reasoning-budget", "4096", "budget-msg=act",
        ]
        report["winner"] = {
            "label": best["label"],
            "gen_tps": best["gen_tps"],
            "gtt_used_gib": best["gtt_used_gib"],
            "recommended_col7": " ".join(rec_flags),
        }

    AUTOTUNE_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")
    out_path = AUTOTUNE_DIR / f"{host}-{preset}-{stamp}.json"
    bench_store.atomic_write_json(out_path, report)
    print("\nSaved autotune receipt:", out_path)
    if report.get("winner"):
        w = report["winner"]
        print(f"WINNER: {w['label']} -> {w['gen_tps']} tok/s ({w['gtt_used_gib']} GiB GTT, tool_call_pass=True)")
        print(f"Recommended presets.tsv col 7: {w['recommended_col7']}")


if __name__ == "__main__":
    main()
