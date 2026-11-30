#!/usr/bin/env python3
"""Reproducible llama-bench command cards for the Strix hosts (ROCm and Vulkan builds of the same llama.cpp commit).

A card is one llama-bench run, saved as results/llama-bench/<card-id>.json:

{
  "schema": "local-ai-lab.llama-bench-card/1",
  "card_id": "20261125T213000Z-strix2-vulkan-mellum2.1-12b-a2.5b-thinking-q4_k_m",
  "status": "ok" | "failed" | "dry-run",
  "created_at": "2026-11-25T21:30:00Z", "duration_s": 41.2,
  "host": "strix2", "backend": "ROCm" | "Vulkan",
  "build": {"dir": ".local/src/llama.cpp/build-vk", "source_head": "<git HEAD of the source tree>", "tag": "b12670",
            "rocm": "10.2.0" | null, "rocm_path": ".local/opt/rocm-10.2.0" | null,
            "cmake": {"GGML_VULKAN": "ON", "CMAKE_BUILD_TYPE": "Release", ...},
            "binary_commit": "2392423", "binary_build_number": 12670},   # from llama-bench's own JSON (real runs only)
  "model": {"path": "~/models/extras/.../x.gguf", "file": "x.gguf", "size_bytes": 8071295264, "shards": 1,
            "sha256_first_64mib": "<hex>", "hashed_bytes": 67108864},
  "params": {"ngl": 99, "p": 512, "n": 128, "r": 3, "fa": null},
  "command": {"argv": [...], "env": {"ROCM_PATH": "$HOME/.local/opt/rocm-10.2.0"},
              "shell": "ROCM_PATH=... $HOME/.local/src/llama.cpp/build/bin/llama-bench -m ... -o json",
              "repro": "ssh strix2 '<shell>'"},
  "preflight": {"checked_at": "...", "busy": []},           # llama-server/rpc-server/llama-bench seen before the run
  "results": [{"test": "pp512", "n_prompt": 512, "n_gen": 0, "n_depth": 0, "avg_ts": 812.3, "stddev_ts": 4.1,
               "samples_ts": [...], "repetitions": 3}],
  "system": {"gpu_info": "...", "cpu_info": "...", "backends": "...", "model_type": "...", "n_gpu_layers": 99, ...},
  "raw": [<llama-bench -o json objects, unchanged>],
  "stderr_tail": ["last lines llama-bench printed to stderr"]
}

    python3 llamabench.py list
    python3 llamabench.py show <card-id> [--json]
    python3 llamabench.py run --host strix2 --backend vulkan --model extras/<dir>/<file>.gguf [-p 512 -n 128 -r 3] [--dry-run]

`run` refuses while any llama-server-*, llama-rpc-* unit or rpc-server/llama-server/llama-bench process is active on
the host (checked in preflight and again in the same shell that starts llama-bench). --dry-run does the preflight,
model hash and command, prints the card and saves nothing.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

import fleet

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results" / "llama-bench"
SCHEMA = "local-ai-lab.llama-bench-card/1"
BACKENDS = {"rocm": "ROCm", "vulkan": "Vulkan"}
MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*(/[A-Za-z0-9][A-Za-z0-9._+-]*)*\.gguf$")
CARD_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
RUN_TIMEOUT = 1800
GUARD = ("if systemctl --user list-units 'llama-server-*' 'llama-rpc-*' --state=active,activating,reloading "
         "--no-legend --plain | grep -q . || pgrep -x 'llama-server|rpc-server|ggml-rpc-server|llama-bench' >/dev/null; "
         "then echo 'GPU busy (llama-server, rpc-server or llama-bench running): refusing to run' >&2; exit 75; fi; ")

# Runs on the host via `python3 - BACKEND MODEL` (stdlib only): build facts, model size and hash, and what is busy.
REMOTE_INFO = r'''
import glob, hashlib, json, os, subprocess, sys
backend, rel = sys.argv[1], sys.argv[2]
home = os.path.expanduser("~")
src = os.path.join(home, ".local", "src", "llama.cpp")
dirs = {"rocm": ["build"], "vulkan": ["build-vk", "build-vulkan"]}[backend]
build = next((os.path.join(src, d) for d in dirs if os.access(os.path.join(src, d, "bin", "llama-bench"), os.X_OK)), None)
def read(path):
    try:
        with open(path) as handle:
            return handle.read().strip()
    except OSError:
        return None
def run(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
info = {"build": None, "model": None, "busy": []}
if build:
    keep = ("GGML_HIP", "GGML_VULKAN", "GGML_RPC", "AMDGPU_TARGETS", "GPU_TARGETS", "CMAKE_BUILD_TYPE", "GGML_NATIVE")
    cmake = {}
    for line in (read(os.path.join(build, "CMakeCache.txt")) or "").splitlines():
        key, _, value = line.partition("=")
        if key.split(":")[0] in keep:
            cmake[key.split(":")[0]] = value
    rocm = (read(os.path.join(build, "BUILT_ROCM")) or "").split()
    rocm_path = rocm[0] if rocm else None
    info["build"] = {"dir": os.path.relpath(build, home), "source_head": run(["git", "-C", src, "rev-parse", "HEAD"]) or None,
                     "tag": read(os.path.join(build, "BUILT_TAG")), "rocm": rocm[-1] if len(rocm) > 1 else None,
                     "rocm_path": os.path.relpath(rocm_path, home) if rocm_path and rocm_path.startswith(home + "/") else rocm_path,
                     "cmake": cmake}
path = os.path.join(home, "models", rel)
if os.path.isfile(path):
    shards = sorted(glob.glob(path.replace("-00001-of-", "-*-of-"))) if "-00001-of-" in path else [path]
    digest, left = hashlib.sha256(), 64 << 20
    with open(path, "rb") as handle:
        while left:
            chunk = handle.read(min(left, 4 << 20))
            if not chunk:
                break
            digest.update(chunk)
            left -= len(chunk)
    info["model"] = {"path": "~/models/" + rel, "file": os.path.basename(path), "size_bytes": sum(os.path.getsize(p) for p in shards),
                     "shards": len(shards), "sha256_first_64mib": digest.hexdigest(), "hashed_bytes": (64 << 20) - left}
units = run(["systemctl", "--user", "list-units", "llama-server-*", "llama-rpc-*", "--state=active,activating,reloading",
             "--no-legend", "--plain"])
info["busy"] += [line.split()[0] for line in units.splitlines() if line.strip()]
for name in ("llama-server", "rpc-server", "ggml-rpc-server", "llama-bench"):
    pids = run(["pgrep", "-x", name])
    if pids:
        info["busy"].append(name + " process " + " ".join(pids.split()))
print(json.dumps(info))
'''


def check_model(rel):
    rel = str(rel).removeprefix("~/models/")
    if not MODEL.match(rel) or ".." in rel.split("/"):
        raise ValueError("Model must be a .gguf path under ~/models (letters, digits, . _ + - and /).")
    return rel


def check_int(value, name, low, high):
    value = int(value)
    if not low <= value <= high:
        raise ValueError(f"{name} must be {low}-{high}.")
    return value


def slug(text):
    return re.sub(r"[^a-z0-9.]+", "-", text.lower()).strip("-.")[:56]


def command_for(info, backend, rel, params):
    """The exact argv, environment and shell line; $HOME keeps user names out of the card."""
    binary = "$HOME/" + info["build"]["dir"] + "/bin/llama-bench"
    argv = [binary, "-m", "$HOME/models/" + rel, "-ngl", str(params["ngl"]), "-p", str(params["p"]),
            "-n", str(params["n"]), "-r", str(params["r"])]
    if params.get("fa") is not None:
        argv += ["-fa", str(params["fa"])]
    argv += ["-o", "json"]
    env = {}
    if backend == "rocm" and info["build"].get("rocm_path"):
        rocm = info["build"]["rocm_path"]
        env["ROCM_PATH"] = rocm if rocm.startswith("/") else "$HOME/" + rocm
    quote = lambda arg: ('"$HOME"/' + shlex.quote(arg[len("$HOME/"):])) if arg.startswith("$HOME/") else shlex.quote(arg)
    shell = " ".join([f"{k}={quote(v)}" for k, v in env.items()] + [quote(a) for a in argv])
    return {"argv": argv, "env": env, "shell": shell}


def parse_results(raw):
    """llama-bench -o json objects -> per-test rows (pp/tg tokens per second with stddev and samples)."""
    rows = []
    for test in raw:
        n_prompt, n_gen, depth = test.get("n_prompt", 0), test.get("n_gen", 0), test.get("n_depth", 0)
        name = (f"pp{n_prompt}" if n_prompt and not n_gen else f"tg{n_gen}" if n_gen and not n_prompt
                else f"pp{n_prompt}+tg{n_gen}") + (f" @ d{depth}" if depth else "")
        rows.append({"test": name, "n_prompt": n_prompt, "n_gen": n_gen, "n_depth": depth,
                     "avg_ts": test.get("avg_ts"), "stddev_ts": test.get("stddev_ts"), "samples_ts": test.get("samples_ts"),
                     "avg_ns": test.get("avg_ns"), "repetitions": len(test.get("samples_ts") or [])})
    return rows


SYSTEM_KEYS = ("build_commit", "build_number", "cpu_info", "gpu_info", "backends", "devices", "model_type", "model_size",
               "model_n_params", "n_batch", "n_ubatch", "n_threads", "type_k", "type_v", "n_gpu_layers", "flash_attn",
               "split_mode", "main_gpu", "no_kv_offload", "use_mmap", "embeddings")


def make_card(host, backend, rel, params, info, now=None):
    now = now or datetime.now(timezone.utc)
    if not info.get("build"):
        raise ValueError(f"{host} has no {BACKENDS[backend]} llama-bench build under ~/.local/src/llama.cpp.")
    if not info.get("model"):
        raise ValueError(f"{host} has no ~/models/{rel}.")
    command = command_for(info, backend, rel, params)
    command["repro"] = f"ssh {host} {shlex.quote(command['shell'])}"
    return {
        "schema": SCHEMA,
        "card_id": f"{now:%Y%m%dT%H%M%SZ}-{host}-{backend}-{slug(Path(rel).stem)}",
        "status": "dry-run", "created_at": f"{now:%Y-%m-%dT%H:%M:%SZ}", "duration_s": None,
        "host": host, "backend": BACKENDS[backend], "build": dict(info["build"]), "model": info["model"], "params": params,
        "command": command, "preflight": {"checked_at": f"{now:%Y-%m-%dT%H:%M:%SZ}", "busy": info["busy"]},
        "results": [], "system": {}, "raw": [], "stderr_tail": [],
    }


def gather(host, backend, rel):
    reply = fleet.ssh(host, f"python3 - {shlex.quote(backend)} {shlex.quote(rel)}", stdin=REMOTE_INFO, timeout=120)
    return json.loads(reply)


def run(host, backend, rel, params, dry_run=False):
    backend = backend.lower()
    if backend not in BACKENDS:
        raise ValueError("Backend must be rocm or vulkan.")
    host, rel = fleet.check_name(host, "host"), check_model(rel)
    card = make_card(host, backend, rel, params, gather(host, backend, rel))
    if card["preflight"]["busy"]:
        card["status"] = "refused"
        card["error"] = "GPU busy: " + ", ".join(card["preflight"]["busy"])
        return card
    if dry_run:
        return card
    started = time.monotonic()
    result = fleet.ssh_run(host, "cd ~ && " + GUARD + f"exec timeout {RUN_TIMEOUT} env " + card["command"]["shell"],
                           timeout=RUN_TIMEOUT + 60)
    card["duration_s"] = round(time.monotonic() - started, 1)
    card["stderr_tail"] = [line for line in result.stderr.splitlines() if line.strip()][-25:]
    if result.returncode == 75:
        card["status"], card["error"] = "refused", "GPU became busy before llama-bench started"
        return card
    try:
        raw = json.loads(result.stdout)
    except ValueError:
        raw = None
    if result.returncode or not isinstance(raw, list) or not raw:
        card["status"], card["error"] = "failed", f"llama-bench exited {result.returncode}"
        card["raw_stdout_tail"] = result.stdout[-2000:]
    else:
        card["status"], card["raw"], card["results"] = "ok", raw, parse_results(raw)
        card["system"] = {k: raw[0][k] for k in SYSTEM_KEYS if k in raw[0]}
        card["build"]["binary_commit"] = raw[0].get("build_commit")
        card["build"]["binary_build_number"] = raw[0].get("build_number")
    return card


def save(card):
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{card['card_id']}.json"
    path.write_text(json.dumps(card, indent=1) + "\n")
    return path


def load_cards():
    cards = []
    for path in sorted(RESULTS.glob("*.json")):
        try:
            card = json.loads(path.read_text())
        except ValueError:
            continue
        if card.get("schema") == SCHEMA:
            cards.append(card)
    return cards


def load(card_id):
    if not CARD_ID.match(card_id):
        raise ValueError("Invalid card id.")
    return json.loads((RESULTS / f"{card_id}.json").read_text())


def summary(card):
    lines = [f"{card['card_id']}  [{card['status']}]",
             f"  {card['host']} {card['backend']}  build {card['build'].get('tag')} "
             f"({(card['build'].get('binary_commit') or card['build'].get('source_head') or '?')[:10]})"
             + (f" ROCm {card['build']['rocm']}" if card['build'].get('rocm') else ""),
             f"  model {card['model']['file']}  {card['model']['size_bytes'] / 2**30:.2f} GiB  "
             f"sha256(first 64 MiB) {card['model']['sha256_first_64mib'][:16]}...",
             f"  $ {card['command']['repro']}"]
    for row in card["results"]:
        lines.append(f"  {row['test']:>10}  {row['avg_ts']:9.2f} ± {row['stddev_ts']:.2f} t/s  ({row['repetitions']} reps)")
    if card.get("system", {}).get("gpu_info"):
        lines.append(f"  gpu {card['system']['gpu_info']}  backends {card['system'].get('backends')}")
    if card.get("error"):
        lines.append(f"  error: {card['error']}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Reproducible llama-bench command cards.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="list saved cards")
    show = sub.add_parser("show", help="show one card")
    show.add_argument("card_id")
    show.add_argument("--json", action="store_true")
    go = sub.add_parser("run", help="run llama-bench on an idle host and save a card")
    go.add_argument("--host", required=True)
    go.add_argument("--backend", required=True, choices=sorted(BACKENDS))
    go.add_argument("--model", required=True, help="GGUF path relative to ~/models")
    go.add_argument("-p", type=int, default=512)
    go.add_argument("-n", type=int, default=128)
    go.add_argument("-r", type=int, default=3)
    go.add_argument("-ngl", type=int, default=99)
    go.add_argument("-fa", type=int, choices=(0, 1), default=None)
    go.add_argument("--dry-run", action="store_true", help="preflight, hash and command only; nothing runs or is saved")
    args = parser.parse_args(argv)
    if args.cmd == "list":
        for card in load_cards():
            best = {row["test"]: row["avg_ts"] for row in card["results"]}
            print(f"{card['card_id']:70} {card['status']:7} " + "  ".join(f"{k} {v:.1f}" for k, v in best.items()))
        return 0
    if args.cmd == "show":
        card = load(args.card_id)
        print(json.dumps(card, indent=1) if args.json else summary(card))
        return 0
    params = {"ngl": check_int(args.ngl, "-ngl", 0, 999), "p": check_int(args.p, "-p", 0, 65536),
              "n": check_int(args.n, "-n", 0, 4096), "r": check_int(args.r, "-r", 1, 20), "fa": args.fa}
    card = run(args.host, args.backend, args.model, params, dry_run=args.dry_run)
    if card["status"] in ("ok", "failed"):
        print(f"saved {save(card).relative_to(ROOT)}")
    print(summary(card))
    return 0 if card["status"] in ("ok", "dry-run") else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        sys.exit(f"llamabench: {error}")
