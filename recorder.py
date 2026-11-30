"""Walk every agent-ready one-box model. One model per machine. Unload only what this lab finished."""
import json
import subprocess
import sys
import threading
import time

import bench
import fleet


def coverage_pairs():
    """Tasks already saved, keyed by benchmark and model. The host does not matter."""
    return {(item.get("benchmark"), item.get("selected_model")) for item in bench.list_archive()}


def _count(bucket, key):
    item = (bucket or {}).get(key) or {}
    try:
        return int(item.get("n") or 0)
    except (TypeError, ValueError):
        return 0


def load_auto_memory():
    try:
        data = json.loads(bench.AUTO_MEMORY.read_text())
    except (OSError, json.JSONDecodeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    owned = {item for item in (data.get("owned") or []) if isinstance(item, str) and "/" in item}
    host, preset = data.get("host"), data.get("preset")
    if data.get("offered") and isinstance(host, str) and isinstance(preset, str) and host and preset:
        owned.add(f"{host}/{preset}")
    hands_off = {item for item in (data.get("hands_off") or []) if isinstance(item, str)}
    failed = data.get("failed") if isinstance(data.get("failed"), dict) else {}
    load_failed = data.get("load_failed") if isinstance(data.get("load_failed"), dict) else {}
    unload_failed = data.get("unload_failed") if isinstance(data.get("unload_failed"), dict) else {}
    return {"owned": owned, "hands_off": hands_off, "failed": dict(failed),
            "load_failed": dict(load_failed), "unload_failed": dict(unload_failed)}


def save_auto_memory(mem):
    bench.AUTO_MEMORY.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "owned": sorted(mem["owned"]),
        "hands_off": sorted(mem["hands_off"]),
        "failed": mem["failed"],
        "load_failed": mem["load_failed"],
        "unload_failed": mem["unload_failed"],
    }
    temporary = bench.AUTO_MEMORY.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, indent=1) + "\n")
    temporary.replace(bench.AUTO_MEMORY)


def copy_memory(mem):
    return {
        "owned": set(mem["owned"]),
        "hands_off": set(mem["hands_off"]),
        "failed": json.loads(json.dumps(mem["failed"])),
        "load_failed": json.loads(json.dumps(mem["load_failed"])),
        "unload_failed": json.loads(json.dumps(mem["unload_failed"])),
    }


def saved_ids(preset, coverage):
    return {benchmark for benchmark, model in coverage if model == preset}


def tasks_left(preset, coverage, mem):
    done = saved_ids(preset, coverage)
    return [entry["id"] for entry in bench.CATALOG
            if entry["id"] not in done and _count(mem["failed"], f"{preset}/{entry['id']}") < bench.FAIL_LIMIT]


def skipped_ids(preset, coverage, mem):
    done = saved_ids(preset, coverage)
    return [entry["id"] for entry in bench.CATALOG
            if entry["id"] not in done and _count(mem["failed"], f"{preset}/{entry['id']}") >= bench.FAIL_LIMIT]


def retry_ids(preset, coverage, mem):
    return [benchmark for benchmark in tasks_left(preset, coverage, mem)
            if _count(mem["failed"], f"{preset}/{benchmark}") > 0]


def fleet_presets(statuses):
    """One-box models with at least 64K of context, smallest first."""
    found = {}
    for status in statuses:
        for model in status.get("models") or []:
            if model.get("boxes", 1) != 1 or not model.get("agent_ready") or not model.get("present"):
                continue
            name = model.get("preset")
            if not name:
                continue
            gib = model.get("gib") or 0
            current = found.get(name)
            if current is None or gib > current["gib"]:
                found[name] = {"preset": name, "gib": gib, "ctx": model.get("ctx") or 0}
    return [found[name] for name in sorted(found, key=lambda name: (found[name]["gib"], name))]


def host_free(status):
    return (status.get("gtt_total_gib") or 0) - (status.get("gtt_used_gib") or 0)


def host_free_ram(status):
    return (status.get("ram_total_gib") or 0) - (status.get("ram_used_gib") or 0)


def live_models(status):
    return [model for model in status.get("models") or [] if model.get("state") in ("running", "loading")]


def gpu_blocked(statuses):
    """A two-box model, or an RPC worker that is up, is using both machines' GPUs."""
    for item in bench.pairs(statuses):
        if item.get("state") in ("running", "loading"):
            return item
    lender = next((status for status in statuses if status.get("rpc_worker") == "active"), None)
    if lender:
        return {"preset": "rpc-server", "main": lender.get("host"), "state": "running"}
    return None


def assign_work(statuses, mem, coverage, pinned=()):
    """One next action per machine. A host that is already serving a model is not given a second one.
    pinned keys (host/preset) were loaded by hand and are left running."""
    pinned = set(pinned or ())
    actions = []
    claimed = set()
    idle = []
    for status in statuses:
        if not status.get("online") or status.get("rpc_worker") == "active":
            continue
        host = status.get("host")
        lock = status.get("gpu_lock") or {}
        if lock.get("held"):  # a benchmark run or a measurement owns this GPU: no prompts, loads or unloads here
            for model in live_models(status):
                claimed.add(model.get("preset"))
            actions.append({"host": host, "kind": "blocked", "preset": f"GPU lock: {lock.get('owner') or 'held'}",
                            "benchmark": None, "port": None})
            continue
        if status.get("mode") == "regular":   # scripts/machine-mode.py: Ian is coding here; no loads, unloads or prompts
            for model in live_models(status):
                claimed.add(model.get("preset"))
            actions.append({"host": host, "kind": "blocked", "preset": "regular coding (machine-mode)",
                            "benchmark": None, "port": None})
            continue
        active = live_models(status)
        for model in active:
            claimed.add(model.get("preset"))
        if not active:
            idle.append(status)
            continue
        if any(model.get("state") == "loading" for model in active):
            continue
        ready = [model for model in active
                 if model.get("boxes", 1) == 1 and model.get("agent_ready") and model.get("state") == "running"]
        other = [model for model in active if model not in ready]
        workable = [(model, tasks_left(model["preset"], coverage, mem)) for model in ready]
        workable = [(model, left) for model, left in workable if left]
        if workable:
            model, left = max(workable, key=lambda item: len(item[1]))
            actions.append({"host": host, "kind": "record", "preset": model["preset"],
                            "benchmark": left[0], "port": model.get("port")})
            continue
        owned_done = [model for model in ready
                      if f"{host}/{model['preset']}" in mem["owned"]
                      and f"{host}/{model['preset']}" not in pinned
                      and not tasks_left(model["preset"], coverage, mem)]
        if owned_done and _count(mem["unload_failed"], f"{host}/{owned_done[0]['preset']}") < bench.LOAD_LIMIT:
            model = owned_done[0]
            actions.append({"host": host, "kind": "unload", "preset": model["preset"],
                            "benchmark": None, "port": model.get("port")})
            continue
        held = (other or ready or active)[0]
        actions.append({"host": host, "kind": "blocked", "preset": held.get("preset"), "benchmark": None, "port": None})
    idle.sort(key=host_free, reverse=True)
    for status in idle:
        host = status.get("host")
        choice = None
        for spec in fleet_presets(statuses):
            name = spec["preset"]
            if name in claimed or name in mem["hands_off"]:
                continue
            if _count(mem["load_failed"], name) >= bench.LOAD_LIMIT:
                continue
            if not tasks_left(name, coverage, mem):
                continue
            model = next((item for item in status.get("models") or []
                          if item.get("preset") == name and item.get("present")), None)
            if model is None:
                continue
            need = (model.get("gib") or spec["gib"]) + fleet.HEADROOM_GIB
            if host_free(status) < need or host_free_ram(status) < need:
                continue
            choice = name
            break
        if choice:
            claimed.add(choice)
            actions.append({"host": host, "kind": "load", "preset": choice, "benchmark": None, "port": None})
    return actions


def note_hands_off(statuses, mem, coverage, inflight):
    """If someone unloads a model this lab was still recording, leave that model alone."""
    running = set()
    for status in statuses:
        host = status.get("host")
        for model in live_models(status):
            if f"{host}/{model.get('preset')}" in mem["owned"]:
                running.add(f"{host}/{model.get('preset')}")
    changed = False
    seen = mem.setdefault("seen", set())
    for key in list(seen):
        host, _, preset = key.partition("/")
        flight = inflight.get(host) if isinstance(inflight, dict) else None
        if key in running or (flight and flight.get("preset") == preset):
            continue
        if tasks_left(preset, coverage, mem):
            mem["hands_off"].add(preset)
            mem["owned"].discard(key)
            changed = True
        seen.discard(key)
    for key in running:
        seen.add(key)
    return changed


def queue_view(statuses, mem, coverage, inflight):
    flights = list(inflight.values()) if isinstance(inflight, dict) else list(inflight)
    items = []
    for spec in fleet_presets(statuses):
        name = spec["preset"]
        left = tasks_left(name, coverage, mem)
        skipped = skipped_ids(name, coverage, mem)
        flight = next((item for item in flights if item.get("preset") == name), None)
        host = flight.get("host") if flight else None
        error = None
        if flight:
            state = {"record": "recording", "load": "loading", "unload": "unloading"}.get(flight.get("kind"), "recording")
        elif _count(mem["load_failed"], name) >= bench.LOAD_LIMIT:
            state = "failed"
            error = (mem["load_failed"].get(name) or {}).get("error")
        elif name in mem["hands_off"] and left:
            state = "left"
            error = "Unloaded before its checks finished. The lab will not load it again."
        elif not left and not skipped:
            state = "done"
        elif not left and skipped:
            state = "partial"
            error = f"{len(skipped)} tasks were skipped after repeated failures."
        else:
            state = "queued"
        if host is None:
            for status in statuses:
                for model in status.get("models") or []:
                    if model.get("preset") == name and model.get("state") in ("running", "loading"):
                        host = status.get("host")
        items.append({
            "preset": name,
            "gib": spec["gib"],
            "ctx": spec["ctx"],
            "saved": len(saved_ids(name, coverage)),
            "skipped": skipped,
            "retrying": retry_ids(name, coverage, mem),
            "total": len(bench.CATALOG),
            "state": state,
            "host": host,
            "benchmark": flight.get("benchmark") if flight else None,
            "error": error,
        })
    rank = {"recording": 0, "loading": 1, "unloading": 2, "queued": 3, "partial": 4, "left": 5, "failed": 6, "done": 7}
    items.sort(key=lambda item: (rank.get(item["state"], 9), item["gib"], item["preset"]))
    return items


def fleet_detail(queue, inflight, blocked):
    if blocked:
        where = blocked.get("main") or "the link"
        return f"{blocked.get('preset')} on {where} is using the GPUs. The queue waits."
    bits = []
    for item in inflight.values():
        if item.get("kind") == "record":
            bits.append(f"Recording {item.get('benchmark')} on {item.get('preset')} ({item.get('host')}).")
        elif item.get("kind") == "load":
            bits.append(f"Loading {item.get('preset')} on {item.get('host')}.")
        elif item.get("kind") == "unload":
            bits.append(f"Unloading {item.get('preset')} on {item.get('host')}. Its checks are saved.")
    done = sum(1 for item in queue if item["state"] == "done")
    checks = sum(item["saved"] for item in queue)
    goal = len(queue) * len(bench.CATALOG)
    summary = f"{done} of {len(queue)} models finished, {checks} of {goal} checks saved."
    if not bits and queue and done == len(queue):
        return f"All {len(queue)} agent-ready models have a routing check for every task."
    if not bits:
        waiting = [item["preset"] for item in queue if item["state"] == "queued"]
        if waiting:
            bits.append("Waiting for a free machine.")
        elif queue:
            bits.append("Nothing else is queued.")
    return (" ".join(bits) + " " + summary).strip()


def auto_loop(hosts, jobs, lock, auto):
    """Record every agent-ready model, one per machine, and unload the ones this lab finished."""
    mem = load_auto_memory()
    mem["seen"] = set()
    inflight = {}
    save_auto_memory(mem)

    def publish(statuses, blocked=None):
        with lock:
            snapshot = copy_memory(mem)
            flights = {host: dict(item) for host, item in inflight.items()}
        coverage = coverage_pairs()
        queue = queue_view(statuses, snapshot, coverage, flights)
        active = list(flights.values())
        lead = next((item for item in active if item.get("kind") == "record"), None) or (active[0] if active else None)
        kinds = {item.get("kind") for item in active}
        if blocked:
            state = "paused"
        elif "record" in kinds:
            state = "recording"
        elif "load" in kinds or "unload" in kinds:
            state = "loading"
        elif queue and all(item["state"] == "done" for item in queue):
            state = "done"
        elif queue and all(item["state"] in ("done", "failed", "partial", "left") for item in queue):
            state = "failed" if any(item["state"] == "failed" for item in queue) else "done"
        else:
            state = "waiting"
        with lock:
            auto.clear()
            auto.update({
                "state": state,
                "detail": fleet_detail(queue, flights, blocked),
                "host": None if lead is None else lead.get("host"),
                "preset": None if lead is None else lead.get("preset"),
                "benchmark": None if lead is None else lead.get("benchmark"),
                "saved": sum(item["saved"] for item in queue),
                "total": len(queue) * len(bench.CATALOG),
                "models": len(queue),
                "models_done": sum(1 for item in queue if item["state"] == "done"),
                "queue": queue,
                "active": active,
            })

    def remember(mutator):
        with lock:
            mutator()
            save_auto_memory(mem)

    def note(bucket, key, error):
        def mutate():
            item = bucket.get(key) or {"n": 0}
            item["n"] = _count(bucket, key) + 1
            item["error"] = str(error)[:300]
            bucket[key] = item
        remember(mutate)

    def perform(action, key):
        host, preset = action["host"], action["preset"]
        try:
            if bench.marked_regular(host):
                pass   # marked for coding since the survey: do nothing and count no failure (the job reads done)
            elif action["kind"] == "load":
                fleet.load(host, preset)
                remember(lambda: (mem["owned"].add(f"{host}/{preset}"), mem["load_failed"].pop(preset, None)))
            elif action["kind"] == "unload":
                port = action.get("port")
                if not port:
                    raise ValueError(f"{preset} on {host} has no port to stop.")
                fleet.unload(host, int(port))
            elif action["kind"] == "record":
                result = bench.smoke(hosts, action["benchmark"], f"{host}/{preset}")
                slot = f"{preset}/{action['benchmark']}"
                if result.get("archived"):
                    remember(lambda: mem["failed"].pop(slot, None))
                else:
                    note(mem["failed"], slot, result.get("archive_error") or "The receipt was not saved.")
        except (OSError, ValueError, subprocess.TimeoutExpired, json.JSONDecodeError) as error:
            if action["kind"] == "load":
                note(mem["load_failed"], preset, error)
            elif action["kind"] == "unload":
                note(mem["unload_failed"], f"{host}/{preset}", error)
            elif action["kind"] == "record":
                note(mem["failed"], f"{preset}/{action['benchmark']}", error)
            with lock:
                previous = jobs.get(key) or {}
                jobs[key] = {"state": "done", "action": action["kind"], "error": str(error),
                             "manual": bool(previous.get("manual"))}
        else:
            with lock:
                if action["kind"] in ("load", "unload"):
                    previous = jobs.get(key) or {}
                    jobs[key] = {"state": "done", "action": action["kind"], "error": None,
                                 "manual": bool(previous.get("manual"))}
        finally:
            with lock:
                inflight.pop(host, None)

    def start(action):
        host = action["host"]
        key = f"{host}/{action['preset']}"
        with lock:
            if host in inflight:
                return
            if any(name.startswith(host + "/") and job.get("state") == "working" for name, job in jobs.items()):
                return
            if action["kind"] == "unload" and jobs.get(key, {}).get("manual"):
                return
            inflight[host] = dict(action)
            if action["kind"] in ("load", "unload"):
                previous = jobs.get(key) or {}
                jobs[key] = {"state": "working", "action": action["kind"], "error": None,
                             "manual": bool(previous.get("manual"))}
        threading.Thread(target=perform, args=(action, key), name=f"bench-{host}", daemon=True).start()

    while True:
        try:
            statuses = bench.survey(hosts)
            blocked = gpu_blocked(statuses)
            if blocked:
                publish(statuses, blocked)
                time.sleep(20)
                continue
            coverage = coverage_pairs()
            with lock:
                flights = {host: dict(item) for host, item in inflight.items()}
                pinned = {key for key, job in jobs.items() if job.get("manual")}
                if note_hands_off(statuses, mem, coverage, flights):
                    save_auto_memory(mem)
                snapshot = copy_memory(mem)
            actions = assign_work(statuses, snapshot, coverage, pinned)
            for action in actions:
                if action["kind"] in ("record", "load", "unload"):
                    start(action)
            publish(statuses, None)
            time.sleep(5 if inflight else 20)
        except Exception as error:
            print(f"auto: {error}", file=sys.stderr, flush=True)
            time.sleep(20)
