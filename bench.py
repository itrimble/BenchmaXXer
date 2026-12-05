#!/usr/bin/env python3
"""Model selection, prompt smoke tests, captures, telemetry and live session streaming across the Strix hosts."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import artifact_preview
import bench_store
import fleet
import host_desktop
import lab_intel
import library
import live
import model_stage
import postmortem
import regular_terminal
import runs_view
import showcase
import stream
import urllib.request
from urllib.parse import parse_qs

AUTO_CAPTURE_BENCH = "last-shift-fps"
JUDGE_ROUTE = re.compile(r"^/judge/([A-Z2-9]{4})/(files|file|media|play|score|ai)$")
RUN_ACTION_ROUTE = re.compile(r"^/run/([A-Za-z0-9][A-Za-z0-9._-]{0,150})/(media|archive|launch|open-native|postmortem|transcript\.txt)$")
SHOWCASE_ROUTE = re.compile(r"^/showcase/([a-z0-9][a-z0-9-]{0,80})/(cover\.jpg|open)$")
HOST_ACTION_ROUTE = re.compile(r"^/host/([a-z0-9][a-z0-9.-]{0,40})/(screen\.jpg|stream\.mjpg|desktop|input|mode)$")

ROOT = Path(__file__).resolve().parent
CATALOG = json.loads((ROOT / "suite.json").read_text())["benchmarks"]
ARCHIVE = ROOT / "receipts"
SITE_SAVER = Path.home() / "projects" / "aimodels-site" / "tools" / "agent_benchmarks.py"
RUN_ID = re.compile(r"^[0-9a-f]{16}$")
TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".png": "image/png", ".svg": "image/svg+xml",
         ".webmanifest": "application/manifest+json", ".ttf": "font/ttf", ".woff2": "font/woff2"}
RECEIPT_NOTE = (
    "Routing smoke test. The prompt reached this model. "
    "This is not a quality score, and the reply is not stored."
)
AUTO_MEMORY = Path.home() / ".cache" / "bench-suite" / "auto-recorder.json"
FAIL_LIMIT = 2  # give up on one task and keep going, so one bad prompt cannot stall the fleet
LOAD_LIMIT = 3
_host_locks = {}
_host_locks_guard = threading.Lock()


def host_lock(host):
    """One chat at a time per machine. The other machine can record at the same time."""
    with _host_locks_guard:
        lock = _host_locks.get(host)
        if lock is None:
            lock = threading.Lock()
            _host_locks[host] = lock
        return lock


ENGINE_META = [
    {"id": "llama.cpp", "name": "llama.cpp", "formats": "GGUF (one-box & two-box RPC)",
     "summary": "Primary inference server for GGUF models; ROCm 10.2.0 & Vulkan builds."},
    {"id": "strata", "name": "Strata", "formats": "GSQ-RCO IQ3_S GGUF",
     "summary": "Custom HIP engine for GSQ-RCO IQ3_S quantizations (e.g. flash-next-strata)."},
    {"id": "strixfold", "name": "StrixFold", "formats": "EXL3 + Engram (TP2 across both M5s)",
     "summary": "Two-box native-HIP + Triton tensor-parallel engine for DeepSeek V4.1 Flash (dsv41)."},
    {"id": "tensorfold", "name": "TensorFold", "formats": "MLX 2–8 bit, BF16, FP32",
     "summary": "Native Zig/HIP engine for MLX & BF16 checkpoints (no GGUF)."},
    {"id": "halogen-flash-server", "name": "Halogen", "formats": "HGN1 checkpoint + ngram table (container)",
     "summary": "Rootless Podman server for the Qwen3.8 Flash Next v2 checkpoint. It does not load the Unsloth GGUF."},
]


RECIPES = Path.home() / "projects" / "bosgame" / "guide" / "models" / "recipes.json"
RECIPES_LOCK = threading.Lock()   # read-modify-write is one critical section: two switches posted together must both land


def lab_settings():
    """The two lab-wide switches in recipes.json: the everyday model (pinned on every box or not) and whether a
    model's benchmark tasks are split across boxes. {} when the file is missing."""
    try:
        data = json.loads(RECIPES.read_text())
    except (OSError, ValueError):
        return {}
    return {"daily": data.get("daily") or {}, "benchmark": data.get("benchmark") or {}}


def set_daily_pin(payload):
    """POST /lab/daily {"pin_all_boxes": bool} and/or {"split_across_boxes": bool}.
    pin_all_boxes: whether the everyday model stays loaded on every box (the loader refuses to evict it, and each box's
    router reloads it when the box is empty) or may be swapped out like any other model. split_across_boxes: whether
    the benchmark queue deals one model's tasks across every box with a running worker. recipes.json is synced to both
    boxes; the probe and the queue read it on their next look (seconds)."""
    pin, split = payload.get("pin_all_boxes"), payload.get("split_across_boxes")
    if pin is None and split is None:
        raise ValueError("Send pin_all_boxes or split_across_boxes.")
    for name, value in (("pin_all_boxes", pin), ("split_across_boxes", split)):
        if value is not None and not isinstance(value, bool):
            raise ValueError(f"{name} must be true or false.")
    with RECIPES_LOCK:   # the two switches are separate fields; a lost update is a wrong lab setting, not a slow one
        if not RECIPES.is_file() or RECIPES.is_symlink():
            raise ValueError("recipes.json is missing on this Mac.")
        data = json.loads(RECIPES.read_text())
        if pin is not None:
            daily = data.get("daily") or {}
            if not daily.get("model"):
                raise ValueError("recipes.json names no everyday model.")
            daily["pin_all_boxes"] = pin
            data["daily"] = daily
        if split is not None:
            data["benchmark"] = dict(data.get("benchmark") or {}, split_across_boxes=split)
        fd, tmp_name = tempfile.mkstemp(dir=RECIPES.parent, prefix=RECIPES.name + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as fh:
                fh.write(json.dumps(data, indent=2) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, RECIPES)
        finally:
            try:
                os.unlink(tmp_name)   # already gone after os.replace
            except FileNotFoundError:
                pass
        return {"ok": True, **lab_settings()}


def _load_engines_snapshot():
    path = ROOT / "hosts" / "engines.json"
    if not path.is_file() or path.is_symlink():
        return {}
    try:
        items = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return {item.get("engine"): item for item in items if isinstance(item, dict) and item.get("engine")}


def engine_inventory(statuses):
    """Live inference engine matrix merging host probes with sanitized hosts/engines.json metadata (no IPs/paths)."""
    snap = _load_engines_snapshot()
    rows = []
    for meta in ENGINE_META:
        eid = meta["id"]
        name = meta["name"]
        info = snap.get(eid) or {}
        per_host = {}
        active_runs = []
        for h in statuses:
            hname = h["host"]
            running = []
            for m in h.get("models") or []:
                if m.get("state") == "running" and isinstance(m.get("engine"), dict):
                    if m["engine"].get("name", "").lower() == name.lower():
                        running.append({"model": m["preset"], "port": m.get("port"),
                                        "commit": m["engine"].get("commit"), "backend": m["engine"].get("backend")})
            for ex in h.get("extra_servers") or []:
                eng = ex.get("engine") or {}
                if eng.get("name", "").lower() == name.lower():
                    running.append({"model": ex.get("model"), "port": ex.get("port"),
                                    "commit": eng.get("commit"), "backend": eng.get("backend")})
            inst = (h.get("installed_engines") or {}).get(eid)
            snap_host = (info.get("hosts") or {}).get(hname)
            if not h.get("online"):
                status = "offline"
            elif running:
                status = "running"
            elif inst and inst.get("installed"):
                status = inst.get("status") or "built"
            elif snap_host == "removed":
                status = "removed"
            else:
                status = "not_installed"
            per_host[hname] = {
                "status": status,
                "commit": (running[0].get("commit") if running else None) or (inst.get("commit") if inst else None),
                "backend": (running[0].get("backend") if running else None) or (inst.get("backend") if inst else None),
                "running": running,
            }
            for r in running:
                active_runs.append({"host": hname, **r})
        rows.append({
            "id": eid,
            "name": name,
            "formats": meta["formats"],
            "summary": meta["summary"],
            "repo": info.get("repo"),
            "checked_at": info.get("checked_at"),
            "hosts": per_host,
            "active": active_runs,
        })
    return rows


def survey(hosts):
    with ThreadPoolExecutor(max_workers=len(hosts)) as pool:
        return list(pool.map(fleet.probe, hosts))


def pairs(statuses):
    """Two-box presets with their state, the main host that serves them and the worker that lends its GPU."""
    names = []
    for status in statuses:
        names += [m["preset"] for m in status["models"] if m["boxes"] == 2 and m["preset"] not in names]
    result = []
    for name in names:
        entry = {"preset": name, "key": "both/" + name}
        try:
            main, worker, model = fleet.pair_plan(statuses, name)
            entry.update({k: model[k] for k in ("state", "port", "gib", "ctx", "note", "family", "running_ctx", "agent_ready", "arch", "vision", "engine",
                                      "vision_live", "thinking")})
            rpc_ready = main["link_ip"] in worker["rpc_allowed"] and worker["firewall_on"]
            entry.update(main=main["host"], worker=worker["host"], recipe_engine=model.get("recipe_engine"),
                         # StrixFold brings its own link and lock checks (strixfold-serve.sh); RPC rules do not apply
                         ready=rpc_ready or model.get("recipe_engine") == "StrixFold", worker_rpc=worker["rpc_worker"])
        except ValueError as error:
            entry.update(state="unavailable", error=str(error))
        result.append(entry)
    return result


def prompt_digest(benchmark_id):
    entry = next((item for item in CATALOG if item["id"] == benchmark_id), None)
    if entry is None:
        raise ValueError("Unknown benchmark.")
    return hashlib.sha256((ROOT / entry["prompt"]).read_bytes()).hexdigest()


def public_receipt(payload, hosts):
    """Keep the routing fields. Drop the model reply and anything else in the payload."""
    if not isinstance(payload, dict):
        raise ValueError("Receipt must be a JSON object.")
    benchmark = fleet.check_name(payload.get("benchmark"), "benchmark")
    entry = next((item for item in CATALOG if item["id"] == benchmark), None)
    if entry is None:
        raise ValueError("Unknown benchmark.")
    host = fleet.check_name(payload.get("host"), "host")
    if host not in hosts:
        raise ValueError("Unknown host.")
    selected = fleet.check_name(payload.get("selected_model"), "model")
    returned = fleet.check_name(payload.get("returned_model"), "model")
    digest = str(payload.get("prompt_sha256", "")).strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or digest != prompt_digest(benchmark):
        raise ValueError("Prompt hash does not match the benchmark file.")
    run_id = hashlib.sha256("\n".join((benchmark, host, selected, returned, digest)).encode()).hexdigest()[:16]
    return {
        "id": run_id,
        "benchmark": benchmark,
        "title": entry["title"],
        "host": host,
        "selected_model": selected,
        "returned_model": returned,
        "prompt_sha256": digest,
        "routed": selected == returned,
        "kind": "routing-smoke",
        "note": RECEIPT_NOTE,
    }


def list_archive():
    if not ARCHIVE.is_dir():
        return []
    site_runs = SITE_SAVER.parent.parent / "data" / "agent-runs"
    runs = []
    for path in ARCHIVE.iterdir():
        if path.suffix != ".json" or path.is_symlink() or not RUN_ID.fullmatch(path.stem):
            continue
        item = json.loads(path.read_text())
        item["on_site"] = (site_runs / path.name).is_file()
        runs.append(item)
    runs.sort(key=lambda item: (item.get("saved_at", ""), item.get("id", "")))
    return runs


def mirror_receipt(public):
    """Copy the public fields into the aimodels site repo. Publishing still requires merging that repo's main."""
    if not SITE_SAVER.is_file():
        return {"ok": False, "error": "The aimodels site saver is not on this machine."}
    spec = importlib.util.spec_from_file_location("aimodels_agent_benchmarks", SITE_SAVER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    path, created = module.save_receipt({
        "benchmark": public["benchmark"],
        "host": public["host"],
        "selected_model": public["selected_model"],
        "returned_model": public["returned_model"],
        "prompt_sha256": public["prompt_sha256"],
    })
    return {"ok": True, "where": "data/agent-runs/" + Path(path).name, "created": created}


def save_archive(payload, hosts, directory=None, mirror=True):
    public = public_receipt(payload, hosts)
    if not RUN_ID.fullmatch(public["id"]):
        raise ValueError("Refusing to write a receipt id that is not 16 hex characters.")
    directory = directory or ARCHIVE
    directory.mkdir(exist_ok=True)
    path = directory / (public["id"] + ".json")
    if path.is_symlink():
        raise ValueError("Refusing to write through a symlink.")
    if path.exists():
        old = json.loads(path.read_text())
        if any(old.get(key) != value for key, value in public.items()):
            raise ValueError("A different receipt is already saved with this id.")
        public["saved_at"] = old.get("saved_at")
        created = False
    else:
        public["saved_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        bench_store.atomic_write_json(path, public)
        created = True
    mirrored = {"ok": False, "error": "Site copy skipped."}
    if mirror:
        try:
            mirrored = mirror_receipt(public)
        except (OSError, ValueError) as error:
            mirrored = {"ok": False, "error": str(error)}
    public["on_site"] = mirrored.get("ok", False) or (SITE_SAVER.parent.parent / "data" / "agent-runs" / path.name).is_file()
    return {"saved": public, "created": created, "mirror": mirrored}


def smoke(hosts, benchmark_id, key):
    """One routing check at a time on a host. The other machine can record alongside it."""
    return _smoke(hosts, benchmark_id, key)


def _resolve_target(hosts, benchmark_id, key, allow_both=True):
    benchmark = next((entry for entry in CATALOG if entry["id"] == benchmark_id), None)
    host, _, preset = str(key).partition("/")
    if host == "both":
        if not allow_both:
            raise ValueError("Choose one running model. A capture does not load anything.")
        host = next((p["main"] for p in pairs(survey(hosts)) if p["preset"] == preset and p.get("state") == "running"), None)
        if host is None:
            raise ValueError(f"{preset} is not running across both machines. Load it first.")
    if benchmark is None or host not in hosts:
        raise ValueError("Choose an existing benchmark and a configured host.")
    fleet.check_name(preset, "preset")
    if marked_regular(host):
        raise ValueError(f"{host} is marked for regular coding, so smoke tests and captures wait; "
                         f"`python3 scripts/machine-mode.py bench --host {host}` marks it back.")
    return benchmark, host, preset


def _smoke(hosts, benchmark_id, key):
    benchmark, host, preset = _resolve_target(hosts, benchmark_id, key, allow_both=True)
    with host_lock(host):
        return _smoke_locked(hosts, benchmark, benchmark_id, host, preset)


def _reply_text(reply, preset):
    if not isinstance(reply, dict) or "error" in reply:
        detail = reply.get("error") if isinstance(reply, dict) else "empty response"
        raise ValueError(str(detail))
    try:
        message = reply["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError("The server returned no message.") from error
    content = message.get("content")
    # llama.cpp and Halogen name the thinking "reasoning_content"; vLLM (libstrix) names it "reasoning".
    reasoning = message.get("reasoning_content") or message.get("reasoning")
    content = content.strip() if isinstance(content, str) else ""
    reasoning = reasoning.strip() if isinstance(reasoning, str) else ""
    if reasoning and content and reasoning != content:
        response = "Thinking:\n" + reasoning + "\n\nReply:\n" + content
    else:
        response = content or reasoning
    if not response or reply.get("model") != preset:
        raise ValueError("The server returned an empty message or a different model ID.")
    return response


def _clean_engine(eng):
    if not isinstance(eng, dict) or not eng.get("name"):
        return None
    return {k: eng.get(k) for k in ("name", "commit", "backend") if eng.get(k)}


def _keep_local(benchmark, benchmark_id, host, preset, reply, response, prompt, kind, max_tokens, sample=None, engine=None):
    return library.record_reply({
        "benchmark": benchmark_id,
        "title": benchmark["title"],
        "host": host,
        "selected_model": preset,
        "returned_model": reply.get("model"),
        "prompt_sha256": hashlib.sha256(prompt).hexdigest(),
        "kind": kind,
        "max_tokens": max_tokens,
        "engine": _clean_engine(engine),
    }, reply, response, sample)


def _finalize_smoke(hosts, benchmark, benchmark_id, host, preset, reply, prompt, engine=None):
    response = _reply_text(reply, preset)
    result = {
        "benchmark": benchmark_id,
        "host": host,
        "selected_model": preset,
        "returned_model": reply["model"],
        "prompt_sha256": hashlib.sha256(prompt).hexdigest(),
        "response": response,
    }
    try:
        saved = save_archive(result, hosts)
        result["archived"] = True
        result["on_site"] = saved["saved"].get("on_site", False)
    except (OSError, ValueError) as error:
        result["archived"] = False
        result["archive_error"] = str(error)
    try:
        result["artifact"] = _keep_local(
            benchmark, benchmark_id, host, preset, reply, response, prompt, "routing-reply", 96, engine=engine)["id"]
    except (OSError, ValueError) as error:
        result["artifact_error"] = str(error)
    return result


def _smoke_locked(hosts, benchmark, benchmark_id, host, preset):
    model = fleet.find(fleet.probe(host), preset)
    if model["state"] != "running":
        raise ValueError(f"{preset} is {model['state']} on {host}. Load it first.")
    prompt = (ROOT / benchmark["prompt"]).read_bytes()
    reply = fleet.chat(host, model["port"], {
        "model": preset,
        "messages": [
            {"role": "system", "content": "This is a routing smoke test. Give a short summary of the requested deliverable. Do not implement the task."},
            {"role": "user", "content": prompt.decode()},
        ],
        "max_tokens": 96,
        "temperature": 0,
    })
    return _finalize_smoke(hosts, benchmark, benchmark_id, host, preset, reply, prompt, engine=model.get("engine"))


def smoke_stream(hosts, benchmark_id, key):
    """Streaming routing smoke test: yields delta events then a done event with the receipt."""
    benchmark, host, preset = _resolve_target(hosts, benchmark_id, key, allow_both=True)
    with host_lock(host):
        model = fleet.find(fleet.probe(host), preset)
        if model["state"] != "running":
            raise ValueError(f"{preset} is {model['state']} on {host}. Load it first.")
        prompt = (ROOT / benchmark["prompt"]).read_bytes()
        reply = None
        for item in fleet.chat_stream(host, model["port"], {
            "model": preset,
            "messages": [
                {"role": "system", "content": "This is a routing smoke test. Give a short summary of the requested deliverable. Do not implement the task."},
                {"role": "user", "content": prompt.decode()},
            ],
            "max_tokens": 96,
            "temperature": 0,
        }):
            if item["kind"] == "done":
                reply = item["reply"]
            else:
                yield ("delta", item)
        if reply is None:
            raise ValueError("The model server ended without a reply.")
        yield ("done", _finalize_smoke(hosts, benchmark, benchmark_id, host, preset, reply, prompt, engine=model.get("engine")))


HALOGEN_SHARED = "HALOGEN_SHARED:"


REGULAR_MODE = "REGULAR_MODE:"   # the page asks to confirm a load/reload/unload on a host marked for coding


def marked_regular(host):
    """True when scripts/machine-mode.py marked the host for regular coding. Unreachable reads as not marked."""
    try:
        return fleet.host_mode(host) == "regular"
    except (OSError, subprocess.TimeoutExpired):
        return False


_MACHINE_MODE = None


def machine_mode():
    """scripts/machine-mode.py, loaded once (the same code the terminal switch and the TUI use)."""
    global _MACHINE_MODE
    if _MACHINE_MODE is None:
        spec = importlib.util.spec_from_file_location("machine_mode", ROOT / "scripts" / "machine-mode.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _MACHINE_MODE = module
    return _MACHINE_MODE


def mode_switch(hosts, host, payload, mm=None):
    """Switch one host between benchmarks ("bench") and local coding ("regular") from the dashboard.

    Two calls. Without "confirm", nothing changes and the answer is a preview, (200, {"needs_confirm": True,
    "message": <what would happen>, "plan": [...]}). With "confirm": true and that "plan" sent back, regular mode runs
    machine-mode's apply(): it re-reads the host, refuses if the plan changed, writes the mark, then stops exactly the
    listed sandbox containers (and, with free_gpu, the model servers). Bench mode stops nothing and only writes the mark."""
    mm = mm or machine_mode()
    if host not in hosts:
        raise ValueError("Unknown host.")
    mode = str(payload.get("mode") or "")
    if mode not in mm.MODES:
        raise ValueError("mode must be 'bench' or 'regular'.")
    free_gpu = bool(payload.get("free_gpu"))
    if mode == "bench":
        if not payload.get("confirm"):
            return 200, {"needs_confirm": True, "plan": [], "message": f"Mark {host} for benchmarks? Nothing is stopped; "
                         "the next scored run may start there, in its own sandbox container."}
        mm.set_mode(host, "bench")
        return 200, {"ok": True, "host": host, "mode": "bench", "stopped": []}
    snap = mm.inspect(host)
    actions = mm.plan(snap, free_gpu=free_gpu)
    if not payload.get("confirm"):
        lines = [mm.describe(a) for a in actions]
        unloads = {a[1] for a in actions if a[0] == "unload-llama"}
        stopped = {a[1] for a in actions if a[0] in ("podman-stop",)} | {f"{k.split('-')[0]}-{a}" for k, a in actions
                                                                          if k in ("halogen-stop", "libstrix-stop")}
        keeps = [{"kind": "llama", "port": int(p)} for p in snap.get("llama_ports") or [] if int(p) not in unloads]
        keeps += [{"kind": "container", "name": str(n)} for n in snap.get("containers") or []
                  if str(n) not in stopped and not mm.BENCH_CONTAINER.fullmatch(str(n))]
        if snap.get("comfy"):
            keeps.append({"kind": "comfy", "port": 8188})
        if snap.get("strixfold"):
            keeps.append({"kind": "strixfold"})
        if snap.get("download"):
            keeps.append({"kind": "download"})
        text = (f"Mark {host} for local coding" + (" and free its GPU" if free_gpu else "") + ". "
                + ("This stops: " + "; ".join(lines) + "." if lines else "Nothing is running that this would stop.")
                + " Benchmarks and the recorder then leave it alone until it is marked for benchmarks again.")
        return 200, {"needs_confirm": True, "message": text, "plan": [list(a) for a in actions], "free_gpu": free_gpu,
                     "stops": lines, "keeps": keeps, "current": snap.get("mode") or ""}
    sent = payload.get("plan")
    if not isinstance(sent, list) or not all(isinstance(a, list) and len(a) == 2 for a in sent):
        raise ValueError("Confirm with the plan the dashboard was shown.")
    expected = tuple((str(k), v if isinstance(v, int) else str(v)) for k, v in sent)
    mm.apply(host, free_gpu, expected)   # re-reads the host; raises (nothing stopped) if it no longer matches
    return 200, {"ok": True, "host": host, "mode": "regular", "stopped": [mm.describe(a) for a in expected]}


def regular_mode_warning(hosts_to_check, path):
    """A confirm prompt when a manual load/reload/unload touches a host marked for coding, or None."""
    marked = [h for h in hosts_to_check if marked_regular(h)]
    if not marked:
        return None
    verb = {"/load": "Loading", "/reload": "Reloading", "/unload": "Unloading"}[path]
    return (f"{REGULAR_MODE} {', '.join(marked)} {'is' if len(marked) == 1 else 'are'} marked for regular coding. "
            f"{verb} here changes the model a coding CLI on that machine may be using. "
            "Benchmarks and the recorder leave it alone until it is marked bench.")


def halogen_sharing_warning(host, preset):
    """A warning when this load would put a second engine on a box beside Halogen, or None.

    2026-11-26: a 20 GiB model loaded beside Halogen on strix2 left Halogen stalled ~20 minutes later (no reply for
    181 s, main thread spinning, kernel log clean). Halogen's own plan already takes ~109 of 124 GiB, and its open issue
    #85 tracks stalls under host memory pressure. The user decided to warn, not refuse: the UI asks to confirm."""
    status = fleet.probe(host)
    running = [m for m in status.get("models") or [] if m.get("state") in ("running", "loading")]
    target = next((m for m in status.get("models") or [] if m.get("preset") == preset), {})
    halogen_up = [m for m in running if m.get("recipe_engine") == "Halogen" and m.get("preset") != preset]
    if halogen_up:
        return (f"{HALOGEN_SHARED} Halogen ({halogen_up[0]['preset']}) is running on {host}. Loading {preset} beside it "
                "oversubscribes the box's memory; on 26 Nov that stalled Halogen within 20 minutes (Halogen issue #85). "
                "Unload Halogen first, or confirm to load anyway.")
    others = [m["preset"] for m in running if m.get("preset") != preset]
    if target.get("recipe_engine") == "Halogen" and others:
        return (f"{HALOGEN_SHARED} {', '.join(others)} already running on {host}. Halogen plans for most of the box's "
                "memory; a second engine beside it stalled Halogen on 26 Nov (Halogen issue #85). Unload the other "
                "model first, or confirm to load anyway.")
    return None


def capture_output(hosts, benchmark_id, key):
    """Longer text from a model that is already running. Does not load, and does not mark a task saved."""
    benchmark, host, preset = _resolve_target(hosts, benchmark_id, key, allow_both=False)
    with host_lock(host):
        model = fleet.find(fleet.probe(host), preset)
        if model["state"] != "running":
            raise ValueError(f"{preset} is {model['state']} on {host}. Load it first.")
        sample = fleet.live_vitals(host)
        prompt = (ROOT / benchmark["prompt"]).read_bytes()
        live.capture_started(host, preset, benchmark["id"], library.CAPTURE_TOKENS)
        try:
            reply = fleet.chat(host, model["port"], {
                "model": preset,
                "messages": [
                    {"role": "system", "content": library.CAPTURE_SYSTEM},
                    {"role": "user", "content": prompt.decode()},
                ],
                "max_tokens": library.CAPTURE_TOKENS,
                "temperature": 0,
            })
        except json.JSONDecodeError as error:
            raise ValueError("The model server did not return JSON, so there is no timing to record.") from error
        finally:
            live.capture_ended(host)
        response = _reply_text(reply, preset)
        return _keep_local(
            benchmark, benchmark["id"], host, preset, reply, response, prompt, "capture", library.CAPTURE_TOKENS, sample, engine=model.get("engine"))


def capture_stream(hosts, benchmark_id, key):
    """Streaming 1024-token capture: yields thinking/text deltas, then saves and yields the artifact record."""
    benchmark, host, preset = _resolve_target(hosts, benchmark_id, key, allow_both=False)
    with host_lock(host):
        model = fleet.find(fleet.probe(host), preset)
        if model["state"] != "running":
            raise ValueError(f"{preset} is {model['state']} on {host}. Load it first.")
        sample = fleet.live_vitals(host)
        prompt = (ROOT / benchmark["prompt"]).read_bytes()
        live.capture_started(host, preset, benchmark["id"], library.CAPTURE_TOKENS)
        reply = None
        try:
            for item in fleet.chat_stream(host, model["port"], {
                "model": preset,
                "messages": [
                    {"role": "system", "content": library.CAPTURE_SYSTEM},
                    {"role": "user", "content": prompt.decode()},
                ],
                "max_tokens": library.CAPTURE_TOKENS,
                "temperature": 0,
            }):
                if item["kind"] == "done":
                    reply = item["reply"]
                else:
                    yield ("delta", item)
        except json.JSONDecodeError as error:
            raise ValueError("The model server did not return JSON, so there is no timing to record.") from error
        finally:
            live.capture_ended(host)
        if reply is None:
            raise ValueError("The model server ended without a reply.")
        response = _reply_text(reply, preset)
        record = _keep_local(
            benchmark, benchmark["id"], host, preset, reply, response, prompt, "capture", library.CAPTURE_TOKENS, sample, engine=model.get("engine"))
        yield ("done", record)


ROUTER_CHAT = "http://127.0.0.1:18150/v1/chat/completions"
CODE_NAME = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\."
    r"(?:py|html?|css|m?js|cjs|jsx|tsx?|json|md|markdown|svg|txt|ya?ml|toml|sh|bash|"
    r"c|h|cpp|hpp|cc|cs|go|rs|gd|java|kt|swift|sql|xml|ini|cfg)$", re.I)
CODE_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
CODE_LANG = {
    ".py": "python", ".html": "html", ".htm": "html", ".css": "css",
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".jsx": "jsx",
    ".ts": "typescript", ".tsx": "tsx", ".json": "json", ".md": "markdown", ".markdown": "markdown",
    ".svg": "svg", ".txt": "text", ".yml": "yaml", ".yaml": "yaml", ".toml": "toml",
    ".sh": "bash", ".bash": "bash", ".c": "c", ".h": "c", ".cpp": "cpp", ".hpp": "cpp",
    ".cc": "cpp", ".cs": "csharp", ".go": "go", ".rs": "rust", ".gd": "gdscript",
    ".java": "java", ".kt": "kotlin", ".swift": "swift", ".sql": "sql", ".xml": "xml",
    ".ini": "ini", ".cfg": "ini",
}


def code_language(name):
    suffix = Path(name).suffix.lower()
    return CODE_LANG.get(suffix, "text"), suffix


def code_file(payload, allow_empty=False):
    raw = str(payload.get("path") or "main.py")
    name = Path(raw).name
    if raw != name or not CODE_NAME.fullmatch(name):
        raise ValueError("Use a .py file name, not a path.")
    code = payload.get("code")
    if not isinstance(code, str) or (not allow_empty and not code.strip()):
        raise ValueError("The editor is empty.")
    if not allow_empty and Path(name).suffix.lower() != ".py":
        raise ValueError("Run supports Python files; use Preview for other types.")
    if len(code.encode()) > 65536:
        raise ValueError("Code is longer than 64 KiB.")
    return name, code


def code_run(hosts, payload):
    """Write the editor buffer to a temp folder on the target and run it with python3."""
    host = fleet.check_name(payload.get("host"), "host")
    if host not in hosts:
        raise ValueError("Unknown host.")
    name, code = code_file(payload)
    token = secrets.token_hex(6)
    remote = f"~/bench-data/code-space/run-{token}"
    encoded = base64.b64encode(code.encode()).decode()
    command = (
        "mkdir -p ~/bench-data/code-space && "
        f"d={remote} && mkdir -p \"$d\" && cd \"$d\" && "
        f"base64 -d > {name} && timeout 20s python3 -u {name} 2>&1; rc=$?; "
        'cd ~; rm -rf "$d"; exit $rc'
    )
    started = time.monotonic()
    result = fleet.ssh_run(host, command, stdin=encoded + "\n", timeout=35)
    output = ((result.stdout or "") + (result.stderr or ""))[-16384:]
    return {
        "ok": result.returncode == 0,
        "exit": result.returncode,
        "output": output,
        "elapsed_ms": int((time.monotonic() - started) * 1000),
        "host": host,
        "path": name,
    }


CODE_AGENTS = ("local", "claude", "grok", "deepseek", "minimax")


def code_prompt(name, code, request, mode):
    lang, _ = code_language(name)
    if mode == "chat":
        return (f"Answer this question about the {lang} file {name}. Do not edit any files.\n\n"
                f"File:\n```{lang}\n{code}\n```\n\nQuestion: {request}")
    return (f"You are in a temporary workspace. The file {name} contains:\n\n```{lang}\n{code}\n```\n\n"
            f"Request: {request}\n\nEdit {name} in place. Reply with one short sentence describing the change.")


def code_agent_local(name, code, prompt, mode):
    lang, _ = code_language(name)
    model = prompt.get("model")
    if not isinstance(model, str) or not CODE_MODEL.fullmatch(model):
        raise ValueError("Invalid model id.")
    system = (
        f"You are a coding agent working in a small {lang} workspace. Return the complete updated "
        f"file in one fenced code block tagged {lang}, then one short sentence describing the change. "
        "Do not use tools and do not invent other files."
        if mode == "agent" else
        f"Answer the question about the attached {lang} file. Do not rewrite the whole file unless "
        "the request asks for it. Do not use tools."
    )
    user = f"File: {name}\n\n```{lang}\n{code}\n```\n\nRequest: {prompt.get('prompt').strip()}"
    body = json.dumps({
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "max_tokens": 16384,
        "temperature": 0.2,
    }).encode()
    request = urllib.request.Request(
        ROUTER_CHAT, data=body,
        headers={"Content-Type": "application/json", "Authorization": "Bearer lab"})
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            data = json.loads(response.read())
    except OSError as error:
        raise ValueError(
            "The local model did not answer within five minutes; it may be loading or busy. "
            "Choose another model in the Model list.") from error
    reply = data["choices"][0]["message"]["content"].strip()
    updated, lang, truncated = extract_code(reply) if mode == "agent" else (None, "", False)
    return {"ok": True, "reply": reply, "code": updated, "lang": lang, "truncated": truncated, "model": model,
            "mode": mode, "agent": "local"}


def code_agent_cli(hosts, name, code, request, mode, agent):
    host = fleet.check_name(request.get("host"), "host")
    if host not in hosts:
        raise ValueError("Unknown host.")
    commands = {
        "claude": "timeout 110s claude -p \"$(cat prompt.txt)\" --output-format text --allowedTools \"Read,Edit,Write\"",
        "grok": "timeout 110s grok --output-format plain --always-approve \"$(cat prompt.txt)\"",
        "deepseek": "timeout 110s dsh headless \"$(cat prompt.txt)\"",
    }
    command = commands.get(agent)
    if not command:
        raise ValueError("Unknown agent.")
    prompt = code_prompt(name, code, request.get("prompt").strip(), mode)
    token = secrets.token_hex(6)
    remote = f"~/bench-data/code-space/agent-{token}"
    payload = json.dumps({"name": name, "code": code, "prompt": prompt}).encode()
    setup = (
        "mkdir -p ~/bench-data/code-space && "
        f"d={remote} && mkdir -p \"$d\" && cd \"$d\" && "
        f"python3 -c 'import json,sys,pathlib; d=json.load(sys.stdin); "
        f"pathlib.Path(d[\"name\"]).write_text(d[\"code\"]); "
        f"pathlib.Path(\"prompt.txt\").write_text(d[\"prompt\"])'"
    )
    fleet.ssh_run(host, setup, stdin=payload.decode(), timeout=30)
    run = (
        f"cd {remote} && {command}; rc=$?; "
        'echo "___BMX_RC___$rc"; echo "___BMX_CODE___"; cat ' + name + '; cd ~; rm -rf ' + remote
    )
    started = time.monotonic()
    result = fleet.ssh_run(host, run, timeout=130)
    stdout = result.stdout or ""
    stderr = result.stderr or ""
    marker = stdout.find("___BMX_RC___")
    head, body = stdout[:marker] if marker >= 0 else stdout, stdout[marker:] if marker >= 0 else ""
    match = re.search(r"___BMX_RC___(\d+)", body)
    rc = int(match.group(1)) if match else (result.returncode or 1)
    updated = body.split("___BMX_CODE___", 1)[1].strip("\n") if "___BMX_CODE___" in body else code
    reply = (head + ("\n" + stderr if stderr else "")).strip()[-8000:]
    ok = rc == 0 and "MISSING_CREDENTIAL" not in reply and "command not found" not in reply
    return {
        "ok": ok, "exit": rc, "reply": reply, "code": updated if ok and updated != code else None,
        "model": agent, "mode": mode, "agent": agent, "host": host,
        "elapsed_ms": int((time.monotonic() - started) * 1000),
    }


def code_agent_minimax(name, code, request, mode):
    mmx = Path.home() / ".npm-global" / "lib" / "node_modules" / "mmx-cli" / "dist" / "mmx.mjs"
    if not mmx.exists():
        raise ValueError("The MiniMax CLI (mmx) is not installed on this machine.")
    node = shutil.which("node") or "/opt/homebrew/bin/node"
    ask = request.get("prompt").strip()
    lang, _ = code_language(name)
    if mode == "chat":
        prompt = (f"Answer this question about the {lang} file {name}. Do not edit or rewrite the file.\n\n"
                  f"File:\n```{lang}\n{code}\n```\n\nQuestion: {ask}")
    else:
        prompt = (f"Rewrite the {lang} file {name} as requested. Return the complete updated file in one "
                  f"fenced code block tagged {lang}, then one short sentence. Do not invent other files.\n\n"
                  f"Current file:\n```{lang}\n{code}\n```\n\nRequest: {ask}")
    started = time.monotonic()
    try:
        result = subprocess.run(
            [node, str(mmx), "text", "chat", "--message", prompt, "--output", "json", "--max-tokens", "8192"],
            capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired as error:
        raise ValueError("MiniMax did not answer within 120 seconds.") from error
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()[-800:] or f"mmx exited {result.returncode}"
        raise ValueError(f"MiniMax: {detail}")
    try:
        data = json.loads(result.stdout)
        reply = "".join(part.get("text", "") for part in data.get("content", []) if part.get("type") == "text").strip()
    except (ValueError, AttributeError, TypeError) as error:
        raise ValueError("MiniMax returned an unreadable reply.") from error
    if not reply:
        raise ValueError("MiniMax returned no text; its thinking used the whole token budget. Try a shorter request or another agent.")
    updated, lang, truncated = extract_code(reply) if mode == "agent" else (None, "", False)
    return {"ok": True, "reply": reply, "code": updated, "lang": lang, "truncated": truncated,
            "model": "MiniMax-M3.1-Flash", "mode": mode, "agent": "minimax",
            "elapsed_ms": int((time.monotonic() - started) * 1000)}


def infer_language(code):
    head = code.lstrip()[:400].lower()
    if head.startswith("<!doctype") or head.startswith("<html") or head.startswith("<svg"):
        return "html" if not head.startswith("<svg") else "svg"
    if "<div" in head or "<style" in head or "<script" in head:
        return "html"
    if re.match(r"^(?:[.#@]?[a-z0-9_-]+[^{}]*\{)", head):
        return "css"
    if re.match(r"^(?:import|from|def |class |print\(|#!.*python)", head):
        return "python"
    if re.match(r"^(?:function|const |let |var |=>|import )", head):
        return "javascript"
    return ""


def extract_code(reply):
    match = re.search(r"```([A-Za-z0-9+#._-]*)[ \t]*\n(.*?)(```|$)", reply, re.S)
    if not match:
        return None, "", False
    code = match.group(2).rstrip() + "\n"
    if len(code.encode()) > 65536:
        return None, match.group(1).lower(), False
    lang = match.group(1).lower()
    if not lang:
        lang = infer_language(code)
    return code, lang, match.group(3) == ""


def code_agent_request(payload):
    name, code = code_file(payload, allow_empty=True)
    request = payload.get("prompt")
    if not isinstance(request, str) or not request.strip():
        raise ValueError("Write a request for the agent first.")
    if len(request) > 4000:
        raise ValueError("The request is longer than 4000 characters.")
    agent = payload.get("agent", "local")
    if agent not in CODE_AGENTS:
        raise ValueError("Unknown agent.")
    mode = payload.get("mode") if payload.get("mode") in ("agent", "chat") else "agent"
    return name, code, request.strip(), agent, mode


def stream_local_agent(name, code, request, mode, emit):
    lang, _ = code_language(name)
    model = request.get("model")
    if not isinstance(model, str) or not CODE_MODEL.fullmatch(model):
        raise ValueError("Invalid model id.")
    system = (
        f"You are a coding agent working in a small {lang} workspace. Return the complete updated "
        f"file in one fenced code block tagged {lang}, then one short sentence describing the change. "
        "Do not use tools and do not invent other files."
        if mode == "agent" else
        f"Answer the question about the attached {lang} file. Do not rewrite the whole file unless "
        "the request asks for it. Do not use tools."
    )
    user = f"File: {name}\n\n```{lang}\n{code}\n```\n\nRequest: {request.get('prompt').strip()}"
    body = json.dumps({
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "max_tokens": 16384, "temperature": 0.2, "stream": True,
    }).encode()
    call = urllib.request.Request(
        ROUTER_CHAT, data=body,
        headers={"Content-Type": "application/json", "Authorization": "Bearer lab"})
    reply = ""
    try:
        response = urllib.request.urlopen(call, timeout=300)
    except OSError as error:
        raise ValueError(
            "The local model did not answer within five minutes; it may be loading or busy. "
            "Choose another model in the Model list.") from error
    with response:
        for raw in response:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            choice = (chunk.get("choices") or [{}])[0]
            delta = choice.get("delta") or {}
            text = delta.get("content") or choice.get("text") or ""
            if text:
                reply += text
                emit({"type": "delta", "text": text})
    if not reply.strip():
        raise ValueError("The model returned an empty reply.")
    updated, lang, truncated = extract_code(reply) if mode == "agent" else (None, "", False)
    emit({"type": "done", "reply": reply.strip(), "code": updated, "lang": lang, "truncated": truncated,
          "model": model, "mode": mode, "agent": "local", "ok": True})


def stream_minimax(name, code, request, mode, emit):
    # mmx does not emit token deltas in a pipe; send the finished reply as one delta.
    result = code_agent_minimax(name, code, request, mode)
    emit({"type": "delta", "text": result["reply"]})
    emit({"type": "done", **result})



def stream_code_agent(handler, hosts, payload):
    name, code, request, agent, mode = code_agent_request(payload)
    handler.send_response(200)
    handler.send_header("Content-Type", "application/x-ndjson")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Connection", "close")
    handler.end_headers()
    handler.close_connection = True

    def emit(event):
        handler.wfile.write((json.dumps(event) + "\n").encode("utf-8"))
        handler.wfile.flush()

    try:
        if agent == "local":
            if not isinstance(payload, dict):
                raise ValueError("Invalid request.")
            stream_local_agent(name, code, payload, mode, emit)
        elif agent == "minimax":
            stream_minimax(name, code, payload, mode, emit)
        else:
            labels = {"claude": "Claude", "grok": "Grok", "deepseek": "DeepSeek"}
            emit({"type": "status", "text": f"{labels.get(agent, agent)} is working in a temporary workspace…"})
            result = code_agent_cli(hosts, name, code, payload, mode, agent)
            emit({"type": "done", **result})
    except Exception as error:  # noqa: BLE001 - reported to the browser as a stream event
        emit({"type": "error", "message": str(error)})


def code_agent(hosts, payload):
    """Run the selected agent: the local lab router, a host CLI, or MiniMax on this machine."""
    name, code = code_file(payload, allow_empty=True)
    request = payload.get("prompt")
    if not isinstance(request, str) or not request.strip():
        raise ValueError("Write a request for the agent first.")
    if len(request) > 4000:
        raise ValueError("The request is longer than 4000 characters.")
    agent = payload.get("agent", "local")
    if agent not in CODE_AGENTS:
        raise ValueError("Unknown agent.")
    mode = payload.get("mode") if payload.get("mode") in ("agent", "chat") else "agent"
    if agent == "local":
        return code_agent_local(name, code, payload, mode)
    if agent == "minimax":
        return code_agent_minimax(name, code, payload, mode)
    return code_agent_cli(hosts, name, code, payload, mode, agent)

def router_models():
    with urllib.request.urlopen("http://127.0.0.1:18150/v1/models", timeout=5) as response:
        rows = json.load(response)["data"]
    if not isinstance(rows, list) or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("incomplete router catalog")
    return rows


def web(hosts, port, recorder_on=True, watch_only=False, autoplay_on=True):
    jobs, lock = {}, threading.Lock()
    auto = {
        "state": "starting" if recorder_on else "off",
        "detail": (
            "Checking the machines." if recorder_on
            else ("Watch-only lab: the recorder is off and this page cannot load, unload or send prompts."
                  if watch_only else "Auto-recorder is off (manual preview mode). Showing saved receipts.")
        ),
        "host": None,
        "preset": None,
        "benchmark": None,
        "saved": 0,
        "total": len(CATALOG),
        "models": 0,
        "models_done": 0,
        "queue": [],
        "active": [],
    }
    allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
    assets = {str(p.relative_to(ROOT / "assets")): p for p in (ROOT / "assets").rglob("*") if p.is_file() and p.suffix in TYPES}
    prompts = {entry["id"]: (ROOT / entry["prompt"]).read_text() for entry in CATALOG}
    sampler = live.Sampler(hosts)
    terminals = regular_terminal.Terminals(hosts)

    def static_auto_snapshot(statuses):
        import recorder
        mem = recorder.load_auto_memory()
        coverage = recorder.coverage_pairs()
        queue = recorder.queue_view(statuses, mem, coverage, {})
        done = sum(1 for item in queue if item["state"] == "done")
        saved = sum(item["saved"] for item in queue)
        total = len(queue) * len(CATALOG)
        prefix = (
            "Watch-only mode: recorder off, actions disabled." if watch_only
            else "Auto-recorder off (--no-recorder): manual checks enabled."
        )
        summary = f" {done} of {len(queue)} models finished, {saved} of {total} checks saved." if queue else ""
        return {
            "state": "off",
            "detail": (prefix + summary).strip(),
            "host": None,
            "preset": None,
            "benchmark": None,
            "saved": saved,
            "total": total,
            "models": len(queue),
            "models_done": done,
            "queue": queue,
            "active": [],
            "watch_only": watch_only,
            "recorder_on": False,
        }

    def run_job(key, action, *args):
        try:
            action(*args)
            outcome = None
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            outcome = str(error)
        with lock:
            previous = jobs.get(key) or {}
            jobs[key] = {"state": "done", "error": outcome, "action": previous.get("action"),
                         "manual": bool(previous.get("manual"))}
        if outcome is None and previous.get("action") in ("load", "reload") and not key.startswith("both/"):
            threading.Thread(target=speed_capture_after_load, args=(key,), daemon=True).start()

    def speed_capture_after_load(key):
        """Keep the speed table current: after a dashboard load, record one Run & time capture (The Last Shift, the
        task the table's earlier rows use) unless a benchmark or tuning job holds the host's GPU lock."""
        host = key.partition("/")[0]
        try:
            if (fleet.probe(host).get("gpu_lock") or {}).get("held"):
                print(f"speed capture skipped for {key}: GPU lock held", file=sys.stderr, flush=True)
                return
            capture_output(hosts, AUTO_CAPTURE_BENCH, key)
            print(f"speed capture recorded for {key}", file=sys.stderr, flush=True)
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            print(f"speed capture for {key} failed: {error}", file=sys.stderr, flush=True)

    def mark_manual(model_key):
        host, _, preset = str(model_key or "").partition("/")
        if host in hosts:
            fleet.check_name(preset, "preset")
            key = f"{host}/{preset}"
            with lock:
                job = jobs.get(key)
                if job is None:
                    jobs[key] = {"state": "done", "action": "load", "error": None, "manual": True}
                elif job.get("action") != "unload":
                    job["manual"] = True

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_data(self, status, body, kind):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def send_json(self, status, value):
            self.send_data(status, json.dumps(value).encode(), "application/json")

        def send_sse_stream(self, iterator):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            try:
                for event_name, payload in iterator:
                    self.wfile.write(stream.format_sse(event_name, payload))
                    self.wfile.flush()
            except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
                try:
                    self.wfile.write(stream.format_sse("error", {"error": str(error)}))
                    self.wfile.flush()
                except OSError:
                    pass

        def do_GET(self):
            if self.headers.get("Host") not in allowed:
                return self.send_json(403, {"error": "Unexpected Host header"})
            path, _, query = self.path.partition("?")
            if path == "/terminal/models":
                host = (parse_qs(query).get("host") or [""])[0]
                if watch_only or host not in hosts:
                    return self.send_json(403, {"error": "Host unavailable."})
                try:
                    return self.send_json(200, {"models": sorted(regular_terminal.grok_models(host))})
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    return self.send_json(503, {"error": "Grok configuration unavailable."})
            if path == "/lab/models":
                try:
                    return self.send_json(200, {"models": router_models()})
                except (OSError, ValueError, KeyError, TypeError):
                    return self.send_json(503, {"error": "Lab catalog unavailable."})
            if path == "/terminal/status":
                return self.send_json(200, {"available": not watch_only, "programs": ["shell", "opencode", "claude", "grok", "deepseek", "minimax"] if not watch_only else []})
            if path == "/events":
                return stream.serve_events(self, query, hosts, sampler)
            host_act = HOST_ACTION_ROUTE.match(path)
            if host_act and host_act.group(2) == "stream.mjpg":
                hname = host_act.group(1)
                qs = parse_qs(query, max_num_fields=6)
                one = lambda k, d: (qs.get(k) or [d])[0]
                try:
                    fps = int(one("fps", "24"))
                    quality = int(one("q", "65"))
                    host_desktop.serve_mjpeg(self, hname, hosts, fps=fps, quality=quality)
                    return
                except ValueError as error:
                    return self.send_json(404, {"error": str(error)})
                except OSError as error:
                    return self.send_json(502, {"error": str(error)})
            if host_act and host_act.group(2) == "screen.jpg":
                hname = host_act.group(1)
                try:
                    data = host_desktop.capture_screen(hname, hosts)
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                except ValueError as error:
                    return self.send_json(404, {"error": str(error)})
                except subprocess.TimeoutExpired as error:
                    return self.send_json(502, {"error": f"Desktop capture timed out: {error}"})
                except OSError as error:
                    return self.send_json(502, {"error": str(error)})
            run_act = RUN_ACTION_ROUTE.match(path)
            if run_act and run_act.group(2) in ("media", "archive", "transcript.txt"):
                rid, kind = run_act.group(1), run_act.group(2)
                try:
                    if kind == "transcript.txt":
                        data = runs_view.export_transcript_text(rid, hosts).encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "text/plain; charset=utf-8")
                        self.send_header("Content-Disposition", f'attachment; filename="{rid}-transcript.txt"')
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("X-Content-Type-Options", "nosniff")
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return
                    if kind == "media":
                        rel = (parse_qs(query, max_num_fields=4).get("path") or [None])[0]
                        data, mime = artifact_preview.read_media_any(rid, rel, hosts)
                        self.send_response(200)
                        self.send_header("Content-Type", mime)
                        self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("X-Content-Type-Options", "nosniff")
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return
                    tar = artifact_preview.archive_path(rid)
                    data = tar.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/gzip")
                    self.send_header("Content-Disposition", f'attachment; filename="{rid}-workspace.tar.gz"')
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                except ValueError as error:
                    return self.send_json(404, {"error": str(error)})
                except subprocess.TimeoutExpired as error:
                    return self.send_json(502, {"error": f"Host read timed out: {error}"})
                except OSError as error:
                    return self.send_json(500, {"error": str(error)})
            if path == "/showcase":
                return self.send_json(200, showcase.list_showcases())
            show_act = SHOWCASE_ROUTE.match(path)
            if show_act and show_act.group(2) == "cover.jpg":
                try:
                    data = showcase.cover_jpeg(show_act.group(1))
                except (ValueError, OSError) as error:
                    return self.send_json(404, {"error": str(error)})
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/judge/ai/status":
                import judging_ai
                return self.send_json(200, judging_ai.status())
            if path == "/judge/ai/calibration":
                import judging_calibrate
                return self.send_json(200, {"calibration": judging_calibrate.load(),
                                            "job": judging_calibrate.calibration_status()})
            if path == "/judge/ai/readiness":
                import judging_ai, judging_calibrate
                return self.send_json(200, {**judging_ai.readiness(hosts),
                                            "calibration_job": judging_calibrate.calibration_status()})
            if path == "/judge/queue" or JUDGE_ROUTE.match(path):
                import judging
                qs = parse_qs(query, max_num_fields=4)
                m = JUDGE_ROUTE.match(path)
                try:
                    if path == "/judge/queue":
                        return self.send_json(200, judging.queue((qs.get("judge") or [""])[0]))
                    code, kind = m.group(1), m.group(2)
                    if kind == "files":
                        return self.send_json(200, judging.files(code))
                    if kind == "ai":
                        import judging_ai
                        judging._run_for(code)
                        # Blind page: judges are shown as anonymous letters, so which judges were excluded
                        # (same family) cannot reveal the entry's model family.
                        raw = [r for r in judging_ai.ai_records() if r.get("code") == code]
                        letters = {j: chr(65 + i) for i, j in enumerate(sorted({r["judge"] for r in raw}))}
                        recs = [{"judge": f"Judge {letters[r['judge']]}", **{k: r.get(k) for k in
                                 ("item", "max", "sample", "score", "reason", "injection", "at")}} for r in raw]
                        return self.send_json(200, {"records": recs})
                    if kind == "file":
                        return self.send_json(200, judging.file_text(code, (qs.get("path") or [None])[0]))
                    if kind == "media":
                        data, mime = judging.media(code, (qs.get("path") or [None])[0])
                        self.send_response(200)
                        self.send_header("Content-Type", mime)
                        self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("X-Content-Type-Options", "nosniff")
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return
                    return self.send_json(405, {"error": "Use POST"})
                except ValueError as error:
                    return self.send_json(404, {"error": str(error)})
            routed = live.handle(path, query, hosts, sampler)
            if routed:
                return self.send_json(*routed)
            if path == "/":
                self.send_data(200, (ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/sw.js":   # the PWA service worker, served at the root so its scope is the whole dashboard
                self.send_data(200, (ROOT / "assets" / "sw.js").read_bytes(), TYPES[".js"])
            elif path == "/manifest.webmanifest":
                self.send_data(200, (ROOT / "assets" / "manifest.webmanifest").read_bytes(), TYPES[".webmanifest"])
            elif path.startswith("/assets/") and path[8:] in assets:
                asset = assets[path[8:]]
                self.send_data(200, asset.read_bytes(), TYPES[asset.suffix])
            elif path.startswith("/prompt/") and path[8:] in prompts:
                self.send_data(200, prompts[path[8:]].encode(), "text/plain; charset=utf-8")
            elif path == "/artifacts":
                self.send_json(200, {"artifacts": library.summaries()})
            elif path.startswith("/artifact/"):
                try:
                    self.send_json(200, library.read_artifact(path[10:]))
                except ValueError as error:
                    self.send_json(404, {"error": str(error)})
            elif path == "/vitals":
                with ThreadPoolExecutor(max_workers=len(hosts)) as pool:
                    samples = list(pool.map(fleet.live_vitals, hosts))
                self.send_json(200, {"hosts": samples})
            elif path == "/serving":   # latest scripts/serving/serving_bench.py result, copied to ~/bench-data/serving
                found = sorted((Path.home() / "bench-data" / "serving").glob("serving-*.json"))
                if not found:
                    return self.send_json(404, {"error": "No serving benchmark yet: run scripts/serving/serving_bench.py on a box and copy the JSON to ~/bench-data/serving/."})
                try:
                    return self.send_json(200, json.loads(found[-1].read_text()))
                except (OSError, ValueError) as error:
                    return self.send_json(500, {"error": f"Unreadable serving result: {error}"})
            elif path == "/lab-map":   # lab_map.py: live scan of both hosts, cached ten minutes; ?force=1 rescans
                import lab_map
                qs = parse_qs(query, max_num_fields=4)
                theme = (qs.get("theme") or [""])[0]
                html = lab_map.page(hosts, force=(qs.get("force") or [""])[0] == "1", theme=theme if theme in ("dark", "light") else None)
                self.send_data(200, html.encode(), "text/html; charset=utf-8")
            elif path == "/lab-watch":   # the lab map's warnings, for the dashboard's nav badge
                import lab_map
                self.send_json(200, lab_map.watch_summary(hosts))
            elif path == "/storage":
                force = (parse_qs(query, max_num_fields=4).get("force") or [""])[0] == "1"
                self.send_json(200, model_stage.inventory(hosts, force=force))
            elif path == "/store/summary":
                self.send_json(200, bench_store.summary_stats())
            elif path == "/store/query":
                qs = parse_qs(query, max_num_fields=6)
                one = lambda k: (qs.get(k) or [None])[0]
                try:
                    offset = int(one("offset") or 0)
                    rows = bench_store.query_joined(one("model"), one("benchmark"), one("engine"), limit=201, offset=offset)
                    self.send_json(200, {"rows": rows[:200], "has_more": len(rows) > 200, "offset": offset})
                except (ValueError, TypeError) as error:
                    self.send_json(400, {"error": str(error)})
            elif path == "/store/telemetry":
                qs = parse_qs(query, max_num_fields=2)
                rid = (qs.get("run_id") or [""])[0]
                if not runs_view.RUN_ID.fullmatch(rid):
                    return self.send_json(400, {"error": "Invalid run ID."})
                self.send_json(200, bench_store.run_telemetry(rid))
            elif path == "/catalog":
                with lock:
                    current = dict(jobs)
                statuses = survey(hosts)
                if recorder_on:
                    with lock:
                        automatic = dict(auto)
                        automatic["queue"] = list(auto.get("queue") or [])
                        automatic["active"] = list(auto.get("active") or [])
                        automatic["watch_only"] = False
                        automatic["recorder_on"] = True
                else:
                    automatic = static_auto_snapshot(statuses)
                try:
                    storage_inv = model_stage.inventory(hosts, force=False)
                except Exception:
                    storage_inv = None
                self.send_json(200, {
                    "benchmarks": CATALOG, "hosts": statuses, "pairs": pairs(statuses), "lab_settings": lab_settings(),
                    "engines": engine_inventory(statuses),
                    "sweeps": lab_intel.load_sweep_benchmarks(statuses),
                    "model_meta": lab_intel.load_model_catalog(),
                    "preflights": lab_intel.load_tool_preflights(),
                    "health": lab_intel.fleet_health_report(statuses),
                    "storage": storage_inv,
                    "store": bench_store.summary_stats(),
                    "jobs": current, "archive": list_archive(), "auto": automatic,
                    "artifacts": library.summaries(),
                })
            else:
                self.send_json(404, {"error": "Unknown route"})

        def do_POST(self):
            if watch_only:
                return self.send_json(403, {"error": "This lab was started with --watch-only."})
            origin = self.headers.get("Origin")
            if origin and origin.removeprefix("http://") not in allowed:
                return self.send_json(403, {"error": "Cross-origin request refused"})
            if self.headers.get("Host") not in allowed or self.headers.get_content_type() != "application/json":
                return self.send_json(415, {"error": "Expected a same-origin JSON request"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                limit = 131072 if self.path.startswith("/code/") else 4096
                if not 0 < length <= limit:
                    raise ValueError("Invalid request length.")
                payload = json.loads(self.rfile.read(length))
                if self.path == "/lab/daily":   # pin the everyday model on every box, or let boxes swap it (recipes.json)
                    if origin != f"http://{self.headers.get('Host')}":
                        return self.send_json(403, {"error": "Changing the everyday model needs a same-origin browser request."})
                    try:
                        return self.send_json(200, set_daily_pin(payload))
                    except ValueError as error:
                        return self.send_json(400, {"error": str(error)})
                if self.path == "/code/run":
                    if origin != f"http://{self.headers.get('Host')}":
                        return self.send_json(403, {"error": "Code actions require a same-origin browser request."})
                    return self.send_json(200, code_run(hosts, payload))
                if self.path == "/code/agent":
                    if origin != f"http://{self.headers.get('Host')}":
                        return self.send_json(403, {"error": "Code actions require a same-origin browser request."})
                    return self.send_json(200, code_agent(hosts, payload))
                if self.path == "/code/agent/stream":
                    if origin != f"http://{self.headers.get('Host')}":
                        return self.send_json(403, {"error": "Code actions require a same-origin browser request."})
                    try:
                        return stream_code_agent(self, hosts, payload)
                    except ValueError as error:
                        return self.send_json(400, {"error": str(error)})
                if self.path.startswith("/terminal/"):
                    if origin != f"http://{self.headers.get('Host')}":
                        return self.send_json(403, {"error": "Terminal requires a same-origin browser request."})
                    action = self.path.removeprefix("/terminal/")
                    return self.send_json(200, terminals.dispatch(action, payload))
                if self.path == "/smoke":
                    return self.send_json(200, smoke(hosts, payload["benchmark"], payload["model"]))
                if self.path == "/smoke/stream":
                    return self.send_sse_stream(smoke_stream(hosts, payload["benchmark"], payload["model"]))
                if self.path == "/capture":
                    mark_manual(payload.get("model"))
                    return self.send_json(200, capture_output(hosts, payload["benchmark"], payload["model"]))
                if self.path == "/capture/stream":
                    mark_manual(payload.get("model"))
                    return self.send_sse_stream(capture_stream(hosts, payload["benchmark"], payload["model"]))
                if self.path == "/archive":
                    return self.send_json(200, save_archive(payload, hosts))
                if self.path == "/store/sync":
                    act = str(payload.get("action") or "sync")
                    if act == "backup":
                        return self.send_json(200, bench_store.backup_to_nas(dry_run=bool(payload.get("dry_run"))))
                    return self.send_json(200, bench_store.migrate_all(statuses=survey(hosts)))
                if self.path == "/storage/stage":
                    act = str(payload.get("action") or "")
                    rel = model_stage.check_rel(payload.get("rel"))
                    target_host = str(payload.get("host") or "auto")
                    if target_host != "auto" and target_host not in hosts:
                        raise ValueError("Unknown host.")
                    dry_run = bool(payload.get("dry_run"))
                    if act == "offload":
                        if target_host == "auto":
                            raise ValueError("Specify a host for offload.")
                        # Security rule: Lab HTTP API NEVER deletes local NVMe weights; delete_local is strictly CLI-only.
                        if dry_run:
                            return self.send_json(200, model_stage.offload(rel, target_host, delete_local=False, dry_run=True, hosts=hosts))
                        key = f"stage:{target_host}:{rel}"
                        with lock:
                            if jobs.get(key, {}).get("state") == "working":
                                raise ValueError(f"{key} is already running.")
                            jobs[key] = {"state": "working", "action": "offload", "error": None, "manual": True}
                        threading.Thread(target=run_job, args=(key, model_stage.offload, rel, target_host, False, False, hosts), daemon=True).start()
                        return self.send_json(202, {"accepted": key})
                    if act == "onload":
                        source = str(payload.get("source") or "auto")
                        if dry_run:
                            return self.send_json(200, model_stage.onload(rel, host=target_host, source=source, dry_run=True, hosts=hosts))
                        key = f"stage:{target_host}:{rel}"
                        with lock:
                            if jobs.get(key, {}).get("state") == "working":
                                raise ValueError(f"{key} is already running.")
                            jobs[key] = {"state": "working", "action": "onload", "error": None, "manual": True}
                        threading.Thread(target=run_job, args=(key, model_stage.onload, rel, target_host, source, 150.0, False, hosts), daemon=True).start()
                        return self.send_json(202, {"accepted": key})
                    raise ValueError("action must be 'onload' or 'offload'.")
                if self.path == "/judge/ai/run":
                    import judging, judging_ai
                    ids = payload.get("run_ids")
                    if ids is None:
                        ids = list(judging._eligible())
                    if not isinstance(ids, list) or not all(isinstance(i, str) and runs_view.RUN_ID.fullmatch(i) for i in ids):
                        raise ValueError("run_ids must be a list of run ids.")
                    return self.send_json(202, judging_ai.start(ids, hosts))
                if self.path == "/judge/ai/calibrate":
                    import judging_calibrate
                    ids = payload.get("source_runs")
                    if ids is not None and (not isinstance(ids, list) or not all(isinstance(i, str) and runs_view.RUN_ID.fullmatch(i) for i in ids)):
                        raise ValueError("source_runs must be a list of run ids.")
                    return self.send_json(202, judging_calibrate.start_calibration(hosts, ids))
                judge_act = JUDGE_ROUTE.match(self.path)
                if judge_act and judge_act.group(2) in ("play", "score"):
                    import judging
                    code = judge_act.group(1)
                    if judge_act.group(2) == "play":
                        return self.send_json(200, judging.play(code))
                    return self.send_json(200, judging.submit(code, payload.get("judge"), payload.get("scores"),
                                                              payload.get("notes") or ""))
                host_act = HOST_ACTION_ROUTE.match(self.path)
                if host_act and host_act.group(2) == "mode":
                    code, body = mode_switch(hosts, host_act.group(1), payload)
                    return self.send_json(code, body)
                if host_act and host_act.group(2) == "desktop":
                    return self.send_json(200, host_desktop.open_screen_sharing(host_act.group(1), hosts))
                if host_act and host_act.group(2) == "input":
                    return self.send_json(200, host_desktop.send_input(host_act.group(1), hosts, payload))
                show_act = SHOWCASE_ROUTE.match(self.path)
                if show_act and show_act.group(2) == "open":
                    return self.send_json(200, showcase.open_showcase(show_act.group(1)))
                run_act = RUN_ACTION_ROUTE.match(self.path)
                if run_act and run_act.group(2) == "launch":
                    rid = run_act.group(1)
                    mode = str(payload.get("mode") or "auto")
                    return self.send_json(200, artifact_preview.launch_on_mbp(rid, mode))
                if run_act and run_act.group(2) == "open-native":
                    rel = str(payload.get("path") or "")
                    return self.send_json(200, artifact_preview.open_native(run_act.group(1), rel, hosts))
                if run_act and run_act.group(2) == "postmortem":
                    rid = run_act.group(1)
                    runs_view.find_run(rid)
                    saved = postmortem.save_note(
                        rid,
                        str(payload.get("category") or "unclassified"),
                        payload.get("summary") or "",
                        payload.get("lesson") or "",
                        payload.get("action_item") or "",
                    )
                    return self.send_json(200, {"ok": True, "postmortem": saved})
                host, _, preset = str(payload["model"]).partition("/")
                if host not in hosts and host != "both":
                    raise ValueError("Unknown host.")
                fleet.check_name(preset, "preset")
                key = f"{host}/{preset}"
                if self.path in ("/load", "/reload", "/unload") and not payload.get("confirm_regular"):
                    warning = regular_mode_warning(hosts if host == "both" else [host], self.path)
                    if warning:
                        return self.send_json(409, {"error": warning, "needs_confirm": True})
                if self.path == "/load" and not payload.get("confirm_shared"):
                    for check_host in (hosts if host == "both" else [host]):
                        warning = halogen_sharing_warning(check_host, preset)
                        if warning:
                            return self.send_json(409, {"error": warning, "needs_confirm": True})
                if host == "both" and self.path == "/load":
                    action, args = fleet.load_pair, (hosts, preset, bool(payload.get("evict")))
                elif host == "both" and self.path == "/unload":
                    action, args = fleet.unload_pair, (hosts, preset)
                elif host == "both":
                    return self.send_json(404, {"error": "Unknown route"})
                elif self.path == "/load":
                    action, args = fleet.load, (host, preset)
                elif self.path == "/reload":
                    action, args = fleet.reload, (host, preset)
                elif self.path == "/unload":
                    action, args = fleet.unload, (host, int(payload["port"]))
                else:
                    return self.send_json(404, {"error": "Unknown route"})
                with lock:
                    if jobs.get(key, {}).get("state") == "working":
                        raise ValueError(f"{key} is already busy.")
                    busy_hosts = {item.get("host") for item in (auto.get("active") or [])}
                    if self.path in ("/load", "/reload") and (host in busy_hosts or (host == "both" and busy_hosts)):
                        raise ValueError(f"{host} is recording benchmarks.")
                    keep = self.path in ("/load", "/reload") or (
                        self.path != "/unload" and jobs.get(key, {}).get("manual"))
                    jobs[key] = {"state": "working", "action": self.path[1:], "error": None, "manual": bool(keep)}
                threading.Thread(target=run_job, args=(key, action, *args), daemon=True).start()
                self.send_json(202, {"accepted": key})
            except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.TimeoutExpired) as error:
                self.send_json(400, {"error": str(error)})

    if recorder_on and not watch_only:
        import recorder
        threading.Thread(target=recorder.auto_loop, args=(hosts, jobs, lock, auto), name="benchmark-auto", daemon=True).start()
    if autoplay_on and not watch_only:
        import autoplay
        autoplay.start(hosts)
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"http://127.0.0.1:{port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["tui", "web", "runs"])
    parser.add_argument("--host", action="append", help="SSH alias of a model host (repeatable; default strix1 and strix2)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--watch-only", action="store_true", help="web: no recorder, no loads, unloads or prompts")
    parser.add_argument("--no-recorder", action="store_true", help="web: disable the background auto-recorder; manual actions remain enabled")
    parser.add_argument("--no-autoplay", action="store_true", help="web: do not open finished runs' games on this Mac")
    parser.add_argument("--runs-dir", action="append", help="run folder to read (repeatable; default runs/ and run-clean)")
    parser.add_argument("--watch", action="store_true", help="runs: redraw the progress meters every 2 s")
    args = parser.parse_args()
    hosts = [fleet.check_name(h, "host") for h in (args.host or ["strix1", "strix2"])]
    runs_view.configure(args.runs_dir)
    try:
        if args.mode in ("tui", "runs"):
            import labtui
            labtui.main(args.mode, hosts, args.watch)
        else:
            web(hosts, args.port, recorder_on=not (args.watch_only or args.no_recorder), watch_only=args.watch_only,
                autoplay_on=not args.no_autoplay)
    except subprocess.CalledProcessError:
        raise SystemExit(1)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")
