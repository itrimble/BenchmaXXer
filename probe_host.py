"""Runs on a model host via `python3 -` (stdlib only). Prints one JSON object: presets, servers, memory and load.

fleet.py pipes this file over SSH, so it must not import anything outside the standard library.
"""
import glob
import json
import os
import subprocess
import sys
import time
import urllib.request

home = os.path.expanduser("~")
script = next((p for p in (home + "/projects/bosgame/guide/scripts/model-serve.sh",
                           home + "/.local/share/bosgame-guide/scripts/model-serve.sh") if os.access(p, os.X_OK)), None)
out = {"presets": [], "servers": [], "error": None}


def read(path, default=0):
    try:
        with open(path) as handle:
            return handle.read().strip()
    except OSError:
        return default


def machine_vitals():
    """Memory, GPU memory, package power, edge temperature, and a short CPU sample. No model servers."""
    def jiffies():
        line = read("/proc/stat", "").splitlines()
        parts = line[0].split()[1:] if line else []
        nums = [int(part) for part in parts[:8]] or [0, 0, 0, 0]
        idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
        return sum(nums), idle

    first = jiffies()
    time.sleep(0.2)
    second = jiffies()
    delta = second[0] - first[0]
    cpu_pct = round(100 * (delta - (second[1] - first[1])) / delta) if delta else 0
    meminfo = dict(line.split(":", 1) for line in read("/proc/meminfo", "").splitlines() if ":" in line)
    kib = lambda key: int(meminfo.get(key, "0 kB").split()[0])
    device = next(iter(glob.glob("/sys/class/drm/card*/device/mem_info_gtt_total")), "")[:-len("mem_info_gtt_total")]
    hwmon = next(iter(glob.glob(device + "hwmon/hwmon*/")), "") if device else ""
    return {
        "cpus": os.cpu_count(),
        "load1": float(read("/proc/loadavg", "0").split()[0]),
        "cpu_pct": max(0, min(100, cpu_pct)),
        "ram_total": kib("MemTotal") * 1024,
        "ram_used": (kib("MemTotal") - kib("MemAvailable")) * 1024,
        "gtt_total": int(read(device + "mem_info_gtt_total")) if device else 0,
        "gtt_used": int(read(device + "mem_info_gtt_used")) if device else 0,
        # gpu_busy_percent reads 100 on an idle Strix Halo, so report package power and edge temperature instead.
        "ppt_w": round(int(read(hwmon + "power1_average")) / 1e6, 1) if hwmon else None,
        "edge_c": round(int(read(hwmon + "temp1_input")) / 1000) if hwmon else None,
        "uptime_s": int(float(read("/proc/uptime", "0").split()[0])),
    }


if "--vitals" in sys.argv:
    print(json.dumps(machine_vitals()))
    raise SystemExit


def get(port, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as response:
        return json.load(response)


def thinking_info(template, args):
    """How a served model thinks: from its chat template and the server's command-line flags (requests from the
    bench harnesses send no reasoning settings, so the server default is what runs). None when unknown."""
    import re
    tpl = template if isinstance(template, str) else ""
    if not tpl:
        return None
    if not any(k in tpl for k in ("<think>", "enable_thinking", "reasoning_effort")):
        return {"capable": False, "on": False}
    info = {"capable": True, "on": True, "effort": None, "effort_source": None, "budget": None}
    m = (re.search(r"reasoning_effort\s*\|\s*default\(\s*['\"](\w+)['\"]", tpl)
         or re.search(r"set\s+\w*reasoning_effort\w*\s*=\s*reasoning_effort\b[^%]*?\belse\s+['\"](\w+)['\"]", tpl))
    if m:
        info["effort"], info["effort_source"] = m.group(1), "template default"
    args = list(args or [])
    for i, tok in enumerate(args[:-1]):
        val = args[i + 1]
        if tok == "--chat-template-kwargs":
            try:
                kw = json.loads(val)
            except ValueError:
                continue
            if kw.get("enable_thinking") is False:
                info["on"] = False
            if isinstance(kw.get("reasoning_effort"), str):
                info["effort"], info["effort_source"] = kw["reasoning_effort"][:16], "server flag"
        elif tok == "--reasoning-budget" and re.fullmatch(r"-?\d+", val):
            n = int(val)
            if n == 0:
                info["on"] = False
            elif n > 0:
                info["budget"] = n
    return info


def serving_traits(port, pid=None):
    """Live context window, vision and thinking settings of a running OpenAI-compatible server (/props + argv)."""
    out = {"ctx": None, "vision": None, "thinking": None}
    try:
        props = get(port, "/props")
    except Exception:
        props = {}  # not every engine answers /props (StrixFold); /v1/models below still gives the window
    if not isinstance(props, dict):
        props = {}
    ctx = (props.get("default_generation_settings") or {}).get("n_ctx")
    out["ctx"] = ctx if isinstance(ctx, int) else None
    if out["ctx"] is None:  # StrixFold and Halogen state their window in /v1/models
        try:
            entry = (get(port, "/v1/models").get("data") or [{}])[0]
            ctx = entry.get("max_model_len") or entry.get("context_length")
            out["ctx"] = ctx if isinstance(ctx, int) else None
        except Exception:
            pass
    mods = props.get("modalities")
    if isinstance(mods, dict) and "vision" in mods:
        out["vision"] = bool(mods["vision"])
    args = []
    if pid and str(pid).isdigit():
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as handle:
                args = handle.read(65536).decode("utf-8", "replace").split("\0")
        except OSError:
            args = []
    out["thinking"] = thinking_info(props.get("chat_template"), args)
    return out


GGUF_SCALARS = {0: "B", 1: "b", 2: "H", 3: "h", 4: "I", 5: "i", 6: "f", 7: "?", 10: "Q", 11: "q", 12: "d"}


def gguf_header(path):
    """Read a GGUF file's metadata and tensor shapes (header only; the weights are not read)."""
    import struct
    with open(path, "rb") as f:
        rd = lambda fmt: struct.unpack("<" + fmt, f.read(struct.calcsize(fmt)))[0]
        rs = lambda: f.read(rd("Q")).decode("utf-8", "replace")

        def value(kind):
            if kind == 8:
                return rs()
            if kind == 9:
                inner, count = rd("I"), rd("Q")
                if inner in GGUF_SCALARS and count > 8:  # skip big numeric arrays without decoding them
                    f.seek(struct.calcsize(GGUF_SCALARS[inner]) * count, 1)
                    return None
                items = [value(inner) for _ in range(count)]
                return items if count <= 8 else None
            return rd(GGUF_SCALARS[kind])

        if f.read(4) != b"GGUF":
            return None
        rd("I")
        tensors, kv_count = rd("Q"), rd("Q")
        meta = {}
        for _ in range(kv_count):
            key = rs()
            meta[key] = value(rd("I"))
        shapes = []
        for _ in range(tensors):
            name = rs()
            dims = [rd("Q") for _ in range(rd("I"))]
            rd("I"); rd("Q")
            count = 1
            for d in dims:
                count *= d
            shapes.append((name, count))
    return meta, shapes


def architecture(path):
    """Dense or MoE, total and active parameters, native context; cached by path, size and mtime."""
    cache_file = os.path.join(home, ".cache", "bench-suite", "gguf-arch.json")
    try:
        with open(cache_file) as handle:
            cache = json.load(handle)
    except (OSError, ValueError):
        cache = {}
    shards = sorted(glob.glob(path.replace("-00001-of-", "-*-of-"))) if "-00001-of-" in path else [path]
    key = "v2|" + "|".join(f"{p}:{os.path.getsize(p)}:{int(os.path.getmtime(p))}" for p in shards if os.path.exists(p))
    if key in cache:
        return cache[key]
    meta, total, experts, lookup = {}, 0, 0, 0
    for shard in shards:
        try:
            header = gguf_header(shard)
        except (OSError, ValueError, KeyError, UnicodeError, OverflowError):
            header = None
        if header is None:
            continue
        shard_meta, shapes = header
        meta = meta or shard_meta
        total += sum(count for _, count in shapes)
        experts += sum(count for name, count in shapes if "_exps" in name or "_chexps" in name)
        # Embedding tables (token_embd, per_layer_token_embd) are row lookups: each token reads one row.
        lookup += sum(count for name, count in shapes if name.startswith(("token_embd", "per_layer_token_embd")))
    arch = meta.get("general.architecture", "")
    n_expert = meta.get(f"{arch}.expert_count") or 0
    n_used = meta.get(f"{arch}.expert_used_count") or 0
    # MoE active parameters: everything except the expert tensors and embedding lookups, plus the experts used per token.
    active = total - experts - lookup + (experts * n_used // n_expert) if n_expert else total
    info = {"arch": arch, "name": meta.get("general.name"), "size_label": meta.get("general.size_label"),
            "moe": bool(n_expert), "experts": n_expert, "experts_used": n_used,
            "params_total": total or None, "params_active": active or None, "params_lookup": lookup or None,
            "ctx_native": meta.get(f"{arch}.context_length"),
            "thinking": "think" in str(meta.get("tokenizer.chat_template", "")).lower()} if meta else None
    if info:
        cache[key] = info
        os.makedirs(os.path.dirname(cache_file), exist_ok=True)
        with open(cache_file, "w") as handle:
            json.dump(cache, handle)
    return info


def _rocm_from_env(pid):
    """Extract only a ROCm version string (e.g. '10.2.0') from a process's LD_LIBRARY_PATH/ROCM_PATH. Never leaks env."""
    try:
        raw = open(f"/proc/{pid}/environ", "rb").read(65536).decode("utf-8", "replace")
    except OSError:
        return None
    for item in raw.split("\0"):
        if item.startswith(("ROCM_PATH=", "LD_LIBRARY_PATH=")):
            val = item.split("=", 1)[1]
            for seg in val.split(":"):
                if "rocm-" in seg:
                    tail = seg.split("rocm-", 1)[1].split(os.sep)[0]
                    if tail and tail[0].isdigit():
                        return tail
    return None


def _git_commit(tree_dir):
    if not os.path.isdir(tree_dir):
        return None
    return subprocess.run(["git", "-C", tree_dir, "rev-parse", "--short=10", "HEAD"],
                          capture_output=True, text=True).stdout.strip() or None


def identify_pid(pid):
    """Identify an inference engine from /proc/<pid>/exe, cmdline, cwd, and BUILT_ROCM (never bare process name)."""
    try:
        exe = os.path.realpath(f"/proc/{pid}/exe")
    except (OSError, ValueError):
        return None
    if not pid or str(pid) == "0" or not os.path.exists(exe):
        return None
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as handle:
            args = [a.decode("utf-8", "replace") for a in handle.read().split(b"\0") if a]
    except OSError:
        args = []
    try:
        cwd = os.path.realpath(f"/proc/{pid}/cwd")
    except OSError:
        cwd = ""
    src = os.path.join(home, ".local", "src") + os.sep
    tfp = os.path.join(home, "tfp") + os.sep
    joined = " ".join([exe, cwd] + args)
    joined_low = joined.lower()
    base = os.path.basename(exe).lower()
    tree = None
    for candidate in (exe, cwd, *args):
        if candidate.startswith(src):
            tree = candidate[len(src):].split(os.sep)[0]
            break

    name = None
    role = None
    if tree == "strixfold" or exe.startswith(tfp) or cwd.startswith(tfp) or base == "tf-dsv41-lanes" or "dsv41" in joined_low:
        name = "StrixFold"
        tree = tree or "strixfold"
        role = "rank 1 worker" if base == "tf-dsv41-lanes" else "rank 0"
    elif tree == "tensorfold":
        name = "TensorFold"
    elif tree == "strata" or ("serve/server.py" in joined and "strata" in joined_low) or "/strata/terminal/" in joined:
        name = "Strata"
        tree = tree or "strata"
    elif tree == "llama.cpp":
        name = "llama.cpp"
    elif tree in ("llama.cpp-mirai-s", "mirai-s-ada"):
        name = "Mirai S (ada)" if tree == "mirai-s-ada" else "llama.cpp Mirai S fork"
    elif "halogen" in joined_low or base == "flash_serve":
        name = "Halogen"
    elif "vllm" in joined_low:
        name = "vLLM"
    elif "sglang" in joined_low:
        name = "SGLang"
    elif base == "ollama":
        name = "Ollama"
    else:
        return None

    commit = _git_commit(os.path.join(src, tree)) if tree else None
    rocm = None
    for marker in (os.path.join(os.path.dirname(exe), "..", "BUILT_ROCM"),):
        try:
            with open(marker) as handle:
                rocm = handle.read().split()[-1]
        except (OSError, IndexError):
            pass
    if rocm is None and "build-rocm" in exe:
        rocm = exe.split("build-rocm", 1)[1].split(os.sep)[0]
    if rocm is None:
        rocm = _rocm_from_env(pid)
    if name == "Strata":
        gpu = f"HIP · ROCm {rocm}" if rocm else "HIP / ROCm"
    elif "build-vk" in exe or "vulkan" in exe.lower():
        gpu = "Vulkan"
    else:
        gpu = f"ROCm {rocm}" if rocm else "ROCm"
    if role == "rank 1 worker":
        backend = f"TP2 worker · {gpu}"
    elif role == "rank 0":
        backend = f"TP2 · {gpu}"
    elif "--rpc" in args:
        backend = f"RPC + {gpu}"
    else:
        backend = gpu
    return {"name": name, "exe": exe, "commit": commit, "backend": backend, "rocm": rocm}


def engine_of(unit):
    """Which engine a server unit really runs: the executable's real path, its source tree and git commit.
    A process name like llama-server does not tell mainline llama.cpp from a fork, so the path decides."""
    pid = subprocess.run(["systemctl", "--user", "show", "-p", "MainPID", "--value", unit],
                         capture_output=True, text=True).stdout.strip()
    if not pid or pid == "0":
        return None
    found = identify_pid(pid)
    if found:
        return found
    try:
        exe = os.path.realpath(f"/proc/{pid}/exe")
    except (OSError, ValueError):
        return None
    if not os.path.exists(exe):
        return None
    return {"name": os.path.basename(exe), "exe": exe, "commit": None, "backend": "ROCm", "rocm": None}


def _recipe_engine(col8):
    key = (col8 or "").strip().lower()
    return {"": "llama.cpp", "llama.cpp": "llama.cpp", "strata": "Strata",
            "halogen": "Halogen", "strixfold": "StrixFold", "tensorfold": "TensorFold",
            "libstrix": "libstrix", "gufo": "Gufo", "loom": "Loom"}.get(key, key or "llama.cpp")


# Resident beside the v2 checkpoint. vision.hgn and w4b.hgn are not served by this preset.
HALOGEN_SIDECARS = (
    "qwen38-flash-next-ngram.hgn",
    "qwen38-flash-next-mtp.hgn",
    "qwen38-flash-next-drafter-r2-ht4.hgn",
)


def _halogen_resident(path):
    """Byte size and presence for a Halogen checkpoint plus the three files the v2 server keeps resident."""
    folder = os.path.dirname(path)
    sides = [os.path.join(folder, name) for name in HALOGEN_SIDECARS]
    files = [path, *sides]
    present = all(os.path.isfile(item) for item in files)
    return sum(os.path.getsize(item) for item in files if os.path.isfile(item)), present


def detect_extra_servers(seen_ports):
    """Detect running inference engines outside llama-server-* units (StrixFold, Halogen container, TensorFold, Strata, vLLM)."""
    import re
    extra = []
    seen_pids = set()
    # 1. Loopback listeners owned by this user
    ss_out = subprocess.run(["ss", "-tlnpH"], capture_output=True, text=True, timeout=2).stdout
    for line in ss_out.splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        local_addr = parts[3]
        if not local_addr.startswith(("127.0.0.1:", "[::1]:")):
            continue
        try:
            port = int(local_addr.rsplit(":", 1)[1])
        except ValueError:
            continue
        if port in seen_ports:
            continue
        m = re.search(r"pid=(\d+)", line)
        if not m:
            continue
        pid = m.group(1)
        eng = identify_pid(pid)
        if not eng:
            continue
        seen_pids.add(pid)
        model_id = None
        try:
            data = get(port, "/v1/models")
            if isinstance(data, dict) and data.get("data"):
                model_id = data["data"][0].get("id")
        except Exception:
            pass
        traits = serving_traits(port)
        extra.append({"port": port, "model": model_id or eng["name"], "state": "running", "ctx": traits["ctx"],
                      "vision_live": traits["vision"], "thinking": traits["thinking"], "engine": eng})

    # 2. StrixFold rank-1 worker (tf-dsv41-lanes listens on Thunderbolt, not loopback; never expose peer IP)
    my_uid = os.getuid()
    for pdir in glob.glob("/proc/[0-9]*"):
        pid = os.path.basename(pdir)
        if pid in seen_pids:
            continue
        try:
            if os.stat(pdir).st_uid != my_uid:
                continue
            cmd = open(pdir + "/cmdline", "rb").read(2048).decode("utf-8", "replace")
        except OSError:
            continue
        if "tf-dsv41-lanes" in cmd:
            eng = identify_pid(pid)
            if eng:
                extra.append({"port": None, "model": "dsv41 (rank 1)", "state": "running", "ctx": None, "engine": eng})

    # 3. Rootless Podman containers (e.g. Halogen ghcr.io/peonist-ai/halogen-flash-server)
    try:
        ps = subprocess.run(["podman", "ps", "--format", "json"], capture_output=True, text=True, timeout=2)
        if ps.returncode == 0 and ps.stdout.strip():
            for c in json.loads(ps.stdout):
                img = str(c.get("Image") or "")
                cmd = " ".join(c.get("Command") or []) if isinstance(c.get("Command"), list) else str(c.get("Command") or "")
                if "halogen" not in img.lower() and "flash_serve" not in cmd.lower():
                    continue
                tag = img.rsplit(":", 1)[1] if ":" in img else None
                port = None
                for pm in (c.get("Ports") or []):
                    if isinstance(pm, dict) and pm.get("host_port") and str(pm.get("host_ip") or "") in ("127.0.0.1", ""):
                        port = int(pm["host_port"])
                        break
                model_id, state, traits = None, "loading", {"ctx": None, "vision": None, "thinking": None}
                if port and port not in seen_ports:
                    try:
                        data = get(port, "/v1/models")
                        if isinstance(data, dict) and data.get("data"):
                            model_id, state = data["data"][0].get("id"), "running"
                    except Exception:
                        pass
                    if state == "running":
                        traits = serving_traits(port)
                extra.append({
                    "port": port, "model": model_id or "halogen", "state": state, "ctx": traits["ctx"],
                    "vision_live": traits["vision"], "thinking": traits["thinking"],
                    "engine": {"name": "Halogen", "exe": img, "commit": tag, "backend": "ROCm (container)", "rocm": None},
                })
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass

    # 4. libstrix (rootless Podman ghcr.io/asf0/strix-vllm, container libstrix-PORT): 'loading' until /v1/models answers
    try:
        import re
        ps = subprocess.run(["podman", "ps", "--format", "json"], capture_output=True, text=True, timeout=2)
        if ps.returncode == 0 and ps.stdout.strip():
            for c in json.loads(ps.stdout):
                names = c.get("Names") or []
                name = names[0] if isinstance(names, list) and names else str(names)
                img = str(c.get("Image") or "")
                if not (re.fullmatch(r"libstrix-[0-9]{4,5}", name or "") and "strix-vllm" in img):
                    continue
                port = None
                for pm in (c.get("Ports") or []):
                    if isinstance(pm, dict) and pm.get("host_port") and str(pm.get("host_ip") or "") in ("127.0.0.1", ""):
                        port = int(pm["host_port"])
                        break
                model_id, state, traits = None, "loading", {"ctx": None, "vision": None, "thinking": None}
                if port and port not in seen_ports:
                    try:
                        data = get(port, "/v1/models")
                        if isinstance(data, dict) and data.get("data"):
                            model_id, state = data["data"][0].get("id"), "running"
                    except Exception:
                        pass
                    if state == "running":
                        traits = serving_traits(port)
                tag = img.rsplit(":", 1)[1] if ":" in img else None
                img_id = str(c.get("ImageID") or "")[:12] or None
                commit = tag or img_id
                extra.append({
                    "port": port, "model": model_id or "libstrix", "state": state, "ctx": traits["ctx"],
                    "vision_live": traits["vision"], "thinking": traits["thinking"],
                    "engine": {"name": "libstrix", "exe": img, "commit": commit, "backend": "ROCm (container, vLLM)", "rocm": None},
                })
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass

    # 6. AMD Loom (loom-serve.sh: systemd user unit loom-PORT, a host process on 127.0.0.1:PORT, 5 Dec 2026)
    try:
        import re
        units = subprocess.run(["systemctl", "--user", "list-units", "loom-*", "--state=active,activating",
                                "--no-legend", "--plain"], capture_output=True, text=True, timeout=3).stdout
        for line in units.splitlines():
            m = re.match(r"loom-([0-9]{4,5})\.service", line.split()[0] if line.split() else "")
            if not m:
                continue
            port = int(m.group(1))
            model_id, state, traits = None, "loading", {"ctx": None, "vision": None, "thinking": None}
            if port not in seen_ports:
                try:
                    data = get(port, "/v1/models")
                    if isinstance(data, dict) and data.get("data"):
                        model_id, state = data["data"][0].get("id"), "running"
                except Exception:
                    pass
            extra.append({"port": port, "model": model_id or "loom", "state": state, "ctx": traits["ctx"],
                          "vision_live": None, "thinking": None,
                          "engine": {"name": "Loom", "exe": "hrx-loom loom-serve", "commit": None,
                                     "backend": "AMD Loom (no ROCm)", "rocm": None}})
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass

    # 5. Gufo (rootless Podman ghcr.io/gufo-org/toolboxes/gufo-runtime, container gufo-PORT, gufo-serve.sh, 5 Dec 2026):
    # 'loading' until /v1/models answers. The container name and the image both have to match, so a test container
    # someone runs by hand under another name is not mistaken for the lab's server.
    try:
        import re
        ps = subprocess.run(["podman", "ps", "--format", "json"], capture_output=True, text=True, timeout=2)
        if ps.returncode == 0 and ps.stdout.strip():
            for c in json.loads(ps.stdout):
                names = c.get("Names") or []
                name = names[0] if isinstance(names, list) and names else str(names)
                img = str(c.get("Image") or "")
                if not (re.fullmatch(r"gufo-[0-9]{4,5}", name or "") and "gufo-runtime" in img):
                    continue
                port = None
                for pm in (c.get("Ports") or []):
                    if isinstance(pm, dict) and pm.get("host_port") and str(pm.get("host_ip") or "") in ("127.0.0.1", ""):
                        port = int(pm["host_port"])
                        break
                model_id, state, traits = None, "loading", {"ctx": None, "vision": None, "thinking": None}
                if port and port not in seen_ports:
                    try:
                        data = get(port, "/v1/models")
                        if isinstance(data, dict) and data.get("data"):
                            model_id, state = data["data"][0].get("id"), "running"
                    except Exception:
                        pass
                    if state == "running":
                        traits = serving_traits(port)
                tag = img.rsplit(":", 1)[1] if ":" in img else None
                extra.append({
                    "port": port, "model": model_id or "gufo", "state": state, "ctx": traits["ctx"],
                    "vision_live": traits["vision"], "thinking": traits["thinking"],
                    "engine": {"name": "Gufo", "exe": img, "commit": tag or str(c.get("ImageID") or "")[:12] or None,
                               "backend": "ROCm (container)", "rocm": None},
                })
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return extra


def detect_installed_engines():
    """Live read-only check of installed inference engines on this host."""
    src = os.path.join(home, ".local", "src")
    installed = {}

    # llama.cpp
    llama_dir = os.path.join(src, "llama.cpp")
    llama_bin = os.path.join(llama_dir, "build", "bin", "llama-server")
    llama_vk = os.path.join(llama_dir, "build-vk", "bin", "llama-server")
    if os.path.isfile(llama_bin) or os.path.isfile(llama_vk):
        rocm = None
        try:
            rocm = read(os.path.join(llama_dir, "build", "BUILT_ROCM"), "").split()[-1]
        except IndexError:
            pass
        backends = []
        if os.path.isfile(llama_bin):
            backends.append(f"ROCm {rocm}" if rocm else "ROCm")
        if os.path.isfile(llama_vk):
            backends.append("Vulkan")
        installed["llama.cpp"] = {
            "installed": True, "status": "built", "commit": _git_commit(llama_dir),
            "backend": " + ".join(backends),
        }

    # Strata
    strata_dir = os.path.join(src, "strata")
    strata_bin = os.path.join(strata_dir, "terminal", "engine", "strata")
    if os.path.isfile(strata_bin):
        strata_rocm = None
        for marker in (os.path.join(strata_dir, "build", "BUILT_ROCM"),
                       os.path.join(strata_dir, "terminal", "engine", "BUILT_ROCM")):
            try:
                strata_rocm = read(marker, "").split()[-1]
                break
            except IndexError:
                pass
        installed["strata"] = {
            "installed": True, "status": "built", "commit": _git_commit(strata_dir),
            "backend": f"HIP · ROCm {strata_rocm}" if strata_rocm else "HIP · ROCm",
        }

    # StrixFold
    sf_dir = os.path.join(src, "strixfold")
    sf_bin = os.path.join(sf_dir, "zig-out", "native-hip", "bin", "tensorfold-native")
    if os.path.isfile(sf_bin):
        triton_kit = os.path.isdir(os.path.join(home, "tfp", "tri", "kit", "gfx1151"))
        installed["strixfold"] = {
            "installed": True, "status": "built", "commit": _git_commit(sf_dir),
            "backend": "ROCm 10.2.0" + (" + Triton kit" if triton_kit else ""),
        }

    # TensorFold
    tf_dir = os.path.join(src, "tensorfold")
    tf_bin = os.path.join(tf_dir, "zig-out", "native-hip", "bin", "tensorfold-native")
    if os.path.isfile(tf_bin):
        installed["tensorfold"] = {
            "installed": True, "status": "built", "commit": _git_commit(tf_dir),
            "backend": "ROCm 10.2.0",
        }

    # Halogen & libstrix (rootless Podman images)
    try:
        imgs = subprocess.run(["podman", "images", "--format", "{{.Repository}}:{{.Tag}}\t{{.ID}}"],
                              capture_output=True, text=True, timeout=2)
        if imgs.returncode == 0:
            for line in imgs.stdout.splitlines():
                low = line.lower()
                ref, _, img_id = line.partition("\t")
                tag = ref.rsplit(":", 1)[1] if ":" in ref else ""
                if "halogen-flash-server" in low and "halogen-flash-server" not in installed:
                    installed["halogen-flash-server"] = {
                        "installed": True, "status": "image", "commit": tag or img_id[:12],
                        "backend": "Podman image",
                    }
                elif "gufo-runtime" in low and "gufo" not in installed:
                    installed["gufo"] = {
                        "installed": True, "status": "image", "commit": tag or img_id[:12],
                        "backend": "Podman image",
                    }
                elif "strix-vllm" in low and "libstrix" not in installed:
                    installed["libstrix"] = {
                        "installed": True, "status": "image", "commit": tag or img_id[:12],
                        "backend": "Podman image (vLLM)",
                    }
    except (OSError, subprocess.TimeoutExpired):
        pass

    return installed


def detect_http_benches():
    """Read completed llm-http-bench.py summaries (Halogen vs llama.cpp etc.) on this host. Numeric summaries only."""
    results = []
    patterns = (
        os.path.join(home, ".local", "state", "halogen", "session-*", "*-client.json"),
        os.path.join(home, ".local", "state", "bench-suite", "http-bench", "*.json"),
    )
    paths = sorted({p for pat in patterns for p in glob.glob(pat)})[-24:]
    for p in paths:
        try:
            with open(p) as handle:
                d = json.load(handle)
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or not d.get("model"):
            continue
        session = os.path.basename(os.path.dirname(p))
        row = {
            "id": f"{session}:{os.path.basename(p).removesuffix('.json')}",
            "session": session,
            "label": str(d.get("label") or "")[:140],
            "model": str(d.get("model") or "")[:100],
            "started": str(d.get("started") or "")[:40],
            "thinking": str(d.get("thinking") or "")[:80],
            "idle_power_w": d.get("idle_power_w_after"),
        }
        for key in ("decode_code", "decode_prose", "prefill_8k", "prefill_32k"):
            sub = d.get(key)
            if isinstance(sub, dict):
                row[key] = {k: v for k, v in sub.items() if k != "runs" and isinstance(v, (int, float))}
        if any(k in row for k in ("decode_code", "decode_prose", "prefill_8k", "prefill_32k")):
            results.append(row)
    return results


def host_health(active_pids):
    """Read-only host health, disk space, llama.cpp tuning flags, kernel parameters, and installed CLI tools."""
    import shutil
    try:
        st = os.statvfs("/")
        tot = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        disk = {"total_gib": round(tot / 2**30, 1), "free_gib": round(free / 2**30, 1),
                "used_pct": round(100.0 * (tot - free) / tot, 1) if tot else None}
    except OSError:
        disk = None

    cmake_path = os.path.join(home, ".local", "src", "llama.cpp", "build", "CMakeCache.txt")
    cmake = {}
    for line in read(cmake_path, "").splitlines():
        if line.startswith(("GGML_HIP:", "GGML_HIP_ROCWMMA_FATTN:", "GGML_CUDA_FA:", "GGML_HIP_GRAPHS:",
                            "GGML_RPC:", "GGML_NATIVE:", "AMDGPU_TARGETS:", "GPU_TARGETS:",
                            "GPU_BUILD_TARGETS:", "CMAKE_BUILD_TYPE:")):
            k, _, v = line.partition("=")
            cmake[k.split(":")[0]] = v.strip()
    has_vk = os.path.isfile(os.path.join(home, ".local", "src", "llama.cpp", "build-vk", "bin", "llama-server"))
    rocm_marker = read(os.path.join(home, ".local", "src", "llama.cpp", "build", "BUILT_ROCM"), "").split()
    rocm_ver = rocm_marker[-1] if rocm_marker else None
    tb_mtu_raw = read("/sys/class/net/thunderbolt0/mtu", "")
    tb_mtu = int(tb_mtu_raw) if tb_mtu_raw.isdigit() else None

    hipblaslt_env = False
    unified_mem_env = False
    for pid in active_pids:
        try:
            raw_env = open(f"/proc/{pid}/environ", "rb").read(65536).decode("utf-8", "replace")
        except OSError:
            continue
        if "ROCBLAS_USE_HIPBLASLT=1" in raw_env:
            hipblaslt_env = True
        if "GGML_CUDA_ENABLE_UNIFIED_MEMORY=1" in raw_env:
            unified_mem_env = True

    cmdline = read("/proc/cmdline", "")
    cmdline_toks = cmdline.split()
    ttm_gib = None
    for tok in cmdline_toks:
        if tok.startswith("ttm.pages_limit="):
            val = tok.split("=", 1)[1]
            if val.isdigit():
                ttm_gib = round(int(val) * 4096 / 2**30, 1)
    iommu_off = "amd_iommu=off" in cmdline_toks
    iommu_pt = "iommu=pt" in cmdline_toks
    cpu_gov = read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor", None)
    dpm = next((read(p, None) for p in sorted(glob.glob("/sys/class/drm/card*/device/power_dpm_force_performance_level"))), None)
    cli_tools = [t for t in ("opencode", "claude", "codex", "hermes", "grok", "mcode", "godot", "podman", "ffmpeg")
                 if shutil.which(t) or os.path.isfile(os.path.join(home, ".local", "bin", t))]
    gpu_target = cmake.get("GPU_BUILD_TARGETS") or cmake.get("AMDGPU_TARGETS") or cmake.get("GPU_TARGETS") or None
    native_wmma_fa = (cmake.get("GGML_HIP_ROCWMMA_FATTN") == "ON"
                      or (cmake.get("GGML_CUDA_FA") == "ON" and bool(gpu_target) and "gfx115" in gpu_target))
    return {
        "disk_root": disk,
        "temp_sudo": os.path.exists("/etc/sudoers.d/90-claude-setup"),
        "cpu_governor": cpu_gov,
        "power_dpm": dpm,
        "ttm_limit_gib": ttm_gib,
        "amd_iommu_off": iommu_off,
        "iommu_pt": iommu_pt,
        "tb_mtu": tb_mtu,
        "llama_tuning": {
            "rocm": rocm_ver,
            "hip": cmake.get("GGML_HIP") == "ON",
            "rocwmma_fattn": native_wmma_fa,
            "hip_graphs": cmake.get("GGML_HIP_GRAPHS") == "ON",
            "gpu_target": gpu_target,
            "rpc": cmake.get("GGML_RPC") == "ON",
            "vulkan_build": has_vk,
            "hipblaslt_env": hipblaslt_env,
            "unified_mem_env": unified_mem_env,
        },
        "cli_tools": cli_tools,
    }


if script is None:
    out["error"] = "model-serve.sh is not installed"
else:
    # Serving recipes (models/recipes.json beside presets.tsv, 4 Dec 2026): what each preset runs with when a client
    # sends no sampling fields, and which model is the everyday one pinned on every box.
    try:
        with open(os.path.join(os.path.dirname(script), "..", "models", "recipes.json")) as rf:
            _recipes = json.load(rf)
    except (OSError, ValueError):
        _recipes = {}
    out["daily"] = _recipes.get("daily")
    with open(os.path.join(os.path.dirname(script), "..", "models", "presets.tsv")) as table:
        for line in table:
            f = line.rstrip("\n").split("\t")
            if line.startswith("#") or len(f) < 4:
                continue
            path = os.path.join(home, "models", f[1])
            files = glob.glob(path.replace("-00001-of-", "-*-of-")) if "-00001-of-" in path else [path]
            if f[2] != "-":
                files.append(os.path.join(home, "models", f[2]))
            # DeepSeek's Engram shard is memory-mapped from SSD, not resident, so it does not count toward memory.
            files = [p for p in files if "engram" not in os.path.realpath(p).lower()]
            engine = _recipe_engine(f[7] if len(f) > 7 else "")
            if engine == "Halogen" and path.endswith(".hgn"):
                nbytes, present = _halogen_resident(path)
            elif engine == "Halogen" and os.path.isdir(path):
                # Halogen's Flint preview: a folder of int4 safetensors (RecursiveSI/flint-int4), served by its own image
                present = os.path.isfile(os.path.join(path, "config.json"))
                nbytes = sum(os.path.getsize(os.path.join(r, n)) for r, _, ns in os.walk(path) for n in ns) if present else 0
            elif engine == "Loom":
                # a loom-fun package folder (programs + model.json; its GGUF assets are shared from the origin files)
                present = os.path.isfile(os.path.join(path, "model.json"))
                nbytes = sum(os.path.getsize(os.path.join(r, n)) for r, _, ns in os.walk(path) for n in ns
                             if os.path.exists(os.path.join(r, n))) if present else 0
            elif engine == "libstrix":
                # a safetensors checkpoint folder (thinkingmachines/Inkling-2-Mini): present once its config and the
                # DSpark draft are there; fleet reports the reservation, not this size, as the model's memory
                present = os.path.isfile(os.path.join(path, "config.json")) and os.path.isfile(os.path.join(path, "mtp.safetensors"))
                nbytes = sum(os.path.getsize(os.path.join(r, n)) for r, _, ns in os.walk(path) for n in ns) if present else 0
            elif engine == "StrixFold" and os.path.isdir(path):
                # the prepared bundle folder: each box keeps only its own rank's cache (strix2 rank 0, strix1 rank 1)
                nbytes = sum(os.path.getsize(os.path.join(r, n)) for r, _, ns in os.walk(path) for n in ns)
                present = True
            else:
                nbytes = sum(os.path.getsize(p) for p in files if os.path.exists(p))
                present = os.path.exists(path)
            out["presets"].append({
                "name": f[0], "file": f[1], "ctx": int(f[3]), "note": f[4] if len(f) > 4 else "",
                "boxes": int(f[5]) if len(f) > 5 and f[5].strip() else 1,
                "recipe_engine": engine,
                "arch": architecture(path) if path.endswith(".gguf") and os.path.exists(path) else None,
                "vision": f[2] != "-",
                "mmproj": f[2] if f[2] != "-" else None,
                "bytes": nbytes, "present": present,
                "abliterated": f[1].startswith("abliterated/"),
                "recipe": (_recipes.get("recipes") or {}).get(f[0]),
            })

# Installed GGUFs that no preset covers (first shard only; vision projectors and control vectors are not models).
listed = {p["file"] for p in out["presets"]}
out["unlisted"] = []
for folder in ("official", "abliterated", "extras"):
    for root, dirs, files in os.walk(os.path.join(home, "models", folder)):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), os.path.join(home, "models"))
            low = name.lower()
            if (not low.endswith(".gguf") or "mmproj" in low or "refusal-direction" in low or "engram" in low
                    or ("-of-0" in low and "-00001-of-" not in low) or rel in listed):
                continue
            size = sum(os.path.getsize(os.path.join(root, n)) for n in files
                       if n == name or ("-00001-of-" in name and n.startswith(name.split("-00001-of-")[0])))
            out["unlisted"].append({
                "file": rel, "bytes": size, "arch": architecture(os.path.join(root, name)),
                "abliterated": rel.startswith("abliterated/"),
            })

units = subprocess.run(["systemctl", "--user", "list-units", "llama-server-*", "--all", "--no-legend", "--plain"],
                       capture_output=True, text=True).stdout
active_server_pids = []
for line in units.splitlines():
    parts = line.split()
    if len(parts) < 4 or not parts[0].endswith(".service"):
        continue
    port = int(parts[0][len("llama-server-"):-len(".service")])
    described = line.split("llama-server ", 1)[-1].split(" on ")[0] if "llama-server " in line else None
    server = {"port": port, "model": described, "state": parts[2], "ctx": None,
              "chat_template_sha256": None, "build_info": None,
              "engine": engine_of(parts[0]) if parts[2] == "active" else None}
    if parts[2] == "active":
        mpid = subprocess.run(["systemctl", "--user", "show", "-p", "MainPID", "--value", parts[0]],
                              capture_output=True, text=True).stdout.strip()
        if mpid.isdigit() and mpid != "0":
            active_server_pids.append(mpid)
        try:
            import hashlib
            server["model"] = get(port, "/v1/models")["data"][0]["id"]
            props = get(port, "/props")
            server["ctx"] = (props.get("default_generation_settings") or {}).get("n_ctx")
            tpl = props.get("chat_template")
            if isinstance(tpl, str) and tpl:
                server["chat_template_sha256"] = hashlib.sha256(tpl.encode("utf-8")).hexdigest()[:16]
            binfo = props.get("build_info")
            if isinstance(binfo, str) and binfo:
                server["build_info"] = binfo[:120]
            traits = serving_traits(port, mpid)
            server["vision_live"], server["thinking"] = traits["vision"], traits["thinking"]
            server["state"] = "running"
        except Exception:
            server["state"] = "loading"
    out["servers"].append(server)

out["extra_servers"] = detect_extra_servers({s["port"] for s in out["servers"] if s.get("port")})
out["installed_engines"] = detect_installed_engines()
out["http_benches"] = detect_http_benches()
out["health"] = host_health(active_server_pids)

out.update(machine_vitals())
# Two-box serving over the Thunderbolt link: this box's link address, its RPC worker, and which peers ufw admits.
link = subprocess.run(["ip", "-4", "-o", "addr", "show", "thunderbolt0"], capture_output=True, text=True).stdout.split()
out["link_ip"] = link[3].split("/")[0] if len(link) > 3 else None
out["rpc_worker"] = subprocess.run(["systemctl", "--user", "is-active", "llama-rpc-50052"],
                                   capture_output=True, text=True).stdout.strip()
rules = read("/etc/ufw/user.rules", "").splitlines()
def _read_lines(path):
    try:
        with open(path) as handle:
            return [line.strip() for line in handle]
    except OSError:
        return []
# A listed rule protects nothing unless ufw is running, enabled at boot and drops incoming by default.
out["firewall_on"] = (subprocess.run(["systemctl", "is-active", "ufw"], capture_output=True, text=True).stdout.strip() == "active"
                      and "ENABLED=yes" in _read_lines("/etc/ufw/ufw.conf")
                      and 'DEFAULT_INPUT_POLICY="DROP"' in _read_lines("/etc/default/ufw"))
out["rpc_allowed"] = sorted({r.split(" -s ")[1].split()[0] for r in rules if "--dport 50052" in r and " -s " in r and "ACCEPT" in r})
def gpu_lock():
    """Who holds the shared GPU lock (runner/state.py: an flock on $XDG_RUNTIME_DIR/bench-gpu.lock). Probed with a
    non-blocking shared lock that is released at once, so a holder is never disturbed and a waiter loses nothing."""
    import fcntl
    path = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", "bench-gpu.lock")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return {"held": False, "owner": None}
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            fcntl.flock(fd, fcntl.LOCK_UN)
            return {"held": False, "owner": None}
        except OSError:
            body = os.read(fd, 400).decode("utf-8", "replace").strip().splitlines()
            try:
                owner = json.loads(body[0]).get("owner") if body else None
            except ValueError:
                owner = None
            return {"held": True, "owner": owner if isinstance(owner, str) and owner.isprintable() else None}
    finally:
        os.close(fd)


out["gpu_lock"] = gpu_lock()


def machine_mode():
    """The mark scripts/machine-mode.py leaves: "bench", "regular" (Ian is coding; the runner refuses), or ""."""
    try:
        with open(os.path.expanduser("~/.local/state/bench-suite/mode")) as f:
            words = f.read(64).split()
    except OSError:
        return ""
    return words[0] if words and words[0] in ("bench", "regular") else ""


out["mode"] = machine_mode()


def mark_busy():
    """Each running server's `busy`: mid-reply for anyone, whichever router or client sent the request (lab_loader.busy,
    the check the loader makes before it unloads a model; Halogen costs a 0.6 s second read of its token counters).
    Left out when lab_loader.py is not installed beside this file or the server cannot tell."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from lab_loader import busy
    except Exception:
        return
    for s in (out.get("servers") or []) + (out.get("extra_servers") or []):
        if s.get("state") == "running" and s.get("port"):
            try:
                flag = busy({"port": s["port"]}, settle_s=0.6)
            except Exception:
                flag = None
            if flag is not None:
                s["busy"] = bool(flag)


mark_busy()

print(json.dumps(out))
