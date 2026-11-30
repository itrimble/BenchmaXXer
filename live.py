"""Read-only HTTP routes for the lab's live interface, and the shared telemetry sampler behind them.

    GET /live?since=T                 machine vitals, llama-server stage and tokens/s, link traffic, live runs, captures
    GET /runs                         run list (live first), matrix summaries
    GET /run/<id>                     one run's state and receipt summary
    GET /run/<id>/transcript?offset=N transcript events from byte N (no offset: the last 256 KiB), whole lines only
    GET /run/<id>/files               the workspace listing (live: on the host over SSH; finished: workspace.tar.gz)
    GET /run/<id>/file?path=P         one workspace file as JSON text, 256 KiB at most, never served as a page

Tokens per second come only from llama-server itself: /slots counter deltas over the host's monotonic clock (live)
and the print_timing lines it logs per request (exact). Nothing is estimated from this machine's clock. The sampler
starts on the first /live request and stops after 90 s without one, so an idle lab adds no SSH traffic.
"""
import json
from pathlib import Path
import re
import subprocess
import threading
import time
from urllib.parse import parse_qs

import runs_view
import telemetry

ROOT = Path(__file__).resolve().parent
ROUTE = re.compile(r"^/run/([A-Za-z0-9][A-Za-z0-9._-]{0,150})(/transcript|/stream|/files|/file)?$")
IDLE_S = 90
RECENT_S = 6 * 3600  # finished runs stay on the overview this long, so the complete time is visible
_captures, _lock = {}, threading.Lock()


def benchmark_titles():
    titles = {}
    for folder in sorted((ROOT / "benchmarks").glob("*/task.md")):
        try:
            first = folder.read_text(errors="replace").splitlines()[0]
        except (OSError, IndexError):
            continue
        if first.startswith("# "):
            titles[folder.parent.name] = first[2:].strip()[:120]
    try:
        for entry in json.loads((ROOT / "suite.json").read_text())["benchmarks"]:
            titles.setdefault(entry["id"], entry["title"])
    except (OSError, ValueError, KeyError):
        pass
    return titles


TITLES = benchmark_titles()


class Sampler:
    """One telemetry.Telemetry for the whole lab, started on demand and stopped when nobody is looking."""

    def __init__(self, hosts):
        self.hosts, self.current, self.last, self.lock = tuple(hosts), None, 0.0, threading.Lock()
        threading.Thread(target=self._reaper, daemon=True, name="telemetry-reaper").start()

    def get(self):
        with self.lock:
            self.last = time.time()
            if self.current is None:
                self.current = telemetry.Telemetry(self.hosts, interval=1.5, window=600).start()
            return self.current

    def _reaper(self):
        while True:
            time.sleep(10)
            with self.lock:
                idle = self.current if self.current and time.time() - self.last > IDLE_S else None
                if idle:
                    self.current = None
            if idle:
                idle.stop()


def capture_started(host, preset, benchmark, max_tokens):
    with _lock:
        _captures[host] = {"host": host, "preset": preset, "benchmark": benchmark, "title": TITLES.get(benchmark, benchmark),
                           "max_tokens": max_tokens, "started": time.time()}


def capture_ended(host):
    with _lock:
        _captures.pop(host, None)


def _num(value):
    return value if isinstance(value, (int, float)) else None


def _point(p):
    pick = lambda table, key: next((v for k, v in (table or {}).items() if k == key), None)
    tb = (p.get("net") or {}).get("thunderbolt0") or {}
    mem, gpu, disk = p.get("mem") or {}, p.get("gpu") or {}, p.get("disk") or {}
    gm = p.get("gpu_metrics") or {}
    wall = p.get("wall_power") or {}
    fan = p.get("fan_rpm") or {}
    used = (mem["total_gib"] - mem["available_gib"]) if _num(mem.get("total_gib")) and _num(mem.get("available_gib")) else None
    sclk = pick(p.get("freq_mhz"), "amdgpu/sclk")
    return {"t": p.get("t"), "ppt": pick(p.get("power_w"), "amdgpu/PPT"), "edge": pick(p.get("temp_c"), "amdgpu/edge"),
            "wall_w": wall.get("watts"), "fan_rpm": next(iter(fan.values()), None) if fan else None,
            "gfx_act": gm.get("gfx_act_pct"), "gfx_clk": gm.get("gfx_clk_mhz") or sclk,
            "dram_r": gm.get("dram_reads"), "dram_w": gm.get("dram_writes"),
            "cpu": (p.get("cpu") or {}).get("pct"), "cpus": (p.get("cpu") or {}).get("count"),
            "tb_rx": tb.get("rx_mbps"), "tb_tx": tb.get("tx_mbps"), "tb_speed": tb.get("speed_mbps"),
            "tb_rtt_us": p.get("tb_rtt_us"),
            "mem_used": round(used, 1) if used is not None else None, "mem_total": mem.get("total_gib"),
            "gtt_used": gpu.get("gtt_used_gib"), "gtt_total": gpu.get("gtt_total_gib"),
            "disk_free": disk.get("free_gib"), "disk_total": disk.get("total_gib"),
            "disk_used": disk.get("used_gib"), "disk_pct": disk.get("used_pct"),
            "srv": [{"a": s.get("alias"), "port": s.get("port"), "eng": s.get("engine"), "g": s.get("gen_tps"), "p": s.get("prompt_tps"),
                     "s": s.get("stage"), "tk": s.get("slot_tokens"), "cx": s.get("slot_ctx"),
                     "kv": s.get("kv_pct"), "kvc": s.get("kv_cached_pct"), "kv_src": s.get("kv_source")}
                    for s in p.get("servers") or []]}


REQUEST_KEYS = ("t", "port", "alias", "gen_tps", "prompt_tps", "gen_tokens", "prompt_tokens")
SERVER_KEYS = ("port", "alias", "engine", "backend", "build", "ctx", "stage", "gen_tps", "prompt_tps", "decoded", "remain", "slot_tokens",
               "slot_ctx", "kv_pct", "kv_cached_pct", "kv_tokens", "kv_source", "busy_slots", "n_slots", "fetch_error",
               "metrics_enabled", "metrics_gen_avg_tps", "metrics_prompt_avg_tps", "busy_for_s", "draft_accept_pct",
               "tg_3s", "tg_avg", "n_gen_live", "prompt_progress", "prompt_live_tps")
LINK_KEYS = ("peer_name", "rx_gbps_per_lane", "tx_gbps_per_lane", "rx_lanes", "tx_lanes", "rx_gbps", "tx_gbps", "generation")


def live_payload(sampler, since=None):
    snap = sampler.get().snapshot(max_points=420)
    hosts = {}
    for name, view in snap["hosts"].items():
        series = view.get("series") or []
        latest = _point(series[-1]) if series else None
        hosts[name] = {
            "online": view.get("online"), "error": view.get("error"), "last_poll_at": view.get("last_poll_at"),
            "latest": latest,
            "series": [_point(p) for p in series if since is None or (p.get("t") or 0) > since],
            "servers": [{**{k: s.get(k) for k in SERVER_KEYS},
                         "last_request": {k: (s.get("last_request") or {}).get(k) for k in REQUEST_KEYS} if s.get("last_request") else None}
                        for s in view.get("servers") or []],
            "requests": [{k: r.get(k) for k in REQUEST_KEYS} for r in (view.get("requests") or [])[-40:]],
            "thunderbolt": [{k: link.get(k) for k in LINK_KEYS} for link in view.get("thunderbolt") or []],
            "gpu_lock": view.get("gpu_lock"),
            "comfyui": view.get("comfyui"),
            "desktop": view.get("desktop"),
            "web_uis": view.get("web_uis") or [],
            "sandboxes": view.get("sandboxes") or [],
            "os": view.get("os"),
            "absent": view.get("absent") or {},
        }
    now = time.time()
    real_runs = [r for r in runs_view.list_runs(TITLES, limit=200)
                 if r["status"] == "live" or now - (r.get("updated") or 0) < RECENT_S]
    host_jobs = runs_view.sync_host_jobs(hosts, real_runs)
    runs = sorted(host_jobs + real_runs, key=lambda r: (r["status"] != "live", -(r.get("updated") or 0)))
    try:
        import bench_store
        live_by_host = {r["host"]: r["run_id"] for r in runs if r.get("status") == "live" and r.get("host")}
        for name, view in hosts.items():
            if view.get("online") and view.get("latest"):
                bench_store.record_telemetry_point(name, view["latest"], live_by_host.get(name))
    except Exception:
        pass
    with _lock:
        captures = {host: dict(item, elapsed_s=round(now - item["started"], 1)) for host, item in _captures.items()}
    return {"t": round(now, 3), "interval_s": snap.get("interval_s"), "hosts": hosts, "runs": runs, "captures": captures}


def handle(path, query, hosts, sampler):
    """Return (status, JSON value) for a live route, or None when the path is not one of them."""
    params = parse_qs(query, max_num_fields=4)
    one = lambda key: (params.get(key) or [None])[0]
    try:
        if path == "/live":
            since = one("since")
            return 200, live_payload(sampler, float(since) if since not in (None, "") else None)
        if path == "/runs":
            real_runs = runs_view.list_runs(TITLES, limit=200)
            host_jobs = runs_view.active_host_jobs(real_runs)
            combined = sorted(host_jobs + real_runs, key=lambda r: (r["status"] != "live", -(r.get("updated") or 0)))
            return 200, {"runs": combined, "matrices": runs_view.matrices()}
        match = ROUTE.match(path)
        if not match:
            return None
        run_id, tail = match.group(1), match.group(2)
        if tail is None:
            return 200, runs_view.run_detail(run_id, TITLES)
        if tail == "/transcript":
            offset = one("offset")
            if offset not in (None, "") and not offset.isdigit():
                raise ValueError("offset must be a byte count")
            return 200, runs_view.transcript(run_id, int(offset) if offset not in (None, "") else None, hosts=hosts)
        if tail == "/stream":
            offset = one("offset")
            if offset not in (None, "") and not offset.isdigit():
                raise ValueError("offset must be a byte count")
            return 200, runs_view.model_stream(run_id, hosts, int(offset) if offset not in (None, "") else None)
        if tail == "/files":
            return 200, runs_view.workspace(run_id, hosts)
        return 200, runs_view.workspace_file(run_id, one("path"), hosts)
    except ValueError as error:
        return 404, {"error": str(error)}
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as error:
        return 502, {"error": f"Host did not answer: {str(error)[-300:]}"}
