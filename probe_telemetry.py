"""Telemetry sampler for one model host. Runs there via `python3 - telemetry [SINCE]` (stdlib only).

telemetry.py pipes this file over fleet.ssh's shared connection. It prints only {"telemetry": {...}}: a cheap
timestamped sample of sensors, counters and llama-server state (no preset scan, no GGUF headers). SINCE is a Unix time
on this host's clock; per-request timings llama-server logged after it are included. A sensor the box does not have is
listed under "absent" with the reason and never filled in. The model-library probe (probe_host.py) is separate and
unchanged; this file must stay standard-library only.
"""
import glob
import json
import os
import re
import stat
import struct
import subprocess
import sys
import threading
import time
import urllib.request

home = os.path.expanduser("~")
LOCK_PATH = None  # selftests may override; None checks $XDG_RUNTIME_DIR/bench-gpu.lock only when PROC == "/proc"
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
TQDM_STEP = re.compile(r"(\d{1,3})%\|[^|]*\|\s*(\d+)/(\d+)(?:\s*\[([^\]]+)\])?")


def read(path, default=0):
    try:
        with open(path) as handle:
            return handle.read().strip()
    except OSError:
        return default


SYS, PROC = "/sys", "/proc"  # selftests/telemetry points these at a fake tree
WINDOW_S = 600  # with no SINCE, return the per-request timings of the last ten minutes
SLOT_FIELDS = ("id", "n_ctx", "is_processing", "id_task", "n_prompt_tokens", "n_prompt_tokens_processed",
               "n_prompt_tokens_cache")  # whitelist: /slots never passes prompt text or sampling params through
NET_COUNTERS = ("rx_bytes", "tx_bytes", "rx_packets", "tx_packets", "rx_errors", "tx_errors", "rx_dropped", "tx_dropped")
TIMING = re.compile(r"print_timing: id +(\d+) \| task (\d+) \| +(prompt eval|eval) time = +([\d.]+) ms / +(\d+) tokens")
LIVE_GEN = re.compile(r"print_timing: id +(\d+) \| task (\d+) \| +n_gen = +(\d+), tg = +([\d.]+) t/s, tg_3s = +([\d.]+) t/s")
LIVE_PP = re.compile(r"print_timing: id +(\d+) \| task (\d+) \| +prompt processing, n_tokens = +(\d+), progress = +([\d.]+), t = +[\d.]+ s / +([\d.]+) tokens per second")
METRIC = re.compile(r"^llamacpp:([a-z_]+)(?:\{[^}]*\})? +(\S+)$")
HALOGEN_METRIC = re.compile(r"^halogen:(requests_total|busy_for_seconds|kv_pool_positions|draft_tokens_total|draft_tokens_accepted_total)(?:\{[^}]*\})? +(\S+)$")
HALOGEN_BUILD = re.compile(r'^halogen:build_info\{[^}]*version="([^"]+)"')


def _run(args, timeout=2):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _int(path):
    try:
        return int(read(path, ""))
    except ValueError:
        return None


def _hwmon(absent):
    """Every hwmon reading keyed '<chip>/<label>' (the channel's label file, else its name). C, W, MHz, mV, RPM."""
    found = {"temp": {}, "power": {}, "freq": {}, "in": {}, "fan": {}}
    seen, chips = {}, []
    for name_file in sorted(glob.glob(SYS + "/class/hwmon/hwmon*/name"), key=lambda p: (len(p), p)):
        base = os.path.dirname(name_file) + "/"
        chip = read(name_file, "?")
        seen[chip] = seen.get(chip, 0) + 1
        chips.append((chip + (f"#{seen[chip]}" if seen[chip] > 1 else ""), base))
    # An NVMe temperature read is an admin command (~40 ms each here); read every file in parallel so the slowest sets
    # the cost instead of the sum.
    values = {}
    def read_value(path):
        values[path] = _int(path)
    paths = [p for _, base in chips for p in glob.glob(base + "*_input") + glob.glob(base + "power*_average")]
    threads = [threading.Thread(target=read_value, args=(path,), daemon=True) for path in paths]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(1.0)
    for chip, base in chips:
        for path in sorted(p for p in list(values) if p.startswith(base)):
            channel, _, suffix = os.path.basename(path).rpartition("_")
            kind = re.match(r"[a-z]*", channel).group()
            value = values[path]
            if kind not in found or value is None:
                continue
            key = f"{chip}/{read(base + channel + '_label', channel)}" + (" avg" if suffix == "average" else "")
            if kind == "in" and value == 0:  # amdgpu vddgfx/vddnb read 0 on Strix Halo: no reading, not 0 V
                absent[f"volt_mv:{key}"] = f"{os.path.basename(path)} reads 0 on this APU"
                continue
            found[kind][key] = {"temp": value / 1000, "power": value / 1e6, "freq": value / 1e6}.get(kind, value)
            if kind in ("temp", "power"):
                found[kind][key] = round(found[kind][key], 2)
            elif kind == "freq":
                found[kind][key] = round(found[kind][key])
    if not found["fan"]:
        absent["fan_rpm"] = "no fan tachometer (fan*_input) in any hwmon chip"
    if not any(key.startswith("amdgpu/") for key in found["power"]):
        absent["ppt_w"] = "no amdgpu power1_input/power1_average"
    return found


def _gpu_mem():
    device = next(iter(sorted(glob.glob(SYS + "/class/drm/card*/device/mem_info_gtt_total"))), "")
    device = device[:-len("mem_info_gtt_total")]
    return {key: _int(device + "mem_info_" + key) for key in ("gtt_used", "gtt_total", "vram_used", "vram_total")} if device else None


def _disk_root():
    try:
        st = os.statvfs("/")
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        used = max(0, total - free)
        return {"total": total, "free": free, "used": used, "used_pct": round(100.0 * used / total, 1) if total else None}
    except OSError:
        return None


def _gpu_metrics():
    """Parse amdgpu gpu_metrics_v3_0 binary struct (Strix Halo SMU) for true GFX activity & clocks without gpu_busy_percent."""
    path = next(iter(sorted(glob.glob(SYS + "/class/drm/card*/device/gpu_metrics"))), "")
    if not path:
        return None
    try:
        with open(path, "rb") as handle:
            data = handle.read(512)
    except OSError:
        return None
    if len(data) < 180:
        return None
    size, fmt, rev = struct.unpack_from("<HBB", data, 0)
    if fmt != 3 or rev != 0 or size < 180:
        return None
    t_gfx, t_soc = struct.unpack_from("<HH", data, 4)
    gfx_act, vcn_act = struct.unpack_from("<HH", data, 42)
    dram_r, dram_w = struct.unpack_from("<HH", data, 94)
    gfx_clk, soc_clk = struct.unpack_from("<HH", data, 174)
    clean_u16 = lambda v: None if v == 0xFFFF else v
    out = {
        "format": f"{fmt}.{rev}",
        "gfx_act_pct": clean_u16(gfx_act) if gfx_act <= 100 else None,
        "vcn_act_pct": clean_u16(vcn_act) if vcn_act <= 100 else None,
        "dram_reads": clean_u16(dram_r),
        "dram_writes": clean_u16(dram_w),
        "gfx_clk_mhz": clean_u16(gfx_clk),
        "soc_clk_mhz": clean_u16(soc_clk),
        "temp_gfx_c": round(t_gfx / 100.0, 1) if t_gfx not in (0, 0xFFFF) else None,
        "temp_soc_c": round(t_soc / 100.0, 1) if t_soc not in (0, 0xFFFF) else None,
    }
    return out


TB_RTT_RE = re.compile(r"time=([\d.]+)\s*ms")


def _tb_rtt_us(nets):
    """Measure 1-packet ICMP RTT in microseconds to the thunderbolt0 neighbor. Never exposes the peer IP or MAC."""
    tb = (nets or {}).get("thunderbolt0") or {}
    if tb.get("oper") != "up":
        return None
    neigh = _run(["ip", "neigh", "show", "dev", "thunderbolt0"], timeout=0.8)
    peer = None
    for line in neigh.splitlines():
        parts = line.split()
        if parts and "FAILED" not in line and "INCOMPLETE" not in line:
            cand = parts[0]
            if re.match(r"^[0-9a-fA-F:.]+$", cand):
                peer = cand
                break
    if not peer:
        return None
    out = _run(["ping", "-c", "1", "-W", "1", peer], timeout=1.2)
    match = TB_RTT_RE.search(out)
    return round(float(match.group(1)) * 1000.0, 1) if match else None


WALL_POWER_FILE = os.path.join(home, ".cache", "bench-suite", "wall-power.json")


def _wall_power(now, absent):
    """Optional user-fed smart-plug/UPS wall power reading (~/.cache/bench-suite/wall-power.json, fresh within 30 s)."""
    try:
        with open(WALL_POWER_FILE) as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    watts = data.get("watts")
    updated = data.get("updated")
    if not isinstance(watts, (int, float)) or not isinstance(updated, (int, float)) or abs(now - updated) > 30:
        return None
    absent.pop("wall_power_w", None)
    return {"watts": round(float(watts), 1), "source": str(data.get("source") or "wall-power.json")[:40]}


def _net():
    """Counters for physical interfaces only (a `device` link): eno1, thunderbolt0, wlan. Skips lo and tailscale0."""
    nets = {}
    for base in sorted(glob.glob(SYS + "/class/net/*/")):
        if not os.path.exists(base + "device"):
            continue
        speed = _int(base + "speed")
        nets[base.rstrip("/").rsplit("/", 1)[-1]] = {
            "oper": read(base + "operstate", None), "speed_mbps": speed if speed and speed > 0 else None,
            "mtu": _int(base + "mtu"), **{key: _int(base + "statistics/" + key) for key in NET_COUNTERS}}
    return nets


def _gbps(path):
    try:
        return float(read(path, "").split()[0])  # "10.0 Gb/s", per lane
    except (ValueError, IndexError):
        return None


def _thunderbolt():
    """Each Thunderbolt/USB4 peer this box sees: lane speed and count, router generation, and its network interface."""
    links = []
    root = SYS + "/bus/thunderbolt/devices/"
    for dev in sorted(glob.glob(root + "*")):
        if not os.path.exists(dev + "/rx_speed"):
            continue
        name = os.path.basename(dev)
        rx, tx, rx_lanes, tx_lanes = _gbps(dev + "/rx_speed"), _gbps(dev + "/tx_speed"), _int(dev + "/rx_lanes"), _int(dev + "/tx_lanes")
        links.append({
            "device": name, "peer_name": read(dev + "/device_name", None), "peer_vendor": read(dev + "/vendor_name", None),
            "rx_gbps_per_lane": rx, "tx_gbps_per_lane": tx, "rx_lanes": rx_lanes, "tx_lanes": tx_lanes,
            "rx_gbps": rx * rx_lanes if rx and rx_lanes else None, "tx_gbps": tx * tx_lanes if tx and tx_lanes else None,
            "generation": _int(root + name.split("-")[0] + "-0/generation"),
            "net": sorted(os.path.basename(p) for p in glob.glob(dev + "/*/net/*")),
        })
    return links


def _units():
    """llama-server-* and llama-rpc-* units with their state and main PID, from one systemctl call."""
    units, current = [], {}
    text = _run(["systemctl", "--user", "show", "--property=Id,ActiveState,MainPID", "llama-server-*", "llama-rpc-*"])
    for line in text.splitlines() + [""]:
        if not line.strip():
            if current.get("Id", "").startswith(("llama-server-", "llama-rpc-")):
                units.append(current)
            current = {}
            continue
        key, _, value = line.partition("=")
        current[key] = value
    return units


def _rocm_from_env(pid):
    try:
        raw = open(f"{PROC}/{pid}/environ", "rb").read(65536).decode("utf-8", "replace")
    except OSError:
        return None
    for item in raw.split("\0"):
        if item.startswith(("ROCM_PATH=", "LD_LIBRARY_PATH=")):
            for seg in item.split("=", 1)[1].split(":"):
                if "rocm-" in seg:
                    tail = seg.split("rocm-", 1)[1].split(os.sep)[0]
                    if tail and tail[0].isdigit():
                        return tail
    return None


def _identify_engine(pid, exe, args):
    """Identify inference engine from real exe path, cmdline, cwd and BUILT_ROCM (never bare process name)."""
    try:
        cwd = os.path.realpath(f"{PROC}/{pid}/cwd")
    except OSError:
        cwd = ""
    src = os.path.join(home, ".local", "src") + os.sep
    tfp = os.path.join(home, "tfp") + os.sep
    joined = " ".join([exe, cwd] + args)
    joined_low = joined.lower()
    base = os.path.basename(exe).lower() if exe else ""
    tree = None
    for candidate in (exe, cwd, *args):
        if candidate and candidate.startswith(src):
            tree = candidate[len(src):].split(os.sep)[0]
            break
    role = None
    if tree == "strixfold" or (exe and exe.startswith(tfp)) or cwd.startswith(tfp) or base == "tf-dsv41-lanes" or "dsv41" in joined_low:
        name, tree = "StrixFold", tree or "strixfold"
        role = "rank 1 worker" if base == "tf-dsv41-lanes" else "rank 0"
    elif tree == "tensorfold":
        name = "TensorFold"
    elif tree == "strata" or ("serve/server.py" in joined and "strata" in joined_low) or "/strata/terminal/" in joined:
        name, tree = "Strata", tree or "strata"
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
        name = os.path.basename(exe) if exe else None

    rocm_parts = read(os.path.join(os.path.dirname(exe), "..", "BUILT_ROCM"), "").split() if exe else []
    rocm = rocm_parts[-1] if rocm_parts else _rocm_from_env(pid)
    if name == "Strata":
        gpu = f"HIP · ROCm {rocm}" if rocm else "HIP / ROCm"
    elif exe and ("build-vk" in exe or "vulkan" in exe.lower()):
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
    build = os.path.dirname(os.path.dirname(exe[len(src):])) if exe and exe.startswith(src) else (tree or exe or None)
    return name, backend, build


def _server(unit):
    """What a running llama-server (or Strata unit) was started with, read from /proc (no HTTP): engine, model, alias, flags and backend."""
    pid = unit["MainPID"]
    try:
        with open(f"{PROC}/{pid}/cmdline", "rb") as handle:
            args = [a.decode("utf-8", "replace") for a in handle.read().split(b"\0") if a]
        exe = os.path.realpath(f"{PROC}/{pid}/exe")
    except OSError:
        args, exe = [], ""
    flag = lambda *names: next((args[i + 1] for i, a in enumerate(args[:-1]) if a in names), None)
    engine, backend, build = _identify_engine(pid, exe, args)
    ctx = flag("-c", "--ctx-size", "--max-context")
    return {
        "port": int(unit["Id"][len("llama-server-"):].split(".")[0]), "unit": unit["Id"], "state": unit["ActiveState"],
        "pid": int(pid), "alias": flag("-a", "--alias") or (engine if engine != "llama.cpp" else None),
        "model_file": os.path.basename(flag("-m", "--model") or "") or None,
        "ctx": int(ctx) if ctx and ctx.isdigit() else None, "parallel": flag("-np", "--parallel"),
        "engine": engine, "backend": backend, "build": build,
        "metrics_enabled": "--metrics" in args, "slots_enabled": engine == "llama.cpp" and "--no-slots" not in args,
    }


def _fetch(server, timeout=0.5):
    """/slots (on by default) and /metrics (only with --metrics or Halogen) through the server's task queue, bounded in time."""
    def text(path):
        with urllib.request.urlopen(f"http://127.0.0.1:{server['port']}{path}", timeout=timeout) as response:
            return response.read().decode("utf-8", "replace")
    server["slots"] = server["metrics"] = None
    errors = []
    if server["slots_enabled"]:
        try:
            slots = []
            for slot in json.loads(text("/slots")):
                nxt = slot.get("next_token")
                nxt = (nxt[0] if isinstance(nxt, list) and nxt else nxt) or {}
                slots.append({**{k: slot.get(k) for k in SLOT_FIELDS}, "n_decoded": nxt.get("n_decoded"), "n_remain": nxt.get("n_remain")})
            server["slots"] = slots
            if server.get("ctx") is None and slots and isinstance(slots[0].get("n_ctx"), int):
                server["ctx"] = slots[0]["n_ctx"]
        except Exception as error:  # loading, busy past the timeout, or gone
            errors.append(type(error).__name__ + (f": {error.reason}" if hasattr(error, "reason") else ""))
    if server["metrics_enabled"]:
        try:
            metrics = {}
            for line in text("/metrics").splitlines():
                stripped = line.strip()
                match = METRIC.match(stripped)
                if match:
                    try:
                        metrics[match.group(1)] = float(match.group(2))
                    except ValueError:
                        pass
                    continue
                hmatch = HALOGEN_METRIC.match(stripped)
                if hmatch:
                    try:
                        metrics["halogen_" + hmatch.group(1)] = float(hmatch.group(2))
                    except ValueError:
                        pass
                    continue
                bmatch = HALOGEN_BUILD.match(stripped)
                if bmatch and server.get("engine") == "Halogen":
                    ver = bmatch.group(1)[:32]
                    server["build"] = ver
                    server["backend"] = f"ROCm · v{ver}"
            server["metrics"] = metrics
        except Exception as error:
            errors.append(type(error).__name__ + (f": {error.reason}" if hasattr(error, "reason") else ""))
    if errors and server["slots"] is None and server["metrics"] is None:
        server["fetch_error"] = errors[0]


def _timings_and_progress(since):
    """Per-request prompt/generation timings and live 3s progress lines llama-server logs to the journal."""
    text = _run(["journalctl", "--user", "-u", "llama-server-*", "--since", f"@{since:.6f}", "-o", "json", "--no-pager",
                 "-q", "--output-fields=MESSAGE,_PID,_SYSTEMD_USER_UNIT", "--grep", "print_timing:", "-n", "400"])
    requests = {}
    progress = {}
    for line in text.splitlines():
        try:
            entry = json.loads(line)
            msg = entry["MESSAGE"]
        except (ValueError, KeyError, TypeError):
            continue
        if not isinstance(msg, str):
            continue
        unit = entry.get("_SYSTEMD_USER_UNIT", "")
        port = int(unit[len("llama-server-"):].split(".")[0]) if unit.startswith("llama-server-") else None
        pid = int(entry["_PID"]) if str(entry.get("_PID", "")).isdigit() else None
        ts = int(entry["__REALTIME_TIMESTAMP"]) / 1e6 if "__REALTIME_TIMESTAMP" in entry else 0.0
        match = TIMING.search(msg)
        if match:
            slot, task, kind, ms, tokens = int(match[1]), int(match[2]), match[3], float(match[4]), int(match[5])
            key = (entry.get("_PID"), task)
            request = requests.setdefault(key, {
                "t": 0, "port": port, "pid": pid, "slot": slot, "task": task})
            request["t"] = max(request["t"], ts)
            prefix = "prompt" if kind == "prompt eval" else "gen"
            request.update({f"{prefix}_tokens": tokens, f"{prefix}_ms": ms,
                            f"{prefix}_tps": round(tokens * 1000 / ms, 2) if ms > 0 else None})
            continue
        if port is None:
            continue
        m_gen = LIVE_GEN.search(msg)
        if m_gen:
            cur = progress.setdefault((pid, port), {"t": 0.0})
            if ts >= cur["t"]:
                cur.update({"t": ts, "task": int(m_gen[2]), "n_gen_live": int(m_gen[3]),
                            "tg_avg": round(float(m_gen[4]), 2), "tg_3s": round(float(m_gen[5]), 2)})
            continue
        m_pp = LIVE_PP.search(msg)
        if m_pp:
            cur = progress.setdefault((pid, port), {"t": 0.0})
            if ts >= cur["t"]:
                cur.update({"t": ts, "task": int(m_pp[2]), "prompt_progress": round(float(m_pp[4]), 3),
                            "prompt_live_tps": round(float(m_pp[5]), 2)})
    return sorted(requests.values(), key=lambda r: r["t"]), progress


def _timings(since):
    """Per-request prompt and generation timings llama-server logs to the journal (print_timing), since a host time."""
    return _timings_and_progress(since)[0]


def _extra_servers(seen_ports, ss_out=None, sandboxes_out=None):
    """Detect running inference engines outside llama-server-* units (StrixFold, Halogen container, TensorFold, Strata, vLLM)."""
    extra = []
    seen_pids = set()
    if ss_out is None:
        ss_out = _run(["ss", "-tlnpH"], timeout=1)
    for line in ss_out.splitlines():
        parts = line.split()
        if len(parts) < 5 or not parts[3].startswith(("127.0.0.1:", "[::1]:")):
            continue
        try:
            port = int(parts[3].rsplit(":", 1)[1])
        except ValueError:
            continue
        if port in seen_ports:
            continue
        match = re.search(r"pid=(\d+)", line)
        if not match:
            continue
        pid = match.group(1)
        try:
            with open(f"{PROC}/{pid}/cmdline", "rb") as handle:
                args = [a.decode("utf-8", "replace") for a in handle.read().split(b"\0") if a]
            exe = os.path.realpath(f"{PROC}/{pid}/exe")
        except OSError:
            continue
        engine, backend, build = _identify_engine(pid, exe, args)
        if engine not in ("StrixFold", "TensorFold", "Strata", "Halogen", "llama.cpp", "vLLM", "SGLang", "Ollama"):
            continue
        seen_pids.add(pid)
        seen_ports.add(port)
        alias = None
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=0.4) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
                if isinstance(data, dict) and data.get("data"):
                    alias = data["data"][0].get("id")
        except Exception:
            pass
        extra.append({
            "port": port, "unit": None, "state": "active", "pid": int(pid), "alias": alias or engine,
            "model_file": None, "ctx": None, "parallel": None, "engine": engine, "backend": backend, "build": build,
            "metrics_enabled": False, "slots_enabled": False, "slots": None, "metrics": None,
        })

    # StrixFold rank-1 worker (tf-dsv41-lanes; never exposes Thunderbolt IP)
    my_uid = os.getuid()
    for pdir in glob.glob(PROC + "/[0-9]*"):
        pid = os.path.basename(pdir)
        if pid in seen_pids:
            continue
        try:
            if os.stat(pdir).st_uid != my_uid:
                continue
            raw_cmd = open(pdir + "/cmdline", "rb").read(2048)
        except OSError:
            continue
        if b"tf-dsv41-lanes" in raw_cmd:
            args = [a.decode("utf-8", "replace") for a in raw_cmd.split(b"\0") if a]
            try:
                exe = os.path.realpath(f"{PROC}/{pid}/exe")
            except OSError:
                exe = ""
            engine, backend, build = _identify_engine(pid, exe, args)
            extra.append({
                "port": 0, "unit": None, "state": "active", "pid": int(pid), "alias": "dsv41 (rank 1)",
                "model_file": None, "ctx": None, "parallel": None, "engine": engine, "backend": backend, "build": build,
                "metrics_enabled": False, "slots_enabled": False, "slots": None, "metrics": None,
            })

    # Rootless Podman Halogen container (and any active bench-sandbox containers for multi-job visibility)
    ps_out = _run(["podman", "ps", "--format", "json"], timeout=1)
    if ps_out.strip():
        try:
            for c in json.loads(ps_out):
                img = str(c.get("Image") or "")
                cmd = " ".join(c.get("Command") or []) if isinstance(c.get("Command"), list) else str(c.get("Command") or "")
                names = c.get("Names") or []
                cname = str(names[0] if isinstance(names, list) and names else (names or ""))
                if "halogen" not in img.lower() and "flash_serve" not in cmd.lower():
                    if sandboxes_out is not None and ("bench-sandbox" in img.lower() or cname.startswith("bench-")):
                        sandboxes_out.append({
                            "name": cname[:80],
                            "image": os.path.basename(img)[:60],
                            "status": str(c.get("Status") or "running")[:60],
                        })
                    continue
                tag = img.rsplit(":", 1)[1] if ":" in img else None
                short_tag = tag[:12] if (tag and len(tag) >= 32 and re.fullmatch(r"[0-9a-fA-F]+", tag)) else tag
                port = 0
                for pm in (c.get("Ports") or []):
                    if isinstance(pm, dict) and pm.get("host_port") and str(pm.get("host_ip") or "") in ("127.0.0.1", ""):
                        port = int(pm["host_port"])
                        break
                alias = None
                if port and port not in seen_ports:
                    try:
                        with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=0.4) as resp:
                            data = json.loads(resp.read().decode("utf-8", "replace"))
                            if isinstance(data, dict) and data.get("data"):
                                alias = data["data"][0].get("id")
                    except Exception:
                        pass
                can_probe = bool(port and port not in seen_ports)
                extra.append({
                    "port": port, "unit": None, "state": "active", "pid": 0, "alias": alias or "halogen",
                    "model_file": None, "ctx": None, "parallel": None, "engine": "Halogen",
                    "backend": f"ROCm · container {short_tag}" if short_tag else "ROCm (container)", "build": short_tag,
                    "metrics_enabled": can_probe, "slots_enabled": can_probe, "slots": None, "metrics": None,
                })
        except ValueError:
            pass
    return extra


def _read_regular_tail(path, cap=4096):
    """Read up to the last `cap` bytes of a regular file without following symlinks. Returns (size, mtime, text) or None."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            return None
        size = info.st_size
        if size > cap:
            os.lseek(fd, size - cap, os.SEEK_SET)
        data = os.read(fd, cap)
        return size, round(info.st_mtime, 1), data.decode("utf-8", "replace")
    except OSError:
        return None
    finally:
        os.close(fd)


def _last_progress_line(text):
    """Extract the most recent meaningful line (splitting \\r and \\n) and optional tqdm step tuple."""
    if not text:
        return None, None
    last = None
    for part in re.split(r"[\r\n]+", text):
        cleaned = ANSI_RE.sub("", part).strip()
        if cleaned:
            last = cleaned[:240]
    if not last:
        return None, None
    m = TQDM_STEP.search(last)
    step = {"pct": int(m.group(1)), "cur": int(m.group(2)), "tot": int(m.group(3)),
            "timing": (m.group(4) or "").strip()[:60]} if m else None
    return last, step


def _gpu_lock(now):
    """Read-only inspection of $XDG_RUNTIME_DIR/bench-gpu.lock (never calls flock)."""
    path = LOCK_PATH
    if path is None:
        if PROC != "/proc":
            return None
        xdg = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        path = os.path.join(xdg, "bench-gpu.lock")
    tail = _read_regular_tail(path, cap=4096)
    if not tail:
        return {"held": False}
    _, mtime, text = tail
    if not text.strip():
        return {"held": False}
    try:
        data = json.loads(text)
    except ValueError:
        return {"held": False}
    if not isinstance(data, dict):
        return {"held": False}
    host_pid = data.get("host_pid")
    if isinstance(host_pid, int) and host_pid > 1:
        if not os.path.exists(f"{PROC}/{host_pid}"):
            return {"held": False}
    elif now - mtime > 3600:
        return {"held": False}
    started = data.get("started")
    return {
        "held": True,
        "owner": str(data.get("owner") or "")[:40],
        "run_id": str(data.get("run_id") or "")[:120],
        "host_pid": host_pid if isinstance(host_pid, int) else None,
        "started": float(started) if isinstance(started, (int, float)) else None,
    }


def _comfyui(ss_out, now):
    """Detect a running loopback ComfyUI instance on 127.0.0.1:8188 and read queue/log progress (read-only)."""
    pid = None
    for line in (ss_out or "").splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[3] not in ("127.0.0.1:8188", "[::1]:8188"):
            continue
        match = re.search(r"pid=(\d+)", line)
        if match:
            pid = match.group(1)
            break
    if not pid:
        return None
    try:
        with open(f"{PROC}/{pid}/cmdline", "rb") as handle:
            args = [a.decode("utf-8", "replace") for a in handle.read().split(b"\0") if a]
    except OSError:
        return None
    joined = " ".join(args).lower()
    if "comfy" not in joined and "main.py" not in joined:
        return None
    tree = None
    for idx, arg in enumerate(args):
        if arg == "--models-directory" and idx + 1 < len(args):
            tree = os.path.basename(args[idx + 1].rstrip("/"))[:60]
            break
        if arg.startswith("--models-directory="):
            tree = os.path.basename(arg.split("=", 1)[1].rstrip("/"))[:60]
            break

    q_run, q_pend, version = 0, 0, None
    try:
        with urllib.request.urlopen("http://127.0.0.1:8188/queue", timeout=0.35) as resp:
            qdata = json.loads(resp.read().decode("utf-8", "replace"))
            if isinstance(qdata, dict):
                q_run = len(qdata.get("queue_running") or [])
                q_pend = len(qdata.get("queue_pending") or [])
    except Exception:
        pass
    try:
        with urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=0.35) as resp:
            sdata = json.loads(resp.read().decode("utf-8", "replace"))
            if isinstance(sdata, dict) and isinstance(sdata.get("system"), dict):
                ver = sdata["system"].get("comfyui_version")
                if ver:
                    version = str(ver)[:32]
    except Exception:
        pass

    cache_root = os.path.realpath(os.path.join(home, ".cache"))
    log_path, log_rel = None, None
    for fd_name in ("1", "2"):
        try:
            cand = os.path.realpath(f"{PROC}/{pid}/fd/{fd_name}")
        except OSError:
            continue
        if cand.startswith(cache_root + os.sep) and cand.endswith(".log"):
            log_path = cand
            log_rel = os.path.relpath(cand, cache_root)
            break
    last_line, step, log_bytes, log_mtime = None, None, None, None
    if log_path:
        tail = _read_regular_tail(log_path, cap=4096)
        if tail:
            log_bytes, log_mtime, text = tail
            last_line, step = _last_progress_line(text)

    fixture_line, fixture_mtime = None, None
    make_log = os.path.join(cache_root, "bench-fixtures", "make.log")
    ftail = _read_regular_tail(make_log, cap=4096)
    if ftail and now - ftail[1] < 21600:
        fixture_mtime = ftail[1]
        fixture_line, _ = _last_progress_line(ftail[2])

    return {
        "up": True, "port": 8188, "pid": int(pid), "tree": tree, "version": version,
        "running": q_run, "pending": q_pend,
        "step_pct": step["pct"] if step else None,
        "step_cur": step["cur"] if step else None,
        "step_tot": step["tot"] if step else None,
        "step_timing": step["timing"] if step else None,
        "last_line": last_line, "log_rel": log_rel, "log_bytes": log_bytes, "log_mtime": log_mtime,
        "fixture_line": fixture_line, "fixture_mtime": fixture_mtime,
    }


def _desktop(ss_out):
    """Read-only Wayland/Hyprland display and wayshare listener health (no IPs or window titles)."""
    if PROC != "/proc":
        return None
    wayshare_up = any(len(ln.split()) >= 4 and ln.split()[3].endswith(":5900") for ln in (ss_out or "").splitlines())
    rdp_up = any(len(ln.split()) >= 4 and ln.split()[3].endswith(":3389") for ln in (ss_out or "").splitlines())
    xdg = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if not sig:
        hdir = os.path.join(xdg, "hypr")
        try:
            subs = sorted(
                (os.path.join(hdir, d) for d in os.listdir(hdir) if os.path.isdir(os.path.join(hdir, d))),
                key=os.path.getmtime, reverse=True,
            )
            if subs:
                sig = os.path.basename(subs[0])
        except OSError:
            sig = None
    monitors = []
    locked = False
    if sig:
        try:
            env = dict(os.environ, XDG_RUNTIME_DIR=xdg, HYPRLAND_INSTANCE_SIGNATURE=sig)
            out = subprocess.run(["hyprctl", "monitors", "all", "-j"], env=env, capture_output=True, text=True, timeout=0.6).stdout
            if out.strip():
                for m in json.loads(out):
                    if isinstance(m, dict) and m.get("name"):
                        blocked = m.get("solitaryBlockedBy") or []
                        if isinstance(blocked, list) and any("LOCK" in str(b).upper() for b in blocked):
                            locked = True
                        monitors.append({
                            "name": str(m["name"])[:32],
                            "width": int(m.get("width") or 0),
                            "height": int(m.get("height") or 0),
                            "dpms": bool(m.get("dpmsStatus")),
                            "disabled": bool(m.get("disabled")),
                        })
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    enabled = [m for m in monitors if not m["disabled"]]
    fallback = bool(enabled) and all(m["name"] == "FALLBACK" for m in enabled)
    dpms_off = bool(enabled) and all(not m["dpms"] for m in enabled)
    if fallback:
        status = "fallback"
        note = "Hyprland is on FALLBACK (no HDMI or virtual monitor); restart wayshare.service on this host to create HEADLESS-1."
    elif not wayshare_up:
        status = "no_wayshare"
        note = "wayshare Screen Sharing listener (:5900) is not running."
    elif dpms_off:
        status = "asleep"
        note = "Display is asleep (DPMS off)" + (" and locked" if locked else "") + "; clicking Wake or the desktop canvas turns it on."
    elif locked:
        status = "locked"
        note = "Omarchy session is locked (Enter Password); click the desktop canvas or use the masked input box and press Enter."
    elif enabled:
        status = "ready"
        note = None
    else:
        status = "unknown"
        note = None
    return {
        "wayshare_up": wayshare_up, "rdp_up": rdp_up, "monitors": monitors,
        "fallback": fallback, "dpms_off": dpms_off, "locked": locked, "status": status, "note": note,
    }


KNOWN_WEB_PORTS = {
    7860: ("Gradio", "gradio"),
    8188: ("ComfyUI", "comfy"),
    8189: ("ComfyUI", "comfy"),
    8888: ("Jupyter", "jupyter"),
    6006: ("TensorBoard", "tensorboard"),
    3000: ("Open WebUI", "open-webui"),
    8080: ("Web UI", "open-webui"),
}


def _web_uis(ss_out, servers, comfyui):
    """Discover interactive loopback web interfaces running on this host (ComfyUI, llama.cpp WebUI, Gradio, etc.)."""
    found = []
    seen_ports = set()
    if isinstance(comfyui, dict) and comfyui.get("up") and comfyui.get("port"):
        p = int(comfyui["port"])
        seen_ports.add(p)
        found.append({
            "id": f"comfyui-{p}", "name": "ComfyUI", "detail": comfyui.get("tree") or f":{p}",
            "port": p, "url": f"http://127.0.0.1:{p}/", "kind": "comfyui",
        })
    for srv in servers or []:
        port = srv.get("port")
        if srv.get("engine") != "llama.cpp" or not isinstance(port, int) or not (18083 <= port <= 18099) or port in seen_ports:
            continue
        pid = srv.get("pid")
        no_ui = False
        if pid:
            try:
                raw = open(f"{PROC}/{pid}/cmdline", "rb").read(4096)
                no_ui = b"--no-webui" in raw
            except OSError:
                pass
        if no_ui:
            continue
        seen_ports.add(port)
        alias = srv.get("alias") or f":{port}"
        found.append({
            "id": f"llama-{port}", "name": f"llama.cpp ({alias})", "detail": f":{port}",
            "port": port, "url": f"http://127.0.0.1:{port}/", "kind": "llama",
        })
    for line in (ss_out or "").splitlines():
        parts = line.split()
        if len(parts) < 5 or not parts[3].startswith(("127.0.0.1:", "[::1]:")):
            continue
        try:
            port = int(parts[3].rsplit(":", 1)[1])
        except ValueError:
            continue
        if port in seen_ports or port not in KNOWN_WEB_PORTS:
            continue
        m = re.search(r"pid=(\d+)", line)
        if not m:
            continue
        pid = m.group(1)
        label, token = KNOWN_WEB_PORTS[port]
        try:
            cmd = open(f"{PROC}/{pid}/cmdline", "rb").read(2048).decode("utf-8", "replace").lower()
        except OSError:
            continue
        if token not in cmd and not (port in (8188, 8189) and "main.py" in cmd):
            continue
        seen_ports.add(port)
        found.append({
            "id": f"{token}-{port}", "name": label, "detail": f":{port}",
            "port": port, "url": f"http://127.0.0.1:{port}/", "kind": token,
        })
    return found


def _os_info():
    """Read OS identity from /etc/os-release (only on real Linux hosts, not fake-proc selftests)."""
    if PROC != "/proc":
        return None
    raw = read("/etc/os-release", "")
    if not raw:
        return None
    fields = {}
    for line in raw.splitlines():
        if "=" not in line:
            continue
        k, _, v = line.partition("=")
        fields[k.strip()] = v.strip().strip('"').strip("'")
    oid = fields.get("ID")
    name = fields.get("NAME") or fields.get("PRETTY_NAME")
    if not oid and not name:
        return None
    return {"id": str(oid or "")[:32], "name": str(name or oid)[:40], "version": str(fields.get("VERSION_ID") or "")[:24]}


def telemetry_sample(since=None):
    started, now = time.monotonic(), time.time()
    absent = {
        "gpu_busy_pct": "not reported: gpu_busy_percent reads 100 on an idle Strix Halo",
        "wall_power_w": "no wall meter connected (optional: ~/.cache/bench-suite/wall-power.json); amdgpu PPT is SoC package power",
        "front_leds": "no Linux sysfs/ACPI/WMI/USB-HID sensor for the BOSGAME M5 physical front RGB bar or mode button; dashboard front LEDs are synthesized from live PPT, GTT, TB4 and lock telemetry",
    }
    sensors = _hwmon(absent)
    gpu_metrics = _gpu_metrics()
    if gpu_metrics and gpu_metrics.get("gfx_act_pct") is not None:
        absent.pop("gpu_busy_pct", None)
    wall_power = _wall_power(now, absent)
    nets = _net()
    tb_rtt = [None]
    def probe_rtt():
        tb_rtt[0] = _tb_rtt_us(nets)
    rtt_thread = threading.Thread(target=probe_rtt, daemon=True)
    rtt_thread.start()
    units = _units()
    servers = [_server(u) for u in units if u["Id"].startswith("llama-server-")
               and u.get("ActiveState") in ("active", "activating", "reloading") and u.get("MainPID", "0") not in ("", "0")]
    threads = [threading.Thread(target=_fetch, args=(s,), daemon=True) for s in servers]
    for thread in threads:
        thread.start()
    requests, progress = _timings_and_progress(since if since is not None else now - WINDOW_S)
    for thread in threads:
        thread.join(1.5)
    rtt_thread.join(1.2)
    ss_out = _run(["ss", "-tlnpH"], timeout=1)
    sandboxes = []
    extra = _extra_servers({s["port"] for s in servers if s.get("port")}, ss_out=ss_out, sandboxes_out=sandboxes)
    extra_threads = [threading.Thread(target=_fetch, args=(s,), daemon=True)
                     for s in extra if s.get("port") and (s.get("slots_enabled") or s.get("metrics_enabled"))]
    for thread in extra_threads:
        thread.start()
    for thread in extra_threads:
        thread.join(1.0)
    servers.extend(extra)
    gpu_lock = _gpu_lock(now)
    comfyui = _comfyui(ss_out, now)
    desktop = _desktop(ss_out)
    web_uis = _web_uis(ss_out, servers, comfyui)
    for server in servers:
        if not server["metrics_enabled"]:
            server["metrics_note"] = "started without --metrics; tokens/s and KV cache come from /slots and journal timings"
        prog = progress.get((server.get("pid"), server.get("port")))
        if prog and now - prog.get("t", 0) < 15:
            server["progress"] = {k: v for k, v in prog.items() if k != "t"}
    meminfo = dict(line.split(":", 1) for line in read(PROC + "/meminfo", "").splitlines() if ":" in line)
    kib = lambda key: int(meminfo[key].split()[0]) * 1024 if key in meminfo else None
    stat_lines = read(PROC + "/stat", "").splitlines()
    rpc = next(({"unit": u["Id"], "state": u.get("ActiveState")} for u in units if u["Id"].startswith("llama-rpc-")), None)
    return {
        "t": round(now, 3), "mono": round(time.monotonic(), 3), "boot_id": read(PROC + "/sys/kernel/random/boot_id", None),
        "temp_c": sensors["temp"], "power_w": sensors["power"], "freq_mhz": sensors["freq"], "volt_mv": sensors["in"],
        "fan_rpm": sensors["fan"], "gpu_mem": _gpu_mem(), "gpu_metrics": gpu_metrics, "wall_power": wall_power,
        "disk": _disk_root(),
        "mem": {"total": kib("MemTotal"), "available": kib("MemAvailable"), "swap_total": kib("SwapTotal"), "swap_free": kib("SwapFree")},
        "cpu": {"count": os.cpu_count(), "load1": float(read(PROC + "/loadavg", "0").split()[0]),
                "jiffies": [int(x) for x in stat_lines[0].split()[1:]] if stat_lines and stat_lines[0].startswith("cpu ") else None},
        "net": nets, "thunderbolt": _thunderbolt(), "tb_rtt_us": tb_rtt[0], "servers": servers, "rpc": rpc, "requests": requests,
        "gpu_lock": gpu_lock, "comfyui": comfyui, "desktop": desktop, "web_uis": web_uis, "sandboxes": sandboxes, "os": _os_info(),
        "absent": absent, "cost_ms": round((time.monotonic() - started) * 1000, 1),
    }


if __name__ == "__main__":
    if sys.argv[1:2] != ["telemetry"]:
        raise SystemExit("usage: python3 - telemetry [SINCE]")
    since = float(sys.argv[2]) if len(sys.argv) > 2 else None
    if since is not None and not 0 < since < 1e11:
        raise SystemExit("SINCE must be a Unix time")
    print(json.dumps({"telemetry": telemetry_sample(since)}))
