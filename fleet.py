"""Reach the Strix model hosts over SSH: list presets, load, reload and unload servers, send chat requests.

Each host keeps its servers on loopback. Everything goes through one shared SSH connection per host, so no
tunnels or open ports are needed. llama.cpp and Strata go through the host's model-serve.sh. Halogen goes
through halogen-serve on 127.0.0.1:18102, libstrix (vLLM) through libstrix-serve on 127.0.0.1:18130.
presets.tsv is the recipe list.
"""
import json
import os
from pathlib import Path
import re
import socket
import subprocess

PORTS = range(18083, 18100)
HALOGEN_PORT = 18102  # halogen-serve's loopback port; outside llama-server's 18083-18099
GUFO_PORT = 18140  # gufo-serve's loopback port; clear of StrixFold, Halogen, libstrix and the router
LIBSTRIX_PORT = 18130  # libstrix-serve's loopback port; clear of StrixFold's 18100-18120
LIBSTRIX_GPU_UTIL = 0.80  # libstrix-serve's --gpu-memory-utilization: vLLM reserves this share of the GPU cap
STRIXFOLD_PORT = 18100  # StrixFold rank 0's API on strix2 (strixfold.PORT); loads and unloads only as both/<preset>
HEADROOM_GIB = 10  # llama.cpp KV cache and runtime overhead on top of the weights; an estimate, not a measurement
AGENT_MIN_CTX = 65536  # agent runs need room for the prompt, tool output and edits; Hermes also rejects <64K
NAME = re.compile(r"^[a-z0-9][a-z0-9.-]{0,40}$")
CONTROL = Path.home() / ".ssh" / "bench-cm"  # short: macOS temp paths overflow the 104-byte socket limit
if os.environ.get("BENCH_SSH_CONTROL"):  # a second lab (a test server) keeps its own SSH master, off the runner's
    CONTROL = Path(os.environ["BENCH_SSH_CONTROL"]).expanduser()
PROBE = (Path(__file__).resolve().parent / "probe_host.py").read_text()
FAMILIES = ("qwen", "gemma", "glm", "mellum", "deepseek", "inkling")  # icon names in assets/icon-<family>.png
FIND_SCRIPT = ('s=~/projects/bosgame/guide/scripts/model-serve.sh; '
               '[ -x "$s" ] || s=~/.local/share/bosgame-guide/scripts/model-serve.sh; ')
HALOGEN_SCRIPT = ('s=~/projects/bosgame/guide/scripts/halogen-serve.sh; '
                  '[ -x "$s" ] || s=~/.local/bin/halogen-serve; '
                  '[ -x "$s" ] || s=~/.local/share/bosgame-guide/scripts/halogen-serve.sh; ')
GUFO_SCRIPT = ('s=~/projects/bosgame/guide/scripts/gufo-serve.sh; '
               '[ -x "$s" ] || s=~/.local/bin/gufo-serve; '
               '[ -x "$s" ] || s=~/.local/share/bosgame-guide/scripts/gufo-serve.sh; ')
LIBSTRIX_SCRIPT = ('s=~/projects/bosgame/guide/scripts/libstrix-serve.sh; '
                   '[ -x "$s" ] || s=~/.local/share/bosgame-guide/scripts/libstrix-serve.sh; '
                   '[ -x "$s" ] || { echo "libstrix-serve.sh is not installed on this host" >&2; exit 2; }; ')
LIBSTRIX_DIR = re.compile(r"libstrix/[A-Za-z0-9._-]{1,80}")
HALOGEN_FILE = re.compile(r"halogen/[A-Za-z0-9._+/-]{1,160}")
FLINT_DIR = re.compile(r"/flint(-v[0-9.]+)?-int4$")   # RecursiveSI/flint-int4, flint-v1.1-int4 (Halogen's Flint preview)
GIB = 2**30
MODES = ("bench", "regular")  # scripts/machine-mode.py marks a host; "regular" means Ian is coding there
MODE_FILE = "~/.local/state/bench-suite/mode"
RPC_PORT = 50052
RPC_UNIT = f"llama-rpc-{RPC_PORT}"
RPC_BIN = "~/.local/src/llama.cpp/build/bin/rpc-server"
UNSERVABLE = (  # installed GGUFs that mainline llama-server cannot serve as a chat model, and why
    ("mirai", "Needs the Mirai S engine; mainline llama.cpp cannot load it"),
    ("gsq-rco-iq3_s", "Needs the Strata engine; mainline llama.cpp cannot load it"),
    ("bge-", "Embedding model, not a chat model"),
    ("neutts", "Text-to-speech model, not a chat model"),
    ("qwen-image", "Image model; runs in ComfyUI"),
)


QUANT_TOKEN = re.compile(r"(?<![A-Za-z0-9])((?:UD-|GSQ-RCO-)?(?:IQ[1-4]_(?:XXS|XS|NL|S|M)|TQ[12]_0|Q[2-8]_K(?:_(?:XL|S|M|L))?|"
                         r"Q[4-8]_[01]|MXFP4|NVFP4|BF16|F16|F32))(?![A-Za-z0-9])", re.I)
BPW_TOKEN = re.compile(r"(\d+(?:\.\d+)?)\s*bpw", re.I)
# Halogen checkpoints carry no quant in their name. Values from Halogen's own docs/QUANT.md (read on strix2, 27 Nov
# 2026): v2 = 4-bit experts and trunk, 6-bit mixing layers, 8-bit draft head, 4.16 bits a weight on average; the FP8
# n-gram table is a separate file and not counted.
HALOGEN_CHECKPOINTS = {"qwen38-flash-next-v2.hgn": ("int4 mix (Halogen v2)", 4.16)}
# StrixFold runs from the bundle prepare_inputs.sh builds out of the EXL3 pack (LibertAIDAI DeepSeek-V4.1-Flash-1017
# EXL3 2.9 bpw @ c178a01): its folder name keeps the revision, not the bpw. The pack itself was moved to the NAS
# vault on 4 Dec 2026; only the per-rank caches and the Engram shards stay on the boxes.
STRIXFOLD_BUNDLES = {"inputs-tp2-c178a012": ("EXL3 2.9 bpw", 2.9)}


def quant_info(file, engine=None, nbytes=0, arch=None):
    """The weight format a preset runs at, for the dashboard: {"label", "bpw"}.

    label: the quant named in the model file or folder (Unsloth "UD-IQ2_XXS", "Q8_0", "GSQ-RCO IQ1_M", "BF16",
    StrixFold's "EXL3 2.9 bpw"), else the engine's own format ("Halogen .hgn"), else null. bpw: file size x 8 /
    parameter count when the GGUF header gave a count (an average over every tensor, so mixed quants show their real
    cost; a vision projector in the size makes it slightly high), else null."""
    name = (file or "").split("/")[-1]
    label = None
    hits = QUANT_TOKEN.findall(name) or QUANT_TOKEN.findall(file or "")
    if hits:
        label = hits[-1].upper().replace("GSQ-RCO-", "GSQ-RCO ")
    elif engine == "StrixFold" and name in STRIXFOLD_BUNDLES:
        label, known_bpw = STRIXFOLD_BUNDLES[name]
        return {"label": label, "bpw": known_bpw}
    elif engine == "StrixFold" and (m := BPW_TOKEN.search(file or "")):
        label = f"EXL3 {m.group(1)} bpw"
    elif engine == "libstrix":
        label = "NVFP4/MXFP8 (libstrix)"   # Inkling 2 Mini's release checkpoint: NVFP4 experts, MXFP8 in layers 20-23
    elif engine == "Halogen" and FLINT_DIR.search("/" + name):
        return {"label": "int4 (Flint, Halogen preview)", "bpw": None}
    elif (file or "").endswith(".hgn"):
        label, known_bpw = HALOGEN_CHECKPOINTS.get(name, ("Halogen .hgn", None))
        if known_bpw:
            return {"label": label, "bpw": known_bpw}
    params = (arch or {}).get("params_total") if isinstance(arch, dict) else None
    bpw = round(nbytes * 8 / params, 2) if params and nbytes else None
    return {"label": label, "bpw": bpw}


def check_name(value, what):
    if not isinstance(value, str) or not NAME.match(value):
        raise ValueError(f"Invalid {what}.")
    return value


def check_port(port):
    port = int(port)
    if port not in PORTS and port not in (HALOGEN_PORT, GUFO_PORT, STRIXFOLD_PORT, LIBSTRIX_PORT):
        raise ValueError("Port outside the benchmark range.")
    return port


def ssh(host, command, stdin=None, timeout=20):
    """Run a shell command on a host; on the host itself (e.g. the TUI on strix1) skip SSH and run it locally."""
    if check_name(host, "host") == socket.gethostname().split(".")[0].lower():
        args = ["bash", "-c", command]
    else:
        CONTROL.mkdir(mode=0o700, exist_ok=True)
        args = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "-o", "ControlMaster=auto",
                "-o", f"ControlPath={CONTROL}/%C", "-o", "ControlPersist=300", host, command]
    result = subprocess.run(args, input=stdin, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        detail = (result.stderr or result.stdout).strip().splitlines()
        raise OSError(f"{host}: " + " ".join(detail[-6:] or [f"ssh exited {result.returncode}"]))
    return result.stdout


def ssh_run(host, command, stdin=None, timeout=20):
    """Like ssh(), but return the CompletedProcess (exit code, stdout and stderr) instead of raising on failure.
    llamabench.py needs llama-bench's stderr (device lines, errors) next to its JSON on stdout."""
    if check_name(host, "host") == socket.gethostname().split(".")[0].lower():
        args = ["bash", "-c", command]
    else:
        CONTROL.mkdir(mode=0o700, exist_ok=True)
        args = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "-o", "ControlMaster=auto",
                "-o", f"ControlPath={CONTROL}/%C", "-o", "ControlPersist=300", host, command]
    return subprocess.run(args, input=stdin, capture_output=True, text=True, timeout=timeout)


def family(model_file):
    lower = model_file.lower()
    return next((name for name in FAMILIES if name in lower), None)


def live_vitals(host):
    """CPU, memory, GPU memory, package power and edge temperature. Skips the model inventory."""
    try:
        raw = json.loads(ssh(host, "python3 - --vitals", stdin=PROBE, timeout=8))
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        return {"host": host, "error": str(error), "online": False}
    return {
        "host": host, "error": None, "online": True,
        "cpu_pct": raw.get("cpu_pct", 0), "cpus": raw.get("cpus"),
        "ram_total_gib": round(raw["ram_total"] / GIB, 1), "ram_used_gib": round(raw["ram_used"] / GIB, 1),
        "gtt_total_gib": round(raw["gtt_total"] / GIB, 1), "gtt_used_gib": round(raw["gtt_used"] / GIB, 1),
        "ppt_w": raw.get("ppt_w"), "edge_c": raw.get("edge_c"), "uptime_s": raw.get("uptime_s"),
    }


def probe(host):
    """Return the host's vitals and presets, each with a state: running, loading, failed or stopped."""
    try:
        raw = json.loads(ssh(host, "python3 -", stdin=PROBE))
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        return {"host": host, "error": str(error), "online": False, "models": [], "used_ports": []}
    rank = {"running": 0, "loading": 1, "active": 1}
    by_model = {}
    for server in sorted(raw["servers"], key=lambda s: rank.get(s["state"], 2), reverse=True):
        by_model[server["model"]] = server  # a live unit wins over a stale failed one for the same model
    models = []
    for preset in raw["presets"]:
        server = by_model.get(preset["name"]) or {}
        state = server.get("state", "stopped")
        if state not in ("running", "loading", "stopped"):
            state = "failed"
        running_ctx = server.get("ctx")
        models.append({
            "preset": preset["name"], "key": f"{host}/{preset['name']}", "family": family(preset["file"]) or family(preset["name"]),
            "gib": round(preset["bytes"] / GIB, 1), "ctx": preset["ctx"], "note": preset["note"],
            "present": preset["present"], "state": state, "port": server.get("port"), "running_ctx": running_ctx,
            "ctx_mismatch": state == "running" and running_ctx is not None and running_ctx < preset["ctx"],
            "agent_ready": preset["ctx"] >= AGENT_MIN_CTX, "boxes": preset.get("boxes", 1),
            "recipe_engine": preset.get("recipe_engine") or "llama.cpp",
            "arch": preset.get("arch"), "vision": preset.get("vision", False), "engine": server.get("engine"),
            "recipe": preset.get("recipe"),
            "vision_live": server.get("vision_live"), "thinking": server.get("thinking"),
            "chat_template_sha256": server.get("chat_template_sha256"), "build_info": server.get("build_info"),
            "file": preset.get("file") or "", "bytes": preset.get("bytes") or 0,
            "quant": quant_info(preset.get("file"), preset.get("recipe_engine"), preset.get("bytes") or 0,
                                preset.get("arch")),
            "abliterated": bool(preset.get("abliterated")),
            # Halogen's row already counts the checkpoint plus ngram, MTP and drafter. The 10 GiB figure is the
            # llama.cpp estimate and is not added on top of that set.
            "mem_headroom_gib": 0 if preset.get("recipe_engine") in ("Halogen", "libstrix") else HEADROOM_GIB,
        })
        if preset.get("recipe_engine") == "libstrix":   # vLLM reserves a share of the GPU cap, not the file size
            models[-1]["gib"] = round(LIBSTRIX_GPU_UTIL * raw["gtt_total"] / GIB, 1)
    _attach_halogen(models, raw.get("extra_servers") or [])
    _attach_gufo(models, raw.get("extra_servers") or [])
    _attach_libstrix(models, raw.get("extra_servers") or [])
    import strixfold  # lazy: strixfold imports fleet
    strixfold.attach(models, raw.get("extra_servers") or [])
    other = []
    for item in raw.get("unlisted", []):
        name = Path(item["file"]).name.split("-00001-of-")[0].removesuffix(".gguf")
        reason = next((why for key, why in UNSERVABLE if key in item["file"].lower()), "No serving recipe yet")
        other.append({"name": name, "file": item["file"], "gib": round(item["bytes"] / GIB, 1), "arch": item.get("arch"),
                      "quant": quant_info(item["file"], None, item["bytes"], item.get("arch")),
                      "family": family(item["file"]), "reason": reason, "abliterated": bool(item.get("abliterated"))})
    return {
        "host": host, "error": raw["error"], "online": True, "models": models,
        "used_ports": [s["port"] for s in raw["servers"]],
        "cpu_pct": raw.get("cpu_pct", 0), "cpus": raw["cpus"],
        "ram_total_gib": round(raw["ram_total"] / GIB, 1), "ram_used_gib": round(raw["ram_used"] / GIB, 1),
        "gtt_total_gib": round(raw["gtt_total"] / GIB, 1), "gtt_used_gib": round(raw["gtt_used"] / GIB, 1),
        "ppt_w": raw["ppt_w"], "edge_c": raw["edge_c"], "uptime_s": raw["uptime_s"], "other": other,
        "link_ip": raw.get("link_ip"), "rpc_worker": raw.get("rpc_worker"), "rpc_allowed": raw.get("rpc_allowed", []),
        "firewall_on": raw.get("firewall_on", False),
        "gpu_lock": raw.get("gpu_lock") or {"held": False, "owner": None},
        "extra_servers": raw.get("extra_servers") or [],
        "installed_engines": raw.get("installed_engines") or {},
        "http_benches": raw.get("http_benches") or [],
        "health": raw.get("health") or {},
        "mode": raw.get("mode") if raw.get("mode") in MODES else "",
        "daily": raw.get("daily"),   # models/recipes.json: the everyday model and whether it is pinned on every box
    }


def host_mode(host):
    """The host's machine-mode mark ("bench", "regular" or ""): one cat, cheaper than a probe. Raises OSError."""
    words = ssh(host, f"cat {MODE_FILE} 2>/dev/null; true", timeout=10).split()
    return words[0] if words and words[0] in MODES else ""


def find(status, preset):
    model = next((m for m in status["models"] if m["preset"] == preset), None)
    if model is None:
        raise ValueError(f"{status['host']} has no preset named {preset}.")
    return model


def _attach_halogen(models, extras):
    """A Halogen container is not a llama-server unit. One container marks the one Halogen preset."""
    matches = [ex for ex in extras if (ex.get("engine") or {}).get("name") == "Halogen"]
    targets = [m for m in models if m.get("recipe_engine") == "Halogen" and m["state"] not in ("running", "loading")]
    if len(matches) != 1 or not targets:
        return
    extra = matches[0]
    if len(targets) > 1:
        # several Halogen models on one box (Flash-Next and the Flint preview, 4 Dec 2026): the container's own model
        # name, or its image tag, says which one is running
        said = f"{extra.get('model') or ''} {(extra.get('engine') or {}).get('exe') or ''}".lower()
        targets = [m for m in targets if ("flint" in (m.get("file") or "")) == ("flint" in said)]
        if len(targets) != 1:
            return
    target = targets[0]
    target["state"] = "running"
    target["port"] = extra.get("port") or HALOGEN_PORT
    target["engine"] = extra.get("engine")
    target["running_ctx"] = extra.get("ctx") or target.get("running_ctx")
    target["vision_live"] = extra.get("vision_live")
    target["thinking"] = extra.get("thinking")


def _attach_gufo(models, extras):
    """A Gufo container marks the one Gufo preset. It is a separate engine on its own port, not a llama-server."""
    matches = [ex for ex in extras if (ex.get("engine") or {}).get("name") == "Gufo"]
    targets = [m for m in models if (m.get("recipe_engine") or "").lower() == "gufo"
               and m["state"] not in ("running", "loading")]
    if len(matches) != 1 or not targets:
        return
    extra = matches[0]
    if len(targets) > 1:
        said = f"{extra.get('model') or ''} {(extra.get('engine') or {}).get('exe') or ''}".lower()
        targets = [m for m in targets if (m.get("preset") or "").lower() in said]
        if len(targets) != 1:
            return
    target = targets[0]
    target["state"] = "running" if extra.get("state") == "running" else "loading"
    target["port"] = extra.get("port") or GUFO_PORT
    target["engine"] = extra.get("engine")
    target["running_ctx"] = extra.get("ctx") or target.get("running_ctx")
    target["vision_live"] = extra.get("vision_live")
    target["thinking"] = extra.get("thinking")


def _attach_libstrix(models, extras):
    """A libstrix container marks the one libstrix preset: 'loading' while vLLM starts (first start compiles kernels for
    minutes), 'running' only once /v1/models answers, so a scored run never starts against a dead endpoint."""
    matches = [ex for ex in extras if (ex.get("engine") or {}).get("name") == "libstrix"]
    targets = [m for m in models if m.get("recipe_engine") == "libstrix" and m["state"] not in ("running", "loading")]
    if len(matches) != 1 or len(targets) != 1:
        return
    extra, target = matches[0], targets[0]
    target["state"] = "running" if extra.get("state") == "running" else "loading"
    target["port"] = extra.get("port") or LIBSTRIX_PORT
    target["engine"] = extra.get("engine")
    target["running_ctx"] = extra.get("ctx") or target.get("running_ctx")
    target["thinking"] = extra.get("thinking")


def _load_libstrix(host, preset, model, status):
    """Start libstrix-serve on loopback 18130, alone on the box: vLLM reserves ~80% of the GPU cap, and a second
    engine beside it would push the box into the host-memory pressure that wedged Halogen on 26 Nov."""
    rel = model.get("file") or ""
    if not LIBSTRIX_DIR.fullmatch(rel) or ".." in rel:
        raise ValueError("libstrix preset is not a model folder under libstrix/.")
    others = [m["preset"] for m in status.get("models") or [] if m.get("state") in ("running", "loading")]
    others += [ex.get("model") or "an engine" for ex in status.get("extra_servers") or []
               if (ex.get("engine") or {}).get("name") not in (None, "libstrix")]
    if others:
        raise ValueError(f"{preset} reserves most of the GPU; unload {', '.join(sorted(set(map(str, others))))} first.")
    if status["gtt_used_gib"] > 8:
        raise ValueError(f"{host} already has {status['gtt_used_gib']:.0f} GiB of GPU memory in use; {preset} must load alone.")
    ssh(host, LIBSTRIX_SCRIPT + f'exec "$s" start {LIBSTRIX_PORT} "$HOME/models/{rel}" {check_name(preset, "preset")}',
        timeout=2760)   # the first start compiles kernels (minutes); the script itself gives up at 45 minutes
    return find(probe(host), preset)


def _halogen_checkpoint(model):
    rel = model.get("file") or ""
    if not HALOGEN_FILE.fullmatch(rel) or ".." in rel or not (rel.endswith(".hgn") or FLINT_DIR.search(rel)):
        raise ValueError("Halogen preset is not an .hgn checkpoint or a flint[-vX.Y]-int4 folder under halogen/.")
    return rel


def _load_halogen(host, preset, model, status):
    """Start halogen-serve on loopback 18102. Does not call llama-server or model-serve.sh."""
    rel = _halogen_checkpoint(model)
    free = status["gtt_total_gib"] - status["gtt_used_gib"]
    if model["gib"] > free:
        raise ValueError(f"{preset} needs about {model['gib']:.0f} GiB for the checkpoint set; "
                         f"{host} has {free:.0f} GiB of GTT free.")
    # vision on (the router's loader does the same): without HALOGEN_VISION=1 Flash-Next starts text-only; Flint ignores it
    ssh(host, HALOGEN_SCRIPT + f'HALOGEN_VISION=1 exec "$s" start {HALOGEN_PORT} "$HOME/models/{rel}"', timeout=960)
    return find(probe(host), preset)


def load(host, preset):
    """Start a preset. llama.cpp and Strata use model-serve.sh; Halogen uses halogen-serve on port 18102."""
    status = probe(host)
    if status["error"]:
        raise OSError(status["error"])
    model = find(status, check_name(preset, "preset"))
    if model["state"] in ("running", "loading"):
        return model
    if model["boxes"] != 1:
        raise ValueError(f"{preset} needs both machines; load it from the Both machines column.")
    if not model["present"]:
        raise ValueError(f"{preset} is not downloaded on {host}.")
    if model["state"] == "failed" and model.get("port"):
        unload(host, model["port"])
    engine = model.get("recipe_engine") or "llama.cpp"
    if engine == "Halogen":
        return _load_halogen(host, preset, model, status)
    if engine == "libstrix":
        return _load_libstrix(host, preset, model, status)
    if engine == "Gufo":
        raise ValueError(f"{preset} is a Gufo preset; start it with gufo-serve.sh on {host}.")
    if engine not in ("llama.cpp", "Strata"):
        raise ValueError(f"{preset} is a {engine} preset. This lab does not start that engine.")
    free = status["gtt_total_gib"] - status["gtt_used_gib"]
    if model["gib"] + HEADROOM_GIB > free:
        raise ValueError(f"{preset} needs about {model['gib'] + HEADROOM_GIB:.0f} GiB; {host} has {free:.0f} GiB free. "
                         "Unload another model first.")
    port = next((p for p in PORTS if p not in status["used_ports"] or p == model["port"]), None)
    if port is None:
        raise ValueError(f"No free port on {host} in {PORTS.start}-{PORTS.stop - 1}.")
    ssh(host, FIND_SCRIPT + f'exec "$s" start {preset} {port}', timeout=660)
    return find(probe(host), preset)


def reload(host, preset):
    """Restart a running preset with its recipe from presets.tsv (fixes servers started with a smaller context)."""
    model = find(probe(host), check_name(preset, "preset"))
    if model["port"]:
        unload(host, model["port"])
    return load(host, preset)


def unload(host, port):
    port = int(port)
    if port == HALOGEN_PORT:
        ssh(host, HALOGEN_SCRIPT + f'exec "$s" stop {HALOGEN_PORT}')
        return
    if port == LIBSTRIX_PORT:
        ssh(host, LIBSTRIX_SCRIPT + f'exec "$s" stop {LIBSTRIX_PORT}', timeout=120)
        return
    if port == GUFO_PORT:
        ssh(host, GUFO_SCRIPT + f'exec "$s" stop {GUFO_PORT}', timeout=120)
        return
    if port == STRIXFOLD_PORT:  # not a llama-server unit: stopping llama-server-18100 would 'succeed' and stop nothing
        raise ValueError("StrixFold spans both boxes: unload it as both/<preset>.")
    unit = f"llama-server-{check_port(port)}"
    ssh(host, f"systemctl --user stop {unit}; systemctl --user reset-failed {unit} 2>/dev/null; true")


def chat(host, port, payload, timeout=200):
    command = ("curl -sS --max-time 180 -H 'Content-Type: application/json' --data-binary @- "
               f"http://127.0.0.1:{check_port(port)}/v1/chat/completions")
    return json.loads(ssh(host, command, stdin=json.dumps(payload), timeout=timeout))


def parse_sse_chat_lines(lines):
    """Consume OpenAI/llama.cpp SSE lines, yielding delta dicts and a final reconstructed reply dict."""
    content_parts = []
    reasoning_parts = []
    model_id = None
    finish_reason = None
    timings = None
    usage = None
    raw_non_sse = []
    saw_sse = False
    for raw in lines:
        line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
        stripped = line.strip()
        if not stripped:
            continue
        if not stripped.startswith("data:"):
            if not saw_sse and stripped.startswith("{"):
                raw_non_sse.append(stripped)
            continue
        saw_sse = True
        data = stripped[5:].strip()
        if data == "[DONE]":
            break
        try:
            obj = json.loads(data)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        if "error" in obj:
            raise ValueError(str(obj["error"]))
        if obj.get("model"):
            model_id = obj["model"]
        if isinstance(obj.get("timings"), dict):
            timings = obj["timings"]
        if isinstance(obj.get("usage"), dict):
            usage = obj["usage"]
        choices = obj.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            c0 = choices[0]
            if c0.get("finish_reason"):
                finish_reason = c0["finish_reason"]
            delta = c0.get("delta") if isinstance(c0.get("delta"), dict) else {}
            rc = delta.get("reasoning_content") or delta.get("reasoning")   # vLLM names it "reasoning"
            if isinstance(rc, str) and rc:
                reasoning_parts.append(rc)
                yield {"kind": "thinking", "text": rc}
            ct = delta.get("content")
            if isinstance(ct, str) and ct:
                content_parts.append(ct)
                yield {"kind": "text", "text": ct}
    if not saw_sse and raw_non_sse:
        reply = json.loads("".join(raw_non_sse))
        yield {"kind": "done", "reply": reply}
        return
    reply = {
        "model": model_id,
        "choices": [{
            "message": {
                "role": "assistant",
                "content": "".join(content_parts),
                "reasoning_content": "".join(reasoning_parts) or None,
            },
            "finish_reason": finish_reason,
        }],
    }
    if timings is not None:
        reply["timings"] = timings
    if usage is not None:
        reply["usage"] = usage
    yield {"kind": "done", "reply": reply}


def chat_stream(host, port, payload, timeout=200):
    """Stream /v1/chat/completions over SSH using curl -N, yielding thinking/text deltas and the final reply."""
    req_body = dict(payload)
    req_body["stream"] = True
    req_body["stream_options"] = {"include_usage": True}
    command = ("curl -sS -N --no-buffer --max-time 180 -H 'Content-Type: application/json' --data-binary @- "
               f"http://127.0.0.1:{check_port(port)}/v1/chat/completions")
    if check_name(host, "host") == socket.gethostname().split(".")[0].lower():
        args = ["bash", "-c", command]
    else:
        CONTROL.mkdir(mode=0o700, exist_ok=True)
        args = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "-o", "ControlMaster=auto",
                "-o", f"ControlPath={CONTROL}/%C", "-o", "ControlPersist=300", host, command]
    proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.write(json.dumps(req_body).encode("utf-8"))
        proc.stdin.close()
        yield from parse_sse_chat_lines(proc.stdout)
        proc.wait(timeout=15)
        if proc.returncode:
            err = (proc.stderr.read().decode("utf-8", "replace") if proc.stderr else "").strip()
            raise OSError(f"{host}: {err or f'ssh/curl exited {proc.returncode}'}")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)


def pair_plan(statuses, preset):
    """For a two-box preset, pick the main host (serves the API, holds the files) and the worker (lends its GPU)."""
    online = [s for s in statuses if s["online"] and s.get("link_ip")]
    if len(online) < 2:
        raise ValueError("Two-box presets need two online machines joined by the Thunderbolt link.")
    for status in online:  # already running somewhere: that host is the main
        model = find(status, preset)
        if model["state"] in ("running", "loading"):
            return status, next(s for s in online if s is not status), model
    candidates = [s for s in online if find(s, preset)["present"]]
    if not candidates:
        raise ValueError(f"{preset} is not downloaded on any machine.")
    main = max(candidates, key=lambda s: s["gtt_total_gib"] - s["gtt_used_gib"])
    return main, next(s for s in online if s is not main), find(main, preset)


def load_pair(hosts, preset, evict=False):
    """Load a two-box preset: rpc-server on the worker's Thunderbolt address, llama-server --rpc on the main.

    The GPUs borrow system RAM, so each machine needs about half the weights plus headroom free; the loader itself
    also peaks around 20 GiB of RAM on the main. With evict=True every other llama-server on both machines is
    unloaded first (a 113 GiB DeepSeek load was OOM-killed on strix2 while 34 GiB of other models were resident).
    """
    statuses = [probe(h) for h in hosts]
    main, worker, model = pair_plan(statuses, check_name(preset, "preset"))
    if model.get("recipe_engine") == "StrixFold":
        import strixfold
        if model["state"] not in ("running", "loading"):
            strixfold.load(statuses)
        return find(probe(strixfold.NODE0), preset)
    if (model.get("recipe_engine") or "llama.cpp") != "llama.cpp":
        raise ValueError(f"{preset} is a {model.get('recipe_engine')} preset. Two-box load only starts llama.cpp.")
    if evict and model["state"] not in ("running", "loading"):
        for status in (main, worker):
            for other in status["models"]:
                if other["port"] and other["preset"] != preset:
                    unload(status["host"], other["port"])
        statuses = [probe(h) for h in hosts]
        main, worker, model = pair_plan(statuses, preset)
    if model["boxes"] != 2:
        raise ValueError(f"{preset} is a one-box preset.")
    if model["state"] in ("running", "loading"):
        return model
    if not worker["firewall_on"]:
        raise ValueError(f"{worker['host']}'s firewall (ufw) is not active with incoming denied by default: refusing to "
                         "start an unauthenticated rpc-server there.")
    if main["link_ip"] not in worker["rpc_allowed"]:
        raise ValueError(f"{worker['host']}'s firewall does not admit {main['host']} on port {RPC_PORT}. On this Mac run once: "
                         f"ssh -t {worker['host']} 'sudo ufw allow in on thunderbolt0 from {main['link_ip']} to any port {RPC_PORT} proto tcp'")
    share = model["gib"] / 2 + 2 * HEADROOM_GIB  # half the weights, KV cache, and the loader's RAM on the main
    for status in (main, worker):
        free = min(status["gtt_total_gib"] - status["gtt_used_gib"], status["ram_total_gib"] - status["ram_used_gib"])
        if share > free:
            loaded = [m["preset"] for m in status["models"] if m["port"]]
            raise ValueError(f"{preset} needs about {share:.0f} GiB free on each machine; {status['host']} has {free:.0f} GiB"
                             + (f" with {', '.join(loaded)} loaded. Use 'Clear both and load', or unload them." if loaded else "."))
    if worker["rpc_worker"] != "active":
        ssh(worker["host"], f"systemctl --user reset-failed {RPC_UNIT} 2>/dev/null; systemd-run --user --unit={RPC_UNIT} "
            f"--description='llama.cpp rpc-server on {worker['link_ip']}:{RPC_PORT} for {main['host']}' "
            f"--setenv=ROCM_PATH=$(cut -d' ' -f1 ~/.local/src/llama.cpp/build/BUILT_ROCM 2>/dev/null || echo /opt/rocm) "
            f"--property=Restart=no {RPC_BIN} -H {worker['link_ip']} -p {RPC_PORT} >/dev/null; "
            f"for i in $(seq 1 20); do ss -ltnH '( sport = :{RPC_PORT} )' | grep -q . && exit 0; sleep 1; done; "
            f"journalctl --user -u {RPC_UNIT} -n 15 --no-pager; exit 1")
    port = next((p for p in PORTS if p not in main["used_ports"]), None)
    if port is None:
        raise ValueError(f"No free port on {main['host']}.")
    ssh(main["host"], FIND_SCRIPT + f'RPC={worker["link_ip"]}:{RPC_PORT} exec "$s" start {preset} {port}', timeout=1260)
    return find(probe(main["host"]), preset)


def unload_pair(hosts, preset):
    statuses = [probe(h) for h in hosts]
    main, worker, model = pair_plan(statuses, check_name(preset, "preset"))
    if model.get("recipe_engine") == "StrixFold":
        import strixfold
        strixfold.unload()
        return
    if model["port"]:
        unload(main["host"], model["port"])
    # Clear failed units left from earlier attempts at this preset, so the library shows it as stopped.
    ssh(main["host"], "for u in $(systemctl --user list-units --all --no-legend --plain --state=failed 'llama-server-*' "
        f"| awk '/ {preset} on /{{print $1}}'); do systemctl --user reset-failed $u; done; true")
    ssh(worker["host"], f"systemctl --user stop {RPC_UNIT} 2>/dev/null; systemctl --user reset-failed {RPC_UNIT} 2>/dev/null; true")
