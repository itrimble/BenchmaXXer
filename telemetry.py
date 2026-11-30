#!/usr/bin/env python3
"""Local AI Lab telemetry: poll the Strix hosts every 1-2 s, turn counters into rates, keep ~10 minutes per host.

Each poll pipes probe_telemetry.py (stdlib only; the model-library probe_host.py is separate) to the host
(`python3 - telemetry SINCE`) over fleet.ssh's shared SSH connection, so
no ports or agents are added on the hosts. Everything below is measured on the box; a sensor the box does not have
is listed under "absent" with the reason and never filled in. Rates use the host's monotonic clock, not SSH timing.

    python3 telemetry.py --once            # two polls, one interval apart, then print snapshot() as JSON
    python3 telemetry.py --watch           # one line per host per poll (TUI-style meters)
    python3 telemetry.py --watch --jsonl   # the latest point per host as JSON lines

snapshot() shape (schema "local-ai-lab.telemetry/1"; null means not measured in that sample):

{
  "schema": "local-ai-lab.telemetry/1",
  "generated_at": 1795641896.8,              # Unix time on the machine running telemetry.py
  "interval_s": 1.5, "window_s": 600,
  "hosts": {
    "<host>": {
      "online": true, "error": null,          # error: last poll's failure text (host stays listed while offline)
      "last_poll_at": 1795641896.1,           # local Unix time of the last successful poll
      "rtt_ms": 61.0,                         # SSH round trip of the last poll, probe included
      "absent": {"fan_rpm": "no fan tachometer (fan*_input) in any hwmon chip", ...},
      "thunderbolt": [{"device": "1-2", "peer_name": "strix2", "rx_gbps_per_lane": 10.0, "tx_gbps_per_lane": 10.0,
                       "rx_lanes": 2, "tx_lanes": 2, "rx_gbps": 20.0, "tx_gbps": 20.0, "generation": 4,
                       "net": ["thunderbolt0"]}],
      "servers": [                            # llama-server units running now
        {"port": 18083, "pid": 266919, "alias": "mellum", "model_file": "Mellum...gguf", "backend": "ROCm 10.2.0" | "Vulkan" |
         "RPC + ROCm 10.2.0", "ctx": 65536, "build": "llama.cpp/build", "metrics_enabled": false,
         "slots_enabled": true, "n_slots": 4, "busy_slots": 0,
         "gen_tps": 0.0, "prompt_tps": 0.0,   # live, from /slots counter deltas (see notes)
         "metrics_rates": null | {"gen_tps": .., "prompt_tps": .., "gen_speed_tps": .., "prompt_speed_tps": ..},
         "last_request": {...} | null}        # newest entry of "requests" for this server (same port and pid)
      ],
      "requests": [                           # completed requests in the window, oldest first, from llama-server's
        {"t": 1795639803.41, "port": 18083,   # own print_timing log lines (exact per-request numbers);
         "pid": 266919, "alias": "mellum",    # alias is null for a server process the sampler never saw running
         "slot": 3, "task": 2377,
         "prompt_tokens": 601, "prompt_ms": 282.48, "prompt_tps": 2127.6,
         "gen_tokens": 96, "gen_ms": 963.44, "gen_tps": 99.6}
      ],
      "series": [                             # one point per poll, oldest first (snapshot(max_points=N) trims)
        {"t": 1795641896.79,                  # host Unix time of the sample
         "dt_s": 1.52,                        # host-monotonic seconds since the previous point (null on the first)
         "probe_ms": 41.2,                    # time the probe spent on the host
         "power_w": {"amdgpu/PPT": 18.9, "amdgpu/PPT avg": 18.9},
         "temp_c": {"amdgpu/edge": 40.0, "k10temp/Tctl": 57.2, "nvme/Composite": 41.9, "nvme/Sensor 1": 41.9,
                    "acpitz/temp1": 54.0, "r8169_0_c100:00/temp1": 51.0, "mt7925_phy0/temp1": 40.0},
         "freq_mhz": {"amdgpu/sclk": 600},
         "gpu": {"gtt_used_gib": 9.1, "gtt_total_gib": 120.0, "vram_used_gib": 0.3, "vram_total_gib": 0.5},
         "mem": {"total_gib": 124.0, "available_gib": 96.2, "swap_used_gib": 0.0},
         "cpu": {"pct": 3.1, "load1": 0.15, "count": 32},
         "net": {"thunderbolt0": {"rx_mbps": 0.01, "tx_mbps": 0.0, "speed_mbps": 20000, "oper": "up",
                                  "rx_bytes": 301710397369, "tx_bytes": 376842059, "errors": 0, "dropped": 0},
                 "eno1": {...}},
         "servers": [{"port": 18083, "alias": "mellum", "gen_tps": 0.0, "prompt_tps": 0.0, "busy_slots": 0}],
         "rpc": null | {"unit": "llama-rpc-50052.service", "state": "active"}}
      ]
    }
  },
  "interconnect": {"thunderbolt0": {"capacity_mbps": 20000, "hosts": {"strix1": {"rx_mbps": .., "tx_mbps": ..}, ...}}},
  "models": {"<host>/<alias>": {"host", "port", "backend", "gen_tps", "prompt_tps", "requests": N,
                                "last_gen_tps", "last_prompt_tps", "mean_gen_tps", "mean_prompt_tps"}}
}

Notes for the UI:
- Live tokens/s (gen_tps, prompt_tps) are deltas of /slots counters between polls. Tokens of a request that ended
  between two polls are not seen there, so live rates under-read short requests; the "requests" list carries the exact
  per-request numbers llama-server logged. When a server runs with --metrics, metrics_rates gives counter-based rates
  (gen_tps = tokens per wall second, gen_speed_tps = tokens per second of generation time).
- PPT is SoC package power from the SMU, not wall power. There is no fan RPM sensor and gpu_busy_percent is excluded.
- Thunderbolt rates come from thunderbolt0's byte counters; the probe never prints link-local addresses or MACs.
"""
import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import threading
import time

import fleet

SCHEMA = "local-ai-lab.telemetry/1"
PROBE = (Path(__file__).resolve().parent / "probe_telemetry.py").read_text()
DEFAULT_HOSTS = ("strix1", "strix2")
GIB = 2**30


def _gib(value, digits=1):
    return round(value / GIB, digits) if isinstance(value, (int, float)) else None


def _rate(cur, prev, dt, scale=1.0):
    """Counter delta per second; None across a counter reset, a missing value or a zero interval."""
    if cur is None or prev is None or not dt or dt <= 0 or cur < prev:
        return None
    return (cur - prev) * scale / dt


def _slot_tokens(cur_slots, prev_slots):
    """Prompt and generated tokens processed since the previous poll, from /slots counters."""
    prev = {s.get("id"): s for s in prev_slots or []}
    prompt = gen = 0
    for slot in cur_slots or []:
        if not slot.get("is_processing"):
            continue  # an idle slot reports zeroed counters; its last request is in "requests"
        before = prev.get(slot.get("id")) or {}
        same = before.get("id_task") == slot.get("id_task") and before.get("is_processing")
        for key, base in (("n_prompt_tokens_processed", "prompt"), ("n_decoded", "gen")):
            now, then = slot.get(key) or 0, (before.get(key) or 0) if same else 0
            delta = max(0, now - then)  # a new task started after the previous poll: count all of it
            if base == "prompt":
                prompt += delta
            else:
                gen += delta
    return prompt, gen


def slot_stage(slots, fetch_error=None):
    """What the server is doing right now, from /slots only: idle, prefill (a busy slot has decoded nothing yet) or
    decode. Also the first busy slot's decoded/remaining tokens and the tokens it holds against its context."""
    if slots is None:
        return {"stage": "no /slots answer" if fetch_error else None, "decoded": None, "remain": None,
                "slot_tokens": None, "slot_ctx": None}
    busy = [s for s in slots if s.get("is_processing")]
    if not busy:
        return {"stage": "idle", "decoded": None, "remain": None, "slot_tokens": None, "slot_ctx": None}
    decoding = [s for s in busy if (s.get("n_decoded") or 0) > 0]
    stage = "decode" if len(decoding) == len(busy) else "prefill" if not decoding else "prefill + decode"
    first = busy[0]
    held = (first.get("n_prompt_tokens") or 0) + (first.get("n_decoded") or 0)
    return {"stage": stage, "decoded": first.get("n_decoded"), "remain": first.get("n_remain"),
            "slot_tokens": held or None, "slot_ctx": first.get("n_ctx")}


def derive(prev, cur):
    """Turn one raw probe sample (and the one before it) into a chart point. Pure: tested in selftests/telemetry."""
    dt = None
    if prev and prev.get("boot_id") == cur.get("boot_id") and cur.get("mono") is not None and prev.get("mono") is not None:
        dt = round(cur["mono"] - prev["mono"], 3)
    gpu, mem, cpu = cur.get("gpu_mem") or {}, cur.get("mem") or {}, cur.get("cpu") or {}
    pct = None
    if prev and dt and cpu.get("jiffies") and (prev.get("cpu") or {}).get("jiffies"):
        a, b = prev["cpu"]["jiffies"], cpu["jiffies"]
        total = sum(b) - sum(a)
        idle = (b[3] + b[4]) - (a[3] + a[4])  # idle + iowait
        pct = round(100 * (total - idle) / total, 1) if total > 0 else None
    swap_used = (mem["swap_total"] - mem["swap_free"]) if mem.get("swap_total") is not None and mem.get("swap_free") is not None else None
    net = {}
    for name, iface in (cur.get("net") or {}).items():
        before = ((prev or {}).get("net") or {}).get(name) or {}
        rx, tx = _rate(iface.get("rx_bytes"), before.get("rx_bytes"), dt, 8e-6), _rate(iface.get("tx_bytes"), before.get("tx_bytes"), dt, 8e-6)
        net[name] = {"rx_mbps": round(rx, 3) if rx is not None else None, "tx_mbps": round(tx, 3) if tx is not None else None,
                     "speed_mbps": iface.get("speed_mbps"), "oper": iface.get("oper"),
                     "rx_bytes": iface.get("rx_bytes"), "tx_bytes": iface.get("tx_bytes"),
                     "errors": sum(iface.get(k) or 0 for k in ("rx_errors", "tx_errors")),
                     "dropped": sum(iface.get(k) or 0 for k in ("rx_dropped", "tx_dropped"))}
    prev_servers = {(s["port"], s.get("pid")): s for s in (prev or {}).get("servers") or []}
    servers = []
    for server in cur.get("servers") or []:
        before = prev_servers.get((server["port"], server.get("pid")))
        slots = server.get("slots")
        has_slot_state = bool(slots) and any(s.get("is_processing") is not None for s in slots)
        entry = {"port": server["port"], "alias": server.get("alias"), "engine": server.get("engine"),
                 "busy_slots": None, "gen_tps": None, "prompt_tps": None,
                 "metrics_rates": None, "metrics_gen_avg_tps": None, "metrics_prompt_avg_tps": None,
                 "busy_for_s": None, "draft_accept_pct": None,
                 "kv_pct": None, "kv_cached_pct": None, "kv_tokens": None, "kv_source": None,
                 **(slot_stage(slots, server.get("fetch_error")) if (has_slot_state or not server.get("metrics"))
                    else {"stage": None, "decoded": None, "remain": None, "slot_tokens": None, "slot_ctx": None})}
        if has_slot_state:
            entry["busy_slots"] = sum(1 for s in slots if s.get("is_processing"))
            total_ctx = sum((s.get("n_ctx") or 0) for s in slots)
            if total_ctx > 0:
                held_tok = sum(((s.get("n_prompt_tokens") or 0) + (s.get("n_decoded") or 0)) for s in slots if s.get("is_processing"))
                cached_tok = sum((s.get("n_prompt_tokens_cache") or 0) for s in slots if s.get("is_processing"))
                entry["kv_pct"] = round(100.0 * held_tok / total_ctx, 1)
                entry["kv_cached_pct"] = round(100.0 * cached_tok / total_ctx, 1)
                entry["kv_tokens"] = held_tok
                entry["kv_source"] = "/slots"
            if before is not None and before.get("slots") is not None and dt:
                prompt, gen = _slot_tokens(slots, before["slots"])
                entry["prompt_tps"], entry["gen_tps"] = round(prompt / dt, 2), round(gen / dt, 2)
        elif slots is not None and not server.get("metrics"):
            entry["busy_slots"] = 0
            if before is not None and before.get("slots") is not None and dt:
                entry["prompt_tps"], entry["gen_tps"] = 0.0, 0.0
        metrics, old = server.get("metrics"), (before or {}).get("metrics")
        if metrics:
            if isinstance(metrics.get("kv_cache_usage_ratio"), (int, float)):
                entry["kv_pct"] = round(float(metrics["kv_cache_usage_ratio"]) * 100.0, 1)
                if isinstance(metrics.get("kv_cache_tokens"), (int, float)):
                    entry["kv_tokens"] = int(metrics["kv_cache_tokens"])
                entry["kv_source"] = "/metrics"
            gen_tot, gen_sec = metrics.get("tokens_predicted_total"), metrics.get("tokens_predicted_seconds_total")
            pp_tot, pp_sec = metrics.get("prompt_tokens_total"), metrics.get("prompt_seconds_total")
            if isinstance(gen_tot, (int, float)) and isinstance(gen_sec, (int, float)) and gen_tot > 0 and gen_sec > 0:
                entry["metrics_gen_avg_tps"] = round(gen_tot / gen_sec, 2)
            if isinstance(pp_tot, (int, float)) and isinstance(pp_sec, (int, float)) and pp_tot > 0 and pp_sec > 0:
                entry["metrics_prompt_avg_tps"] = round(pp_tot / pp_sec, 2)
            draft_tot, draft_acc = metrics.get("halogen_draft_tokens_total"), metrics.get("halogen_draft_tokens_accepted_total")
            if isinstance(draft_tot, (int, float)) and isinstance(draft_acc, (int, float)) and draft_tot > 0:
                entry["draft_accept_pct"] = round(100.0 * draft_acc / draft_tot, 1)
            if old and dt:
                pick = lambda key: (metrics.get(key), old.get(key))
                gen_tok, prompt_tok = pick("tokens_predicted_total"), pick("prompt_tokens_total")
                gen_s, prompt_s = pick("tokens_predicted_seconds_total"), pick("prompt_seconds_total")
                speed = lambda tok, sec: (round((tok[0] - tok[1]) / (sec[0] - sec[1]), 2)
                                          if None not in tok + sec and sec[0] > sec[1] and tok[0] >= tok[1] else None)
                entry["metrics_rates"] = {
                    "gen_tps": _round(_rate(*gen_tok, dt)), "prompt_tps": _round(_rate(*prompt_tok, dt)),
                    "gen_speed_tps": speed(gen_tok, gen_s), "prompt_speed_tps": speed(prompt_tok, prompt_s),
                    "requests_processing": metrics.get("requests_processing"), "requests_deferred": metrics.get("requests_deferred")}
            if not has_slot_state:
                if isinstance(metrics.get("requests_processing"), (int, float)):
                    busy = int(metrics["requests_processing"])
                    entry["busy_slots"] = busy
                    entry["stage"] = "decode" if busy > 0 else "idle"
                if isinstance(metrics.get("halogen_busy_for_seconds"), (int, float)) and (entry.get("busy_slots") or 0) > 0:
                    entry["busy_for_s"] = round(float(metrics["halogen_busy_for_seconds"]), 1)
                if entry.get("kv_tokens") is not None:
                    pool_ctx = metrics.get("halogen_kv_pool_positions") or server.get("ctx")
                    if isinstance(pool_ctx, (int, float)) and pool_ctx > 0:
                        entry["slot_tokens"] = entry["kv_tokens"]
                        entry["slot_ctx"] = int(pool_ctx)
                mr = entry.get("metrics_rates") or {}
                if mr.get("gen_speed_tps") is not None:
                    entry["gen_tps"] = mr["gen_speed_tps"]
                elif isinstance(metrics.get("predicted_tokens_seconds"), (int, float)) and metrics["predicted_tokens_seconds"] > 0:
                    entry["gen_tps"] = round(float(metrics["predicted_tokens_seconds"]), 2)
                elif (entry.get("busy_slots") or 0) == 0:
                    entry["gen_tps"] = 0.0
                if mr.get("prompt_speed_tps") is not None:
                    entry["prompt_tps"] = mr["prompt_speed_tps"]
                elif isinstance(metrics.get("prompt_tokens_seconds"), (int, float)) and metrics["prompt_tokens_seconds"] > 0:
                    entry["prompt_tps"] = round(float(metrics["prompt_tokens_seconds"]), 2)
                elif (entry.get("busy_slots") or 0) == 0:
                    entry["prompt_tps"] = 0.0
        servers.append(entry)
    disk = cur.get("disk") or {}
    return {
        "t": cur.get("t"), "dt_s": dt, "probe_ms": cur.get("cost_ms"),
        "power_w": cur.get("power_w") or {}, "temp_c": cur.get("temp_c") or {}, "freq_mhz": cur.get("freq_mhz") or {},
        "volt_mv": cur.get("volt_mv") or {}, "fan_rpm": cur.get("fan_rpm") or {},
        "gpu": {"gtt_used_gib": _gib(gpu.get("gtt_used")), "gtt_total_gib": _gib(gpu.get("gtt_total")),
                "vram_used_gib": _gib(gpu.get("vram_used"), 2), "vram_total_gib": _gib(gpu.get("vram_total"), 2)},
        "disk": {"total_gib": _gib(disk.get("total")), "free_gib": _gib(disk.get("free")),
                 "used_gib": _gib(disk.get("used")), "used_pct": disk.get("used_pct")},
        "mem": {"total_gib": _gib(mem.get("total")), "available_gib": _gib(mem.get("available")), "swap_used_gib": _gib(swap_used)},
        "cpu": {"pct": pct, "load1": cpu.get("load1"), "count": cpu.get("count")},
        "net": net, "tb_rtt_us": cur.get("tb_rtt_us"), "gpu_metrics": cur.get("gpu_metrics"),
        "wall_power": cur.get("wall_power"), "servers": servers, "rpc": cur.get("rpc"),
    }


def _round(value, digits=2):
    return round(value, digits) if value is not None else None


class HostSampler:
    """Polls one host and keeps its points and completed requests for `window` seconds."""

    def __init__(self, host, interval=1.5, window=600):
        self.host, self.interval, self.window = fleet.check_name(host, "host"), interval, window
        self.points = deque(maxlen=int(window / max(interval, 0.5)) + 8)
        self.requests = deque(maxlen=2000)
        self.seen = deque(maxlen=4000)
        self.aliases = {}  # pid -> alias of every server seen running; requests of a pid never seen keep alias null
        self.raw = None
        self.since = None
        self.error, self.last_poll_at, self.rtt_ms = None, None, None
        self.lock = threading.Lock()

    def poll(self):
        started = time.time()
        command = "python3 - telemetry" + (f" {self.since:.3f}" if self.since else "")
        try:
            raw = json.loads(fleet.ssh(self.host, command, stdin=PROBE, timeout=15))["telemetry"]
        except Exception as error:  # offline, SSH refused, probe failure: keep the host listed with the reason
            with self.lock:
                self.error = str(error)[-400:]
            return False
        with self.lock:
            self.rtt_ms = round((time.time() - started) * 1000, 1)
            self.last_poll_at, self.error = time.time(), None
            prev_raw = self.raw
            point = derive(prev_raw, raw)
            self.points.append(point)
            self.raw = raw
            for server in raw.get("servers") or []:
                self.aliases[server.get("pid")] = server.get("alias")
            for request in raw.get("requests") or []:
                key = (request.get("pid"), request.get("task"), request.get("port"))
                if key in self.seen:
                    continue
                self.seen.append(key)
                self.requests.append({**request, "alias": self.aliases.get(request.get("pid"))})
            # For /metrics-only engines (e.g. Halogen container, no llama-server journal), synthesize per-turn
            # request records from exact server-reported counter deltas when counters advance.
            prev_by_srv = {(s.get("port"), s.get("pid")): s for s in (prev_raw or {}).get("servers") or []}
            for server in raw.get("servers") or []:
                slots = server.get("slots")
                has_slot_state = bool(slots) and any(s.get("is_processing") is not None for s in slots)
                metrics = server.get("metrics")
                if has_slot_state or not metrics:
                    continue
                before_m = (prev_by_srv.get((server.get("port"), server.get("pid"))) or {}).get("metrics")
                req_rec = None
                if before_m:
                    dg_tok = (metrics.get("tokens_predicted_total") or 0) - (before_m.get("tokens_predicted_total") or 0)
                    dg_s = (metrics.get("tokens_predicted_seconds_total") or 0) - (before_m.get("tokens_predicted_seconds_total") or 0)
                    dp_tok = (metrics.get("prompt_tokens_total") or 0) - (before_m.get("prompt_tokens_total") or 0)
                    dp_s = (metrics.get("prompt_seconds_total") or 0) - (before_m.get("prompt_seconds_total") or 0)
                    if (dg_tok > 0 and dg_s > 0) or (dp_tok > 0 and dp_s > 0):
                        task_id = ("metrics", int(metrics.get("tokens_predicted_total") or 0), int(metrics.get("prompt_tokens_total") or 0))
                        req_rec = {
                            "t": raw.get("t") or time.time(), "port": server.get("port"), "pid": server.get("pid"),
                            "alias": server.get("alias"), "slot": 0, "task": task_id,
                            "gen_tokens": int(dg_tok) if dg_tok > 0 else None,
                            "gen_ms": round(dg_s * 1000, 2) if dg_s > 0 else None,
                            "gen_tps": round(dg_tok / dg_s, 2) if dg_tok > 0 and dg_s > 0 else None,
                            "prompt_tokens": int(dp_tok) if dp_tok > 0 else None,
                            "prompt_ms": round(dp_s * 1000, 2) if dp_s > 0 else None,
                            "prompt_tps": round(dp_tok / dp_s, 2) if dp_tok > 0 and dp_s > 0 else None,
                        }
                elif (metrics.get("predicted_tokens_seconds") or 0) > 0 or (metrics.get("prompt_tokens_seconds") or 0) > 0:
                    task_id = ("metrics-init", int(metrics.get("tokens_predicted_total") or 0), int(metrics.get("prompt_tokens_total") or 0))
                    req_rec = {
                        "t": raw.get("t") or time.time(), "port": server.get("port"), "pid": server.get("pid"),
                        "alias": server.get("alias"), "slot": 0, "task": task_id,
                        "gen_tokens": None, "gen_ms": None,
                        "gen_tps": round(float(metrics["predicted_tokens_seconds"]), 2) if (metrics.get("predicted_tokens_seconds") or 0) > 0 else None,
                        "prompt_tokens": None, "prompt_ms": None,
                        "prompt_tps": round(float(metrics["prompt_tokens_seconds"]), 2) if (metrics.get("prompt_tokens_seconds") or 0) > 0 else None,
                    }
                if req_rec:
                    key = (req_rec["pid"], req_rec["task"], req_rec["port"])
                    if key not in self.seen:
                        self.seen.append(key)
                        self.requests.append(req_rec)
            # Ask only for log lines from a little before this sample on the host's clock; duplicates are dropped above.
            self.since = (raw.get("t") or time.time()) - 10
            cutoff = (raw.get("t") or time.time()) - self.window
            while self.points and (self.points[0].get("t") or 0) < cutoff:
                self.points.popleft()
            self.requests = deque(sorted((r for r in self.requests if r.get("t", 0) >= cutoff), key=lambda r: r.get("t", 0)),
                                  maxlen=self.requests.maxlen)
        return True

    def view(self, max_points=None, since=None):
        with self.lock:
            raw = self.raw or {}
            series = [p for p in self.points if since is None or (p.get("t") or 0) > since]
            if max_points:
                series = series[-max_points:]
            requests = list(self.requests)
            latest = self.points[-1] if self.points else {}
            live = {s["port"]: s for s in latest.get("servers") or []}
            servers = []
            for server in raw.get("servers") or []:
                mine = [r for r in requests if r.get("port") == server["port"] and r.get("pid") == server.get("pid")]
                prog = server.get("progress") or {}
                live_s = live.get(server["port"]) or {}
                active_slot = (live_s.get("busy_slots") or 0) > 0
                servers.append({
                    **{k: server.get(k) for k in ("port", "pid", "alias", "model_file", "engine", "backend", "ctx", "build", "state",
                                                    "metrics_enabled", "slots_enabled", "fetch_error", "metrics_note")},
                    "n_slots": len(server["slots"]) if server.get("slots") is not None else None,
                    **{k: live_s.get(k) for k in ("busy_slots", "gen_tps", "prompt_tps", "metrics_rates",
                                                  "metrics_gen_avg_tps", "metrics_prompt_avg_tps", "busy_for_s", "draft_accept_pct",
                                                  "stage", "decoded", "remain", "slot_tokens", "slot_ctx",
                                                  "kv_pct", "kv_cached_pct", "kv_tokens", "kv_source")},
                    "tg_3s": prog.get("tg_3s") if active_slot else None,
                    "tg_avg": prog.get("tg_avg") if active_slot else None,
                    "n_gen_live": prog.get("n_gen_live") if active_slot else None,
                    "prompt_progress": prog.get("prompt_progress") if active_slot else None,
                    "prompt_live_tps": prog.get("prompt_live_tps") if active_slot else None,
                    "last_request": mine[-1] if mine else None,
                })
            return {
                "online": self.raw is not None and self.error is None, "error": self.error,
                "last_poll_at": self.last_poll_at, "rtt_ms": self.rtt_ms,
                "absent": raw.get("absent") or {}, "thunderbolt": raw.get("thunderbolt") or [],
                "gpu_lock": raw.get("gpu_lock"), "comfyui": raw.get("comfyui"), "desktop": raw.get("desktop"),
                "web_uis": raw.get("web_uis") or [], "sandboxes": raw.get("sandboxes") or [], "os": raw.get("os"),
                "servers": servers, "requests": requests, "series": series,
            }


class Telemetry:
    """Samplers for several hosts. start() polls in the background; poll_all() runs one round in the caller."""

    def __init__(self, hosts=DEFAULT_HOSTS, interval=1.5, window=600):
        if not 0.5 <= interval <= 10:
            raise ValueError("interval must be 0.5-10 s")
        self.interval, self.window = interval, window
        self.samplers = {h: HostSampler(h, interval, window) for h in hosts}
        self._stop = threading.Event()
        self._threads = []

    def poll_all(self):
        with ThreadPoolExecutor(max_workers=len(self.samplers)) as pool:
            return dict(zip(self.samplers, pool.map(lambda s: s.poll(), self.samplers.values())))

    def _loop(self, sampler):
        while not self._stop.is_set():
            started = time.monotonic()
            sampler.poll()
            self._stop.wait(max(0.1, self.interval - (time.monotonic() - started)))

    def start(self):
        for sampler in self.samplers.values():
            thread = threading.Thread(target=self._loop, args=(sampler,), daemon=True, name=f"telemetry-{sampler.host}")
            thread.start()
            self._threads.append(thread)
        return self

    def stop(self):
        self._stop.set()
        for thread in self._threads:
            thread.join(20)

    def snapshot(self, max_points=None, since=None):
        hosts = {h: s.view(max_points, since) for h, s in self.samplers.items()}
        interconnect = {}
        for host, view in hosts.items():
            latest = view["series"][-1] if view["series"] else {}
            tb = (latest.get("net") or {}).get("thunderbolt0")
            if tb:
                link = interconnect.setdefault("thunderbolt0", {"capacity_mbps": tb.get("speed_mbps"), "hosts": {}})
                link["hosts"][host] = {"rx_mbps": tb.get("rx_mbps"), "tx_mbps": tb.get("tx_mbps"), "oper": tb.get("oper")}
        models = {}
        for host, view in hosts.items():
            for server in view["servers"]:
                name = server.get("alias") or server.get("model_file") or str(server["port"])
                done = [r for r in view["requests"] if r.get("port") == server["port"] and r.get("pid") == server.get("pid")]
                mean = lambda key: _round(sum(r[key] for r in done if r.get(key)) / max(1, sum(1 for r in done if r.get(key))))
                models[f"{host}/{name}"] = {
                    "host": host, "port": server["port"], "backend": server.get("backend"),
                    "gen_tps": server.get("gen_tps"), "prompt_tps": server.get("prompt_tps"), "requests": len(done),
                    "last_gen_tps": done[-1].get("gen_tps") if done else None,
                    "last_prompt_tps": done[-1].get("prompt_tps") if done else None,
                    "mean_gen_tps": mean("gen_tps") if done else None, "mean_prompt_tps": mean("prompt_tps") if done else None,
                }
        return {"schema": SCHEMA, "generated_at": round(time.time(), 3), "interval_s": self.interval,
                "window_s": self.window, "hosts": hosts, "interconnect": interconnect, "models": models}


def _fmt(value, spec="{:.0f}", none="-"):
    return spec.format(value) if value is not None else none


def meter_line(host, view):
    """One compact human line for --watch."""
    if not view["series"]:
        return f"{host:7} offline: {view['error']}"
    p = view["series"][-1]
    pick = lambda table, key: next((v for k, v in table.items() if k.endswith(key)), None)
    tb, eth = p["net"].get("thunderbolt0") or {}, p["net"].get("eno1") or {}
    parts = [f"{host:7}", f"PPT {_fmt(pick(p['power_w'], 'PPT'), '{:5.1f}')}W",
             f"edge {_fmt(pick(p['temp_c'], 'edge'))}C", f"Tctl {_fmt(pick(p['temp_c'], 'Tctl'))}C",
             f"nvme {_fmt(pick(p['temp_c'], 'Composite'))}C", f"sclk {_fmt(pick(p['freq_mhz'], 'sclk'), '{:4.0f}')}MHz",
             f"GTT {_fmt(p['gpu']['gtt_used_gib'], '{:.1f}')}/{_fmt(p['gpu']['gtt_total_gib'])}G",
             f"RAM avail {_fmt(p['mem']['available_gib'], '{:.1f}')}G", f"CPU {_fmt(p['cpu']['pct'], '{:4.1f}')}%",
             f"TB rx/tx {_fmt(tb.get('rx_mbps'), '{:.1f}')}/{_fmt(tb.get('tx_mbps'), '{:.1f}')} Mb/s",
             f"eth rx/tx {_fmt(eth.get('rx_mbps'), '{:.1f}')}/{_fmt(eth.get('tx_mbps'), '{:.1f}')} Mb/s"]
    for server in view["servers"]:
        last = server.get("last_request") or {}
        parts.append(f"[{server.get('alias') or server['port']} {server.get('backend')}: gen {_fmt(server.get('gen_tps'), '{:.1f}')} "
                     f"pp {_fmt(server.get('prompt_tps'), '{:.1f}')} t/s, last req gen {_fmt(last.get('gen_tps'), '{:.1f}')} "
                     f"pp {_fmt(last.get('prompt_tps'), '{:.1f}')}]")
    parts.append(f"probe {_fmt(p['probe_ms'], '{:.0f}')}ms rtt {_fmt(view['rtt_ms'], '{:.0f}')}ms")
    return "  ".join(parts)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true", help="poll twice (one interval apart) and print snapshot() JSON")
    mode.add_argument("--watch", action="store_true", help="poll until interrupted, one meter line per host")
    parser.add_argument("--jsonl", action="store_true", help="with --watch: print each host's latest point as JSON")
    parser.add_argument("--host", action="append", help="SSH alias (repeatable; default strix1 and strix2)")
    parser.add_argument("--interval", type=float, default=1.5)
    parser.add_argument("--window", type=float, default=600)
    parser.add_argument("--points", type=int, default=None, help="with --once: trim each series to the last N points")
    args = parser.parse_args(argv)
    telemetry = Telemetry(tuple(args.host or DEFAULT_HOSTS), args.interval, args.window)
    if args.once:
        telemetry.poll_all()
        time.sleep(args.interval)
        telemetry.poll_all()
        json.dump(telemetry.snapshot(max_points=args.points), sys.stdout, indent=1)
        print()
        return 0
    try:
        while True:
            started = time.monotonic()
            telemetry.poll_all()
            snap = telemetry.snapshot(max_points=1)
            for host, view in snap["hosts"].items():
                if args.jsonl:
                    print(json.dumps({"host": host, "online": view["online"], "error": view["error"],
                                      "point": view["series"][-1] if view["series"] else None,
                                      "servers": view["servers"]}), flush=True)
                else:
                    print(meter_line(host, view), flush=True)
            time.sleep(max(0.1, args.interval - (time.monotonic() - started)))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
