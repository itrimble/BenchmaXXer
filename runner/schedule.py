"""Place suite.json benchmarks onto hosts without touching a machine.

The order is a toolchain grouping, not a measured timing. Specs that fail in a few
minutes come before C++ and simulation, then Godot and Blender, then ffmpeg.
ComfyUI benchmarks stay on a host whose occupant is comfy. last-train-below-trailer
stays out of every suite until its time budget is set from the measured shot cost
(28 Nov: about 18 min per 5.2 s bf16 H3 shot on one box) and one split-box run
through the runner has passed. It can be run singly (runner/comfyhost.py starts the
bf16 video tree with Comfy Kitchen attention; the sandbox reaches Kokoro on
127.0.0.1:18082). See its evaluator README for the measurements.

schedule() returns a matrix spec. It does not load, unload, probe, or take the GPU
lock. submit() writes one queue file for a plan that is already running and also
does not take the lock. The runner claims that file between cells.

A comfy cell records model_host, the plan's single llm host. Egress on the comfy
host dials that host's 127.0.0.1 model port with ssh -W. Zero or several llm hosts
is an error, not a guess. Fair mode never places a comfy cell.
"""
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import fleet  # noqa: E402
from runner.harnesses import NAMES  # noqa: E402
from runner.resume import parse_budget  # noqa: E402
from runner.session import MODEL, RUN_ID  # noqa: E402

# Toolchain groups. Fair mode ignores this and uses suite.json order.
SPEC = ("kanban-board", "gameplay-qa", "character-voice", "noir-dead-air", "strategy-crisis")
COMPILE = ("cpp-typing-tutor", "cpp-synth", "cpp-pinball", "cpp-voxel", "clockwork-rescue",
           "prism-live-mix", "sand-machine", "dungeon-daily", "tombstone-run", "last-shift-fps", "comfy-golf")
ENGINE = ("godot-golf", "godot-blackout", "lantern-workshop")
MEDIA = ("ad-in-a-minute", "two-box-finale", "noisy-subtitles")
COMFY = ("comfyui-damage-states", "comfyui-game-trailer")
BLOCKED = ("last-train-below-trailer",)
SWEEP_TEXT = SPEC + COMPILE + ENGINE + MEDIA
CLASSES = {bench: "text" for bench in SWEEP_TEXT}
CLASSES.update({bench: "comfy" for bench in COMFY})
CLASSES.update({bench: "blocked" for bench in BLOCKED})
BLOCKED_OCCUPANT = {"last-train-below-trailer": "comfy"}
OCCUPANT_FOR = {"text": "llm", "comfy": "comfy", "blocked": "comfy"}


def slug(text):
    return re.sub(r"[^A-Za-z0-9.-]+", "-", text).strip("-")[:48]


def catalog_ids():
    """Benchmark ids in suite.json order. Raises if the class table has drifted."""
    catalog = json.loads((ROOT / "suite.json").read_text())["benchmarks"]
    ids = [item["id"] for item in catalog]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("suite.json benchmark ids are empty or repeated")
    known = list(SWEEP_TEXT + COMFY + BLOCKED)
    if len(known) != len(set(known)) or set(known) != set(ids):
        missing = sorted(set(ids) - set(known))
        extra = sorted(set(known) - set(ids))
        raise ValueError(f"class table does not match suite.json (missing {missing}, extra {extra})")
    return ids


def run_id(schedule_id, benchmark, harness, model, repeat, suffix=""):
    rid = f"{schedule_id}-{benchmark}-{harness}-{slug(model)}{suffix}-r{repeat}"
    if not RUN_ID.match(rid):
        raise ValueError(f"run id {rid!r} is empty or longer than 151 characters")
    return rid


def required_occupant(benchmark, allow_blocked):
    """The host occupant a benchmark needs. Blocked ids raise unless allow_blocked."""
    if benchmark not in CLASSES:
        raise ValueError(f"unknown benchmark {benchmark!r}")
    kind = CLASSES[benchmark]
    if kind == "blocked" and not allow_blocked:
        raise ValueError(f"{benchmark} is blocked; pass --allow-blocked")
    if kind == "blocked":
        return BLOCKED_OCCUPANT.get(benchmark, OCCUPANT_FOR["blocked"])
    return OCCUPANT_FOR[kind]


def parse_place(item):
    """('strix2', 'llm') from 'strix2=llm'."""
    host, sep, occupant = str(item).partition("=")
    if sep != "=" or occupant not in ("llm", "comfy") or not host:
        raise ValueError(f"place must be host=llm or host=comfy, not {item!r}")
    return fleet.check_name(host, "host"), occupant


def _places(places):
    """Ordered {host: occupant}. The same host cannot be both occupants."""
    out = {}
    for item in places:
        host, occupant = item if isinstance(item, tuple) else parse_place(item)
        host = fleet.check_name(host, "host")
        if occupant not in ("llm", "comfy"):
            raise ValueError(f"occupant must be llm or comfy, not {occupant!r}")
        if host in out and out[host] != occupant:
            raise ValueError(f"{host} cannot be both {out[host]} and {occupant}")
        out[host] = occupant
    if not out:
        raise ValueError("name at least one host with --place host=llm or host=comfy")
    return out


def _only(only):
    if only is None:
        return None
    if isinstance(only, str):
        only = [part.strip() for part in only.split(",")]
    ids = [part for part in only if part]
    if len(ids) != len(set(ids)):
        raise ValueError("repeated benchmark id")
    return ids


def _select(mode, only, allow_blocked):
    """(text ids in run order, comfy ids in run order) after the class filter."""
    catalog = catalog_ids()
    wanted = _only(only)
    if wanted is not None:
        unknown = [bench for bench in wanted if bench not in set(catalog)]
        if unknown:
            raise ValueError(f"unknown benchmark: {', '.join(unknown)}")
    chosen_text, chosen_comfy = [], []
    text_order = catalog if mode == "fair" else list(SWEEP_TEXT)
    for bench in text_order:
        if wanted is not None and bench not in wanted:
            continue
        if CLASSES[bench] != "text":
            continue
        chosen_text.append(bench)
    for bench in list(COMFY) + list(BLOCKED):
        kind = CLASSES[bench]
        if wanted is not None and bench not in wanted:
            continue
        if wanted is None and (kind == "blocked" or mode == "fair"):
            continue
        if kind == "blocked" and not allow_blocked:
            raise ValueError(f"{bench} is blocked; pass --allow-blocked")
        need = BLOCKED_OCCUPANT.get(bench, "comfy") if kind == "blocked" else "comfy"
        if need == "llm":
            chosen_text.append(bench)
            continue
        if mode == "fair":
            raise ValueError(f"{bench} needs a comfy host; fair runs text benchmarks on one llm host")
        chosen_comfy.append(bench)
    if not chosen_text and not chosen_comfy:
        raise ValueError("the plan has no benchmarks")
    return chosen_text, chosen_comfy


def _deal(ids, hosts):
    buckets = {host: [] for host in hosts}
    for index, bench in enumerate(ids):
        buckets[hosts[index % len(hosts)]].append(bench)
    return buckets


def peer_llm_host(places):
    """The one llm host a comfy cell dials. Any other count is a plan error."""
    llm = [host for host, occupant in places.items() if occupant == "llm"]
    if len(llm) != 1:
        raise ValueError(
            "a comfy benchmark dials the model on exactly one llm host "
            f"(ssh -W to 127.0.0.1); this plan has {len(llm)}")
    return llm[0]


def model_host_for(places, host, benchmark):
    """None when the model is on the candidate host. The llm host for a comfy cell."""
    if not places or places.get(host) != "comfy":
        return None
    if CLASSES.get(benchmark) not in ("comfy", "blocked"):
        return None
    return peer_llm_host(places)


def _cells(schedule_id, harness, model, by_host, repeats, reverse_even, suffix):
    cells, seen = [], set()
    hosts = list(by_host)
    for repeat in range(1, repeats + 1):
        flipped = reverse_even and repeat % 2 == 0
        for index in range(max((len(ids) for ids in by_host.values()), default=0)):
            for host in hosts:
                ids = by_host[host]
                if flipped:
                    ids = list(reversed(ids))
                if index >= len(ids):
                    continue
                bench = ids[index]
                rid = run_id(schedule_id, bench, harness, model, repeat, suffix)
                if rid in seen:
                    raise ValueError(f"two cells would share the run id {rid}")
                seen.add(rid)
                cells.append({"run_id": rid, "benchmark": bench, "harness": harness, "model": model,
                              "host": host, "repeat": repeat})
    return cells


def schedule(mode, schedule_id, harness, model, places, repeats=1, budget=None, only=None,
             pair=False, serve=None, allow_blocked=False, search=None):
    """A matrix spec. places is a list of 'host=llm' strings or (host, occupant) pairs, in deal order."""
    if mode not in ("fair", "sweep"):
        raise ValueError("schedule mode must be fair or sweep")
    if not isinstance(schedule_id, str) or not RUN_ID.match(schedule_id):
        raise ValueError(f"schedule id {schedule_id!r} must be letters, digits, '.', '_' or '-'")
    if harness not in NAMES:
        raise ValueError(f"unknown harness {harness!r}; choose one of {', '.join(NAMES)}")
    if not isinstance(model, str) or not MODEL.match(model):
        raise ValueError(f"invalid model {model!r}")
    if repeats < 1:
        raise ValueError("repeats must be >= 1")
    if budget is not None:
        parse_budget(budget)
    placed = _places(places)
    if any(occupant == "comfy" for occupant in placed.values()) and pair:
        raise ValueError("a pair occupies both GPUs; comfy placement is refused")
    llm = [host for host, occupant in placed.items() if occupant == "llm"]
    comfy_hosts = [host for host, occupant in placed.items() if occupant == "comfy"]
    if pair:
        if serve is None and len(llm) == 1:
            serve = llm[0]
        if serve is None or serve not in llm:
            raise ValueError("--pair needs --serve naming one llm host")
        serve = fleet.check_name(serve, "host")
        llm = [serve]
    elif serve is not None:
        raise ValueError("--serve is only for --pair")
    if mode == "fair":
        if list(placed.values()) != ["llm"] or len(placed) != 1:
            raise ValueError("fair needs exactly one llm host")
    text, comfy = _select(mode, only, allow_blocked)
    if text and not llm:
        raise ValueError("text benchmarks need an llm host")
    if comfy and not comfy_hosts:
        raise ValueError("comfy benchmarks need a comfy host; they do not share an llm host")
    by_host = {}
    if text:
        by_host.update(_deal(text, llm))
    if comfy:
        dealt = _deal(comfy, comfy_hosts)
        for host, ids in dealt.items():
            by_host.setdefault(host, []).extend(ids)
    suffix = ""
    if search:
        from runner import search as searchlib
        suffix = searchlib.suffix(searchlib.parse(search))
    peer = peer_llm_host(placed) if comfy else None
    cells = _cells(schedule_id, harness, model, by_host, repeats, mode == "fair", suffix)
    if not cells:
        raise ValueError("the plan has no benchmarks")
    if peer:
        for cell in cells:
            if placed.get(cell["host"]) == "comfy":
                cell["model_host"] = peer
    spec = {"id": schedule_id, "mode": mode, "places": placed, "pair": bool(pair), "serve": serve,
            "allow_blocked": bool(allow_blocked), "queue": f"queue-{schedule_id}", "cells": cells}
    if budget is not None:
        spec["budget"] = str(budget).strip()
    if search:
        spec["search"] = search
    return spec


def write_spec(spec, runs_dir):
    """Write runs/schedule-<id>.json and create the queue folders. Returns the spec path."""
    runs = Path(runs_dir)
    runs.mkdir(parents=True, exist_ok=True)
    path = runs / f"schedule-{spec['id']}.json"
    path.write_text(json.dumps(spec, indent=2) + "\n")
    queue = resolve_queue(runs, spec)
    for name in ("pending", "claimed", "rejected"):
        (queue / name).mkdir(parents=True, exist_ok=True)
    return path


def resolve_queue(runs_dir, spec):
    raw = spec.get("queue")
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_absolute() else Path(runs_dir) / path


def _search_suffix(spec):
    if not spec.get("search"):
        return ""
    from runner import search as searchlib
    return searchlib.suffix(searchlib.parse(spec.get("search")))


def make_job(spec, benchmark, harness, model, host, occupant, repeat=1):
    """The queue file body. Raises if this cell cannot join this plan."""
    host = fleet.check_name(host, "host")
    if occupant not in ("llm", "comfy"):
        raise ValueError(f"occupant must be llm or comfy, not {occupant!r}")
    places = spec.get("places") or {}
    if places.get(host) != occupant:
        have = places.get(host) or "not in this plan"
        raise ValueError(f"{host} is {have}, not {occupant}")
    need = required_occupant(benchmark, spec.get("allow_blocked", False))
    if occupant != need:
        raise ValueError(f"{benchmark} ({CLASSES.get(benchmark, 'unknown')}) needs a {need} host, not {occupant}")
    if harness not in NAMES:
        raise ValueError(f"unknown harness {harness!r}; choose one of {', '.join(NAMES)}")
    if not isinstance(model, str) or not MODEL.match(model):
        raise ValueError(f"invalid model {model!r}")
    if not isinstance(repeat, int) or isinstance(repeat, bool) or repeat < 1:
        raise ValueError("repeat must be an integer >= 1")
    rid = run_id(spec["id"], benchmark, harness, model, repeat, _search_suffix(spec))
    job = {"run_id": rid, "schedule_id": spec["id"], "benchmark": benchmark, "harness": harness,
           "model": model, "host": host, "repeat": repeat, "occupant": occupant, "class": CLASSES[benchmark]}
    peer = model_host_for(places, host, benchmark)
    if peer:
        job["model_host"] = peer
    return job


def _known_ids(spec, queue):
    found = {cell.get("run_id") for cell in spec.get("cells") or [] if cell.get("run_id")}
    if queue is None:
        return found
    for name in ("pending", "claimed"):
        folder = Path(queue) / name
        if not folder.is_dir():
            continue
        for path in folder.glob("*.json"):
            found.add(path.stem)
    return found


def submit(runs_dir, schedule_id, benchmark, harness, model, host, occupant, repeat=1):
    """Write one pending job for an existing plan. Does not take the GPU lock or start a sandbox."""
    runs = Path(runs_dir)
    path = runs / f"schedule-{schedule_id}.json"
    if not path.is_file():
        raise ValueError(f"no schedule {schedule_id} in {runs}")
    try:
        spec = json.loads(path.read_text())
    except ValueError as error:
        raise ValueError(f"schedule file is not JSON: {error}") from error
    queue = resolve_queue(runs, spec)
    if queue is None:
        raise ValueError(f"schedule {schedule_id} has no queue")
    job = make_job(spec, benchmark, harness, model, host, occupant, repeat)
    if job["run_id"] in _known_ids(spec, queue):
        raise ValueError(f"run id {job['run_id']} is already in this plan")
    for name in ("pending", "claimed", "rejected"):
        (queue / name).mkdir(parents=True, exist_ok=True)
    dest = queue / "pending" / f"{job['run_id']}.json"
    temporary = queue / "pending" / f".{job['run_id']}.json.tmp"
    temporary.write_text(json.dumps(job, indent=2) + "\n")
    os.rename(temporary, dest)
    return dest


def recover_interrupted(queue_dir, runs_dir):
    """Move claimed jobs with no receipt back to pending. A crash mid-cell is retried on the next start."""
    queue = Path(queue_dir)
    claimed, pending = queue / "claimed", queue / "pending"
    if not claimed.is_dir():
        return
    pending.mkdir(parents=True, exist_ok=True)
    for path in list(claimed.glob("*.json")):
        try:
            job = json.loads(path.read_text())
        except (OSError, ValueError):
            _reject(queue, path, "malformed")
            continue
        rid = job.get("run_id") if isinstance(job, dict) else None
        receipt = Path(runs_dir) / str(rid) / "receipt.json" if isinstance(rid, str) else None
        if receipt is not None and receipt.is_file():
            continue
        dest = pending / path.name
        if dest.exists():
            _reject(queue, path, "duplicate of a pending job")
            continue
        os.rename(path, dest)


def pending_hosts(queue_dir):
    hosts = set()
    folder = Path(queue_dir) / "pending"
    if not folder.is_dir():
        return hosts
    for path in folder.glob("*.json"):
        try:
            job = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        host = job.get("host") if isinstance(job, dict) else None
        if isinstance(host, str):
            hosts.add(host)
    return hosts


def pending_names(queue_dir):
    folder = Path(queue_dir) / "pending"
    if not folder.is_dir():
        return []
    return sorted(path.name for path in folder.glob("*.json"))


def _reject(queue, path, reason):
    try:
        data = json.loads(Path(path).read_text())
        if not isinstance(data, dict):
            data = {"value": data}
    except (OSError, ValueError):
        try:
            raw = Path(path).read_text(errors="replace")[:500]
        except OSError:
            raw = ""
        data = {"raw": raw}
    data["reason"] = reason
    rejected = Path(queue) / "rejected"
    rejected.mkdir(parents=True, exist_ok=True)
    dest = rejected / Path(path).name
    dest.write_text(json.dumps(data, indent=2) + "\n")
    try:
        Path(path).unlink()
    except OSError:
        pass
    return dest


def reject_claimed(queue_dir, run_id, reason):
    path = Path(queue_dir) / "claimed" / f"{run_id}.json"
    if path.is_file():
        _reject(queue_dir, path, reason)


def _blank(job):
    cell = {"run_id": job["run_id"], "benchmark": job["benchmark"], "harness": job["harness"],
            "model": job["model"], "host": job["host"], "repeat": job["repeat"], "phase": "queued",
            "elapsed_s": 0, "tokens_in": None, "tokens_out": None, "score": None, "error": None,
            "skipped": False, "resumes": 0, "continued_from": None, "continue_budget": None}
    if isinstance(job.get("model_host"), str):
        cell["model_host"] = job["model_host"]
    return cell


def bind_cells(spec):
    """Runner cells from an explicit list, in that order. Cartesian keys are refused. The list is not reversed."""
    if any(key in spec for key in ("benchmarks", "harnesses", "models")):
        raise ValueError("a schedule cell list cannot be combined with benchmarks, harnesses, or models")
    raw = spec.get("cells")
    if not isinstance(raw, list) or not raw:
        raise ValueError("cells must be a non-empty list")
    if not isinstance(spec.get("id"), str) or not RUN_ID.match(spec["id"]):
        raise ValueError("schedule id must be letters, digits, '.', '_' or '-'")
    suffix = _search_suffix(spec)
    places = spec.get("places") or {}
    allow = bool(spec.get("allow_blocked", False))
    cells, seen = [], set()
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError("each cell must be an object")
        bench, harness, model, host = (entry.get("benchmark"), entry.get("harness"),
                                        entry.get("model"), entry.get("host"))
        repeat = entry.get("repeat", 1)
        if not all(isinstance(value, str) and value for value in (bench, harness, model, host)):
            raise ValueError("each cell needs benchmark, harness, model, and host")
        if not isinstance(repeat, int) or isinstance(repeat, bool) or repeat < 1:
            raise ValueError("cell repeat must be an integer >= 1")
        host = fleet.check_name(host, "host")
        if harness not in NAMES:
            raise ValueError(f"unknown harness {harness!r}; choose one of {', '.join(NAMES)}")
        if not MODEL.match(model):
            raise ValueError(f"invalid model {model!r}")
        if places:
            need = required_occupant(bench, allow)
            if places.get(host) != need:
                have = places.get(host) or "not in this plan"
                raise ValueError(f"{bench} needs a {need} host; {host} is {have}")
        rid = run_id(spec["id"], bench, harness, model, repeat, suffix)
        if entry.get("run_id") not in (None, rid):
            raise ValueError(f"cell run id {entry.get('run_id')!r} does not match {rid}")
        if rid in seen:
            raise ValueError(f"two cells would share the run id {rid}")
        seen.add(rid)
        model_host = model_host_for(places, host, bench) if places else None
        given = entry.get("model_host")
        if given is not None and given != model_host:
            raise ValueError(f"cell model_host {given!r} is not the plan's llm host {model_host!r}")
        cell = _blank({"run_id": rid, "benchmark": bench, "harness": harness, "model": model,
                       "host": host, "repeat": repeat})
        if model_host:
            cell["model_host"] = model_host
        cells.append(cell)
    return cells


# claim_next returns this when the job stays in claimed/ and must not be run (its receipt is already there).
_SKIP = object()


def claim_next(queue_dir, host, runs_dir, known_ids, allow_blocked=False, suffix="", schedule_id=None):
    """Claim the next pending job for this host.

    known_ids is a set this function updates when it accepts or skips a job. The caller serializes claims.
    A job for another host stays pending. A malformed or illegal job moves to rejected/ with a reason.
    A job whose receipt already exists stays in claimed/ and is not returned.
    """
    queue = Path(queue_dir)
    pending = queue / "pending"
    claimed = queue / "claimed"
    if not pending.is_dir():
        return None
    claimed.mkdir(parents=True, exist_ok=True)
    for path in sorted(pending.glob("*.json")):
        dest = claimed / path.name
        try:
            os.rename(path, dest)
        except OSError:
            continue
        try:
            job = json.loads(dest.read_text())
        except (OSError, ValueError):
            _reject(queue, dest, "malformed")
            continue
        if not isinstance(job, dict):
            _reject(queue, dest, "malformed")
            continue
        reason = _job_reason(job, dest, host, known_ids, allow_blocked, suffix, runs_dir, schedule_id)
        if reason == "other-host":
            try:
                os.rename(dest, path)
            except OSError:
                _reject(queue, dest, "could not return a job for another host to pending")
            continue
        if reason is _SKIP:
            continue
        if reason:
            _reject(queue, dest, reason)
            continue
        known_ids.add(job["run_id"])
        return _blank(job)
    return None


def _job_reason(job, path, host, known_ids, allow_blocked, suffix, runs_dir, schedule_id):
    rid = job.get("run_id")
    bench, harness, model = job.get("benchmark"), job.get("harness"), job.get("model")
    repeat, job_host = job.get("repeat"), job.get("host")
    if not all(isinstance(value, str) and value for value in (rid, bench, harness, model, job_host)):
        return "malformed"
    if not isinstance(repeat, int) or isinstance(repeat, bool) or repeat < 1:
        return "malformed"
    if path.stem != rid:
        return "file name does not match run_id"
    if job_host != host:
        return "other-host"
    if rid in known_ids:
        return "duplicate run id"
    if bench not in CLASSES:
        return f"unknown benchmark {bench}"
    try:
        need = required_occupant(bench, allow_blocked)
    except ValueError as error:
        return str(error)
    if job.get("occupant") != need:
        return f"{bench} needs a {need} host"
    if harness not in NAMES:
        return f"unknown harness {harness}"
    if not MODEL.match(model):
        return "invalid model"
    peer = job.get("model_host")
    if peer is not None:
        if job.get("occupant") != "comfy":
            return "model_host is only for a comfy host"
        try:
            fleet.check_name(peer, "host")
        except ValueError:
            return "invalid model host"
    plan_id = schedule_id if isinstance(schedule_id, str) else job.get("schedule_id")
    if not isinstance(plan_id, str) or not plan_id:
        return "malformed"
    try:
        expect = run_id(plan_id, bench, harness, model, repeat, suffix)
    except ValueError as error:
        return str(error)
    if expect != rid:
        return "run id does not match the cell"
    receipt = Path(runs_dir) / rid / "receipt.json"
    if receipt.is_file():
        known_ids.add(rid)
        return _SKIP
    return None
