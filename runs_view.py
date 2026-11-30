"""Read-only views of benchmark runs for the lab: run list and state, the transcript since an offset, the workspace.

The runner writes runs/<run-id>/state.json (about once a second), transcript.jsonl, receipt.json and
runs/matrix-<id>.json (contract in runner/state.py). Runs can live in more than one folder (a clean worktree runs
pilots), so the lab reads a list of run folders: configure() sets it, default_dirs() is the fallback. Nothing here
writes anything. Run ids and paths are validated before any file is opened; symlinked run folders are skipped.

A live run's workspace is read on its host over the shared SSH connection by probe_workspace.py (no symlinks
followed, size-capped). A finished run's workspace is read from its workspace.tar.gz by exact member name, without
extracting anything.
"""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shlex
import stat
import tarfile
import threading
import time

import fleet
import transcript_view

ROOT = Path(__file__).resolve().parent
RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,150}$")
HOSTJOB_RE = re.compile(r"^hostjob-([a-z0-9][a-z0-9.-]{0,40}?)--([A-Za-z0-9._-]{1,90})$")
TERMINAL = ("done", "failed", "aborted")


def _ts_num(value):
    """Coerce a Unix timestamp (int/float) or ISO-8601 string into a float epoch, else 0.0."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str) and value.strip():
        try:
            return float(value)
        except ValueError:
            try:
                return datetime.fromisoformat(value.strip().replace("Z", "+00:00")).timestamp()
            except ValueError:
                return 0.0
    return 0.0
STALE_S = 30           # a non-terminal state.json older than this has no runner writing it any more
JSON_MAX = 256 * 1024  # state.json and receipt.json are small; refuse anything larger
CHUNK = 256 * 1024     # transcript bytes per request
LINE_MAX = 8 * 2**20   # one transcript line is parsed up to this size; longer lines are shown cut
TAIL = 256 * 1024      # a first look at a big transcript starts this far from the end
FILE_MAX = 256 * 1024
TAR_MAX = 512 * 2**20
WORKSPACE_PROBE = (ROOT / "probe_workspace.py").read_text()
_dirs = []
_cache, _cache_lock = {}, threading.Lock()
_host_jobs, _host_jobs_lock = {}, threading.Lock()
HOSTJOB_RETAIN_S = 600
COMFY_ERROR_RE = re.compile(r"\b(ERROR|Traceback|Exception|RuntimeError|HIP error|out of memory)\b", re.I)
COMFY_STEP_RE = re.compile(r"(got prompt|Prompt executed|100%\||Starting server|To see the GUI|loaded completely|=== )")
COMFY_TQDM_RE = re.compile(r"\d{1,3}%\|[^|]*\|\s*\d+/\d+")


def parse_hostjob(run_id):
    """Return (host, slug) if run_id is a synthetic host-side GPU/ComfyUI job id, else None."""
    if not isinstance(run_id, str):
        return None
    m = HOSTJOB_RE.fullmatch(run_id)
    if not m:
        return None
    return m.group(1), m.group(2)


def _slugify_job(raw, fallback):
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", str(raw or "")).strip(".-")
    return (cleaned or fallback)[:80]


def _comfy_log_event(line):
    if COMFY_ERROR_RE.search(line):
        return {"k": "error", "text": line}
    if COMFY_STEP_RE.search(line):
        return {"k": "step", "text": line}
    if COMFY_TQDM_RE.search(line):
        return {"k": "status", "text": line}
    return {"k": "raw", "text": line}


def sync_host_jobs(live_hosts, existing_runs=None):
    """Synthesize live read-only run entries for active host ComfyUI, GPU locks, and untracked sandboxes.
    Allows multiple concurrent jobs on the same host (only suppresses duplicates already owned by a live real run)."""
    now = time.time()
    real_live = [r for r in (existing_runs or []) if r.get("status") == "live" and not r.get("synthetic")]
    real_live_ids = {r["run_id"] for r in real_live}
    active = {}
    for host, view in (live_hosts or {}).items():
        if not isinstance(view, dict) or not view.get("online"):
            continue
        host_real = [r for r in real_live if r.get("host") == host]
        has_real_comfy = any(str(r.get("benchmark") or "").startswith("comfyui-") for r in host_real)
        gpu_lock = view.get("gpu_lock") if isinstance(view.get("gpu_lock"), dict) else {}
        comfyui = view.get("comfyui") if isinstance(view.get("comfyui"), dict) else None
        sandboxes = view.get("sandboxes") if isinstance(view.get("sandboxes"), list) else []
        lock_held = bool(gpu_lock.get("held"))
        comfy_up = bool(comfyui and comfyui.get("up"))
        lock_run_id = str(gpu_lock.get("run_id") or "").strip() if lock_held else ""
        lock_owned_by_real = bool(lock_run_id and lock_run_id in real_live_ids)
        lock_claimed_by_comfy = False

        # 1. Active ComfyUI server (shown even alongside non-ComfyUI benchmarks on the same host)
        if comfy_up and not has_real_comfy:
            attach_lock = lock_held and not lock_owned_by_real
            slug = _slugify_job(lock_run_id if attach_lock else "", "comfyui")
            rid = f"hostjob-{host}--{slug}"
            if HOSTJOB_RE.fullmatch(rid):
                lock_claimed_by_comfy = attach_lock
                started = gpu_lock.get("started") if attach_lock else None
                if not isinstance(started, (int, float)) or started <= 0:
                    started = comfyui.get("log_mtime") if isinstance(comfyui.get("log_mtime"), (int, float)) else now
                elapsed_s = max(0.0, round(now - float(started), 1))
                tree = comfyui.get("tree") or "default"
                harness = (gpu_lock.get("owner") if attach_lock else None) or "comfyui"
                active[rid] = {
                    "run_id": rid, "status": "live", "synthetic": True, "kind": "comfyui",
                    "host": host, "benchmark": "comfyui-work",
                    "title": f"ComfyUI · {lock_run_id if attach_lock and lock_run_id else tree}",
                    "harness": harness, "model": f"ComfyUI ({tree})", "preset": None,
                    "phase": "comfyui", "started": float(started), "elapsed_s": elapsed_s, "wall_s": elapsed_s,
                    "budget_s": None, "updated": now,
                    "last_line": comfyui.get("last_line") or comfyui.get("fixture_line") or f"ComfyUI ready on :8188 ({tree})",
                    "transcript_bytes": comfyui.get("log_bytes"),
                    "comfyui": comfyui, "gpu_lock": gpu_lock if attach_lock else None,
                    "folder": "host-live",
                    "artifacts_meta": {"has_tar": False, "launch_kinds": [], "media": []},
                    "postmortem": None,
                }

        # 2. Active GPU lock held by an external job not matched by a real run or ComfyUI
        if lock_held and not lock_owned_by_real and not lock_claimed_by_comfy:
            owner = gpu_lock.get("owner") or "external"
            slug = _slugify_job(lock_run_id, owner)
            rid = f"hostjob-{host}--{slug}"
            if HOSTJOB_RE.fullmatch(rid) and rid not in active:
                started = gpu_lock.get("started")
                if not isinstance(started, (int, float)) or started <= 0:
                    started = now
                elapsed_s = max(0.0, round(now - float(started), 1))
                active[rid] = {
                    "run_id": rid, "status": "live", "synthetic": True, "kind": "gpu-lock",
                    "host": host, "benchmark": "host-gpu-job",
                    "title": lock_run_id or "Host GPU workload",
                    "harness": owner, "model": f"Host GPU ({owner})", "preset": None,
                    "phase": "gpu-job", "started": float(started), "elapsed_s": elapsed_s, "wall_s": elapsed_s,
                    "budget_s": None, "updated": now,
                    "last_line": f"GPU lock held by {owner}",
                    "transcript_bytes": None, "comfyui": None, "gpu_lock": gpu_lock,
                    "folder": "host-live",
                    "artifacts_meta": {"has_tar": False, "launch_kinds": [], "media": []},
                    "postmortem": None,
                }

        # 3. Running bench-sandbox containers not matched by a local state.json run (e.g. another worktree/session)
        for sb in sandboxes:
            if not isinstance(sb, dict):
                continue
            cname = str(sb.get("name") or "").strip()
            if not cname:
                continue
            if any(rid in cname or cname in rid for rid in real_live_ids):
                continue
            slug = _slugify_job("sandbox-" + cname, "sandbox")
            rid = f"hostjob-{host}--{slug}"
            if HOSTJOB_RE.fullmatch(rid) and rid not in active:
                active[rid] = {
                    "run_id": rid, "status": "live", "synthetic": True, "kind": "sandbox",
                    "host": host, "benchmark": "host-sandbox",
                    "title": cname,
                    "harness": "podman", "model": sb.get("image") or "bench-sandbox", "preset": None,
                    "phase": "sandbox", "started": now, "elapsed_s": 0.0, "wall_s": 0.0,
                    "budget_s": None, "updated": now,
                    "last_line": f"Container {cname} ({sb.get('status') or 'running'})",
                    "transcript_bytes": None, "comfyui": None, "gpu_lock": None,
                    "folder": "host-live",
                    "artifacts_meta": {"has_tar": False, "launch_kinds": [], "media": []},
                    "postmortem": None,
                }
    with _host_jobs_lock:
        for rid, item in list(_host_jobs.items()):
            if rid not in active:
                if item.get("status") == "live":
                    item = {**item, "status": "done", "phase": "done", "updated": now, "ended_at": now}
                    _host_jobs[rid] = item
                if now - _ts_num(item.get("ended_at") or item.get("updated")) > HOSTJOB_RETAIN_S:
                    del _host_jobs[rid]
        for rid, item in active.items():
            _host_jobs[rid] = item
    return sorted(active.values(), key=lambda r: (r["host"], r["run_id"]))


def active_host_jobs(existing_runs=None):
    """Currently live synthetic host jobs (excluding duplicates owned by a live local state.json run)."""
    real_live = [r for r in (existing_runs or []) if r.get("status") == "live" and not r.get("synthetic")]
    real_live_ids = {r["run_id"] for r in real_live}
    comfy_hosts = {r["host"] for r in real_live if str(r.get("benchmark") or "").startswith("comfyui-") and r.get("host")}
    with _host_jobs_lock:
        items = []
        for v in _host_jobs.values():
            if v.get("status") != "live":
                continue
            if v.get("kind") == "comfyui" and v.get("host") in comfy_hosts:
                continue
            lock_rid = (v.get("gpu_lock") or {}).get("run_id")
            if lock_rid and lock_rid in real_live_ids:
                continue
            items.append(dict(v))
    return sorted(items, key=lambda r: (r["host"], r["run_id"]))


def default_dirs():
    """<repo>/runs and the run-clean worktree's runs; from inside any linked git worktree, the main checkout's as well."""
    roots = [ROOT]
    if ROOT.parent.name == "worktrees" and ROOT.parent.parent.name == ".claude":
        roots.append(ROOT.parents[2])
    git_file = ROOT / ".git"
    if git_file.is_file():
        try:
            text = git_file.read_text().strip()
            if text.startswith("gitdir:"):
                gdir = Path(text.split(":", 1)[1].strip())
                if not gdir.is_absolute():
                    gdir = (ROOT / gdir).resolve()
                if gdir.parent.name == "worktrees" and gdir.parent.parent.name == ".git":
                    main_root = gdir.parent.parent.parent
                    if main_root not in roots:
                        roots.append(main_root)
        except OSError:
            pass
    found = []
    try:
        import bench_store
        canon_runs = bench_store.DATA_DIR / "runs"
        if canon_runs.is_dir():
            found.append(canon_runs)
    except Exception:
        pass
    for root in roots:
        for path in (root / "runs", root / ".claude" / "worktrees" / "run-clean" / "runs"):
            if path not in found:
                found.append(path)
    return found


def configure(dirs=None):
    global _dirs
    _dirs = [Path(d).expanduser().resolve() for d in dirs] if dirs else default_dirs()
    return _dirs


def run_dirs():
    return _dirs or configure()


def check_run_id(run_id):
    if not isinstance(run_id, str) or not RUN_ID.match(run_id) or run_id.startswith("matrix-"):
        raise ValueError("Invalid run id.")
    return run_id


def read_json(path, limit=JSON_MAX):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        data = os.read(fd, limit + 1)
    finally:
        os.close(fd)
    if len(data) > limit:
        return None
    try:
        value = json.loads(data)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _candidates():
    for base in run_dirs():
        try:
            items = list(os.scandir(base))
        except OSError:
            continue
        for item in items:
            if item.is_dir(follow_symlinks=False) and RUN_ID.match(item.name) and not item.name.startswith("matrix-"):
                yield base, Path(item.path)


def find_run(run_id):
    """The run folder with this id; when two run folders hold it, the one updated last."""
    check_run_id(run_id)
    best, best_t = None, -1
    for base in run_dirs():
        path = base / run_id
        if path.is_symlink() or not path.is_dir():
            continue
        state = read_json(path / "state.json") or {}
        t = _ts_num(state.get("updated"))
        if t > best_t:
            best, best_t = path, t
    if best is None:
        raise ValueError("No such run.")
    return best


def liveness(state, now=None):
    now = time.time() if now is None else now
    phase = state.get("phase")
    if phase in TERMINAL:
        return phase
    updated = _ts_num(state.get("updated"))
    return "live" if updated > 0 and now - updated < STALE_S else "stale"


ENGINE_KEYS = ("name", "commit", "backend")  # never the executable path


def score_summary_from(score):
    """Extract {scripted, of, file} from a score.json dict (handles scripted_total_of_N and scripted_total/scripted_max)."""
    if not isinstance(score, dict):
        return None
    key = next((k for k in score if k.startswith("scripted_total_of_")), None)
    if key is not None:
        try:
            return {"scripted": score[key], "of": int(key.rsplit("_", 1)[1]), "file": "score.json"}
        except (TypeError, ValueError):
            pass
    if isinstance(score.get("scripted_total"), (int, float)) and isinstance(score.get("scripted_max"), (int, float)):
        return {"scripted": score["scripted_total"], "of": score["scripted_max"], "file": "score.json"}
    return None


def receipt_summary(receipt, raw_score=None):
    """The receipt fields the page shows. Missing fields stay missing; falls back to raw_score when score_summary is null."""
    if not receipt:
        return None
    out = {key: receipt.get(key) for key in ("error", "exit_status", "timed_out", "podman_exit", "killed_by_runner", "score_summary", "wall_s", "harness_s")
           if key in receipt}
    cur_ss = out.get("score_summary")
    if (not isinstance(cur_ss, dict) or cur_ss.get("scripted") is None) and raw_score:
        derived = score_summary_from(raw_score)
        if derived:
            out["score_summary"] = derived
    if isinstance(receipt.get("timing"), dict):
        out["timing"] = receipt["timing"]
    if isinstance(receipt.get("tokens"), dict):
        out["tokens"] = {k: receipt["tokens"].get(k) for k in ("in", "out", "cost_usd", "source")}
    if isinstance(receipt.get("harness"), dict):
        out["harness"] = {k: receipt["harness"].get(k) for k in ("name", "version")}
    if isinstance(receipt.get("prompt"), dict):
        pv = receipt["prompt"].get("version")
        out["prompt_version"] = int(pv) if isinstance(pv, int) and pv > 0 else 1
    model = receipt.get("model") if isinstance(receipt.get("model"), dict) else {}
    engine = model.get("engine") if isinstance(model.get("engine"), dict) else None
    out["engine"] = {k: engine.get(k) for k in ENGINE_KEYS} if engine else None
    if "resumes" in receipt:
        out["resumes"] = receipt["resumes"]
    elif isinstance((receipt.get("timing") or {}).get("resumes"), list):
        out["resumes"] = receipt["timing"]["resumes"]
    if "continued_from" in receipt:
        out["continued_from"] = receipt["continued_from"]
    return out


STATE_KEYS = ("run_id", "benchmark", "harness", "model", "host", "phase", "phase_started", "started", "budget_s",
              "elapsed_s", "wall_s", "phase_s", "complete_s", "tokens_in", "tokens_out", "last_line", "score", "error",
              "reason", "updated", "resumes", "resume_reason", "continued_from")


def score_checks_summary(path):
    """Compact check breakdown from score.json for leaderboard rows; None if no score.json."""
    data = read_json(path / "score.json")
    if not data or not isinstance(data.get("checks"), dict):
        return None
    checks = data["checks"]
    build = checks.get("build") if isinstance(checks.get("build"), dict) else {}
    inputs = checks.get("inputs") if isinstance(checks.get("inputs"), dict) else {}
    items = []
    passed = 0
    for name, info in inputs.items():
        if not isinstance(info, dict):
            continue
        ok = bool(info.get("trajectory_ok")) and not info.get("error") and not (info.get("rule_errors") or [])
        if ok:
            passed += 1
        items.append({"name": str(name)[:40], "ok": ok,
                      "detail": str(info.get("physics") or info.get("error") or ("pass" if ok else "fail"))[:90]})
    points = []
    for label, got in (data.get("points") or {}).items():
        m = re.fullmatch(r"\s*(.+?)\s*\((\d+(?:\.\d+)?)\)\s*", str(label))
        if m and isinstance(got, (int, float)):
            points.append({"name": m.group(1).replace("_", " ")[:40], "got": got, "max": float(m.group(2))})
    manual = [{"name": str(k).replace("_", " ")[:40], "max": v} for k, v in (data.get("manual") or {}).items()
              if isinstance(v, (int, float))]
    look = [{"key": str(k)[:60], "name": str(k).replace("_", " ")[:40], "max": v}
            for k, v in (data.get("look") if isinstance(data.get("look"), dict) else {}).items()
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0]
    extra = {"look": look[:4]} if look else {}   # unscored ratings: never points, never in a total
    return {
        "build_pass": build.get("pass") if "pass" in build else None,
        "inputs_pass": passed,
        "inputs_total": len(items),
        "inputs": items[:12],
        "points": points[:16],
        "manual": manual[:8],
        "rubric": rubric_line(data.get("benchmark")),
    } | extra


_rubrics = {}


def rubric_line(benchmark):
    """The benchmark prompt's own scoring sentence ("Score ... (45), ..."), read from suite.json's prompt file."""
    if not isinstance(benchmark, str) or not benchmark:
        return None
    if benchmark not in _rubrics:
        line = None
        try:
            root = Path(__file__).resolve().parent
            entry = next((b for b in json.loads((root / "suite.json").read_text())["benchmarks"] if b["id"] == benchmark), None)
            if entry:
                for text in (root / entry["prompt"]).read_text().splitlines():
                    if re.match(r"(Score|Scoring|Rubric)\b", text.strip()):
                        line = text.strip()[:600]
                        break
        except (OSError, ValueError, KeyError):
            line = None
        _rubrics[benchmark] = line
    return _rubrics[benchmark]


def _verify_seal(path):
    """Verify SEALED.sha256 if present (Luke-coding / sealed benchmark contract). Returns True, False, or None."""
    import hashlib
    seal = path / "SEALED.sha256"
    if not seal.is_file() or seal.is_symlink():
        return None
    try:
        lines = [l.strip() for l in seal.read_text(errors="replace").splitlines() if l.strip()]
    except OSError:
        return False
    if not lines:
        return False
    for line in lines[:80]:
        parts = line.split(None, 1)
        if len(parts) != 2:
            return False
        digest, rel = parts[0].lower(), parts[1].lstrip("*")
        if "/" in rel or rel in ("", ".", ".."):
            try:
                rel = check_path(rel)
            except ValueError:
                return False
        target = path / rel
        if not target.is_file() or target.is_symlink():
            return False
        try:
            if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                return False
        except OSError:
            return False
    return True


def recorded_prompt_version(state, path):
    """The prompt version a run recorded (receipt.prompt.version, else state.prompt_version), or None when neither
    says. Unlike receipt_summary's field, a missing version is not guessed: older runs simply have none."""
    receipt = read_json(path / "receipt.json") or {}
    prompt = receipt.get("prompt") if isinstance(receipt, dict) and isinstance(receipt.get("prompt"), dict) else {}
    for value in (prompt.get("version"), (state or {}).get("prompt_version")):
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    return None


def summary(path, titles=None, now=None):
    state = read_json(path / "state.json")
    if state is None:
        return None
    out = {key: state.get(key) for key in STATE_KEYS if key in state}
    out["run_id"] = path.name
    out["prompt_version"] = recorded_prompt_version(state, path)
    out["status"] = liveness(state, now)
    out["title"] = (titles or {}).get(state.get("benchmark")) or state.get("benchmark")
    model = str(state.get("model") or "")
    out["preset"] = model[6:] if model.startswith("local/") else None
    out["folder"] = "run-clean worktree" if "run-clean" in path.parts else "runs"
    try:
        out["transcript_bytes"] = (path / "transcript.jsonl").stat().st_size
    except OSError:
        out["transcript_bytes"] = None
    if out["status"] in TERMINAL:
        raw_receipt = read_json(path / "receipt.json")
        raw_score = read_json(path / "score.json")
        out["receipt"] = receipt_summary(raw_receipt, raw_score=raw_score)
        cur_sc = out.get("score")
        if (not isinstance(cur_sc, dict) or cur_sc.get("scripted") is None) and raw_score:
            derived = score_summary_from(raw_score)
            if derived:
                out["score"] = derived
        perf = read_json(path / "perf-mac.json") or {}   # unscored frame times from a Mac autoplay (artifact_preview)
        out["perf_mac"] = (perf.get("sessions") or [None])[-1] if isinstance(perf, dict) else None
        sc = score_checks_summary(path)
        if sc:
            out["score_checks"] = sc
            if sc.get("manual"):
                import judging  # lazy: judging imports runs_view
                import judging_ai
                items = judging._judged_items(path, out.get("benchmark"))  # look items come back under "look"
                out["blind"] = {"human": judging.run_result(out["run_id"]),
                                "ai": judging_ai.run_result(out["run_id"], items)}
        sealed = _verify_seal(path)
        if sealed is not None:
            out["sealed"] = sealed
    else:
        raw_receipt = None
        raw_score = None
    try:
        import artifact_preview
        out["artifacts_meta"] = artifact_preview.inspect_workspace(path)
    except Exception:
        out["artifacts_meta"] = {"has_tar": False, "launch_kinds": [], "media": []}
    try:
        import postmortem
        out["postmortem"] = postmortem.diagnose_run(path, out["status"], state=state, receipt=raw_receipt, score=raw_score)
    except Exception:
        out["postmortem"] = None
    return out


def list_runs(titles=None, limit=60):
    now = time.time()
    seen = {}
    for _, path in _candidates():
        item = summary(path, titles, now)
        if item is None:
            continue
        old = seen.get(item["run_id"])
        if old is None or _ts_num(item.get("updated")) > _ts_num(old.get("updated")):
            seen[item["run_id"]] = item
    runs = sorted(seen.values(), key=lambda r: (r["status"] != "live", -_ts_num(r.get("updated"))))
    return runs[:limit]


def run_detail(run_id, titles=None):
    if parse_hostjob(run_id):
        with _host_jobs_lock:
            item = _host_jobs.get(run_id)
        if item is not None:
            return dict(item)
        raise ValueError("No such active host job.")
    path = find_run(run_id)
    item = summary(path, titles)
    if item is None:
        raise ValueError("No such run.")
    item["receipt"] = receipt_summary(read_json(path / "receipt.json"), raw_score=read_json(path / "score.json"))
    return item


def transcript(run_id, offset=None, hosts=None):
    """Events from transcript.jsonl starting at a byte offset (None: the last TAIL bytes). Only whole lines are read;
    a line still being written waits for the next call. Returns the offset to ask for next."""
    hj = parse_hostjob(run_id)
    if hj:
        host, _ = hj
        fleet.check_name(host, "host")
        if hosts is not None and host not in hosts:
            raise ValueError("This run's host is not one of the lab's hosts.")
        args = ["comfy-log"] + ([str(offset)] if offset is not None else [])
        found = _remote(host, args)
        if "error" in found:
            raise ValueError(found["error"])
        events = []
        if offset is None:
            for fline in found.get("fixture_lines") or []:
                events.append({"k": "step", "text": f"[fixtures] {fline}"})
        for raw_line in found.get("lines") or []:
            events.append(_comfy_log_event(raw_line))
        return {
            "start": found.get("start", 0), "next": found.get("next", 0), "size": found.get("size", 0),
            "events": events, "reset": bool(found.get("reset")), "behind": found.get("behind", 0),
            "missing": bool(found.get("missing")), "log_rel": found.get("log_rel"),
        }
    path = find_run(run_id) / "transcript.jsonl"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return {"start": 0, "next": 0, "size": 0, "events": [], "reset": False, "missing": True}
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Transcript is not a regular file.")
        size = os.fstat(fd).st_size
        reset = offset is not None and offset > size  # replaced or truncated: start again
        start = max(0, size - TAIL) if offset is None or reset else offset
        if start and (offset is None or reset):
            os.lseek(fd, start - 1, os.SEEK_SET)
            before = os.read(fd, CHUNK)
            newline = before.find(b"\n")
            start = start + newline if newline >= 0 else size
        os.lseek(fd, start, os.SEEK_SET)
        data = os.read(fd, CHUNK)
        lines, nxt = [], start
        cut = data.rfind(b"\n")
        if cut >= 0:
            lines = data[:cut].split(b"\n")
            nxt = start + cut + 1
        elif len(data) == CHUNK:  # one line longer than a chunk: read on to its end, up to LINE_MAX
            buf = data
            while b"\n" not in buf[-CHUNK:] and len(buf) < LINE_MAX:
                more = os.read(fd, CHUNK)
                if not more:
                    break
                buf += more
            end = buf.find(b"\n")
            if end >= 0:
                lines, nxt = [buf[:end]], start + end + 1
            elif len(buf) >= LINE_MAX:
                while True:  # skip the rest of this line; show what fits
                    more = os.read(fd, CHUNK)
                    if not more:
                        break
                    at = more.find(b"\n")
                    if at >= 0:
                        nxt = os.lseek(fd, 0, os.SEEK_CUR) - len(more) + at + 1
                        lines = [buf[:transcript_view.TEXT_MAX]]
                        break
    finally:
        os.close(fd)
    events = []
    for raw in lines:
        events.extend(transcript_view.normalize(raw.decode("utf-8", "replace")))
    return {"start": start, "next": nxt, "size": size, "events": events, "reset": reset, "behind": max(0, size - nxt)}


def model_stream(run_id, hosts, offset=None):
    """Read live token deltas from model_stream.jsonl (local file if collected, else remote on host via probe_workspace)."""
    if parse_hostjob(run_id):
        return {"start": 0, "next": 0, "size": 0, "events": [], "reset": False, "missing": True, "behind": 0, "source": "none"}
    path = find_run(run_id)
    local_file = path / "model_stream.jsonl"
    if local_file.is_file() and not local_file.is_symlink():
        try:
            fd = os.open(local_file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            return {"start": 0, "next": 0, "size": 0, "events": [], "reset": False, "missing": True, "behind": 0, "source": "local"}
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError("Model stream is not a regular file.")
            size = os.fstat(fd).st_size
            reset = offset is not None and offset > size
            start = max(0, size - 65536) if offset is None or reset else offset
            if start and (offset is None or reset):
                os.lseek(fd, start - 1, os.SEEK_SET)
                before = os.read(fd, 131072)
                nl = before.find(b"\n")
                start = start + nl if nl >= 0 else size
            os.lseek(fd, start, os.SEEK_SET)
            data = os.read(fd, 131072)
            raw_lines, nxt = [], start
            cut = data.rfind(b"\n")
            if cut >= 0:
                raw_lines = [r.decode("utf-8", "replace") for r in data[:cut].split(b"\n") if r]
                nxt = start + cut + 1
        finally:
            os.close(fd)
        events = [ev for r in raw_lines if (ev := transcript_view.normalize_stream_line(r))]
        return {"start": start, "next": nxt, "size": size, "events": events, "reset": reset,
                "missing": False, "behind": max(0, size - nxt), "source": "local"}
    state = read_json(path / "state.json") or {}
    status = liveness(state)
    model = str(state.get("model") or "")
    if status in ("live", "stale") and model.startswith("local/") and state.get("phase") == "harness":
        host = _host_of(state, hosts)
        args = ["stream", run_id] + ([str(offset)] if offset is not None else [])
        found = _remote(host, args)
        if "error" in found:
            return {"start": 0, "next": offset or 0, "size": 0, "events": [], "reset": False,
                    "missing": True, "behind": 0, "source": "host", "error": found["error"]}
        events = [ev for r in found.get("lines") or [] if (ev := transcript_view.normalize_stream_line(r))]
        return {"start": found.get("start", 0), "next": found.get("next", 0), "size": found.get("size", 0),
                "events": events, "reset": bool(found.get("reset")), "missing": bool(found.get("missing")),
                "behind": found.get("behind", 0), "source": "host"}
    return {"start": 0, "next": 0, "size": 0, "events": [], "reset": False, "missing": True, "behind": 0, "source": "none"}


def export_transcript_text(run_id, hosts):
    """Assemble the complete plain-text transcript: ALL of transcript.jsonl (from byte 0) PLUS ALL of model_stream.jsonl
    (local or live on host from byte 0), so Download is never truncated to the 256 KiB tail or missing in-flight tokens."""
    hj = parse_hostjob(run_id)
    if hj:
        host, slug = hj
        lines = [f"# Host Job: {run_id}", f"# Host: {host} · Job: {slug}", ""]
        off = 0
        for _ in range(32):
            part = transcript(run_id, offset=off, hosts=hosts)
            if part.get("missing"):
                break
            for ev in part.get("events") or []:
                lines.append(str(ev.get("text") or ""))
            nxt = part.get("next", off)
            if not part.get("behind") or nxt <= off:
                break
            off = nxt
        return "\n".join(lines).rstrip() + "\n"
    path = find_run(run_id)
    state = read_json(path / "state.json") or {}
    status = liveness(state)
    lines = [
        f"# Run: {run_id}",
        f"# Benchmark: {state.get('benchmark') or '—'} · Model: {state.get('model') or '—'} · Host: {state.get('host') or '—'} · Harness: {state.get('harness') or '—'}",
        f"# Status: {status} ({state.get('phase') or '—'}) · Elapsed: {state.get('elapsed_s') or 0:.1f}s",
        "",
    ]

    # 1. Read complete transcript.jsonl from byte 0 (up to 32 MiB)
    tpath = path / "transcript.jsonl"
    if tpath.is_file() and not tpath.is_symlink():
        try:
            with open(tpath, "rb") as fh:
                raw_data = fh.read(32 * 1024 * 1024)
            for raw in raw_data.splitlines():
                if not raw:
                    continue
                for ev in transcript_view.normalize(raw.decode("utf-8", "replace")):
                    k = ev.get("k") or "raw"
                    if k == "delta":
                        continue
                    if k == "thinking":
                        lines.append(f"[Thinking]\n{ev.get('text') or ''}\n")
                    elif k == "text":
                        lines.append(f"[Agent]\n{ev.get('text') or ''}\n")
                    elif k == "tool":
                        lines.append(f"[Tool: {ev.get('name') or 'tool'} {ev.get('summary') or ''}]\n{ev.get('args') or ''}")
                        if ev.get("output") is not None:
                            lines.append(f"[Tool Output]\n{ev.get('output')}")
                        lines.append("")
                    elif k == "result":
                        lines.append(f"[Result ({ev.get('status') or 'ok'})]\n{ev.get('text') or ''}\n")
                    elif k == "error":
                        lines.append(f"[Error]\n{ev.get('text') or ''}\n")
                    else:
                        lines.append(str(ev.get("text") or ""))
        except OSError:
            pass

    # 2. Read complete model_stream.jsonl from byte 0 (local or live on host, up to 20 MiB)
    stream_events = []
    local_stream = path / "model_stream.jsonl"
    if local_stream.is_file() and not local_stream.is_symlink():
        try:
            with open(local_stream, "rb") as fh:
                raw_s = fh.read(20 * 1024 * 1024)
            for raw in raw_s.splitlines():
                if raw:
                    ev = transcript_view.normalize_stream_line(raw.decode("utf-8", "replace"))
                    if ev:
                        stream_events.append(ev)
        except OSError:
            pass
    else:
        off = 0
        for _ in range(160):  # up to ~20 MiB in 128 KiB chunks
            part = model_stream(run_id, hosts, offset=off)
            if part.get("missing") or part.get("error"):
                break
            stream_events.extend(part.get("events") or [])
            nxt = part.get("next", off)
            if not part.get("behind") or nxt <= off:
                break
            off = nxt

    if stream_events:
        # Group deltas by request id in arrival order
        by_req = []
        cur = None
        for ev in stream_events:
            rid = ev.get("req")
            if cur is None or (rid is not None and cur["req"] != rid):
                cur = {"req": rid, "think": [], "text": [], "tools": [], "done": None}
                by_req.append(cur)
            ch = ev.get("channel")
            if ch == "think":
                cur["think"].append(ev.get("text") or "")
            elif ch == "text":
                cur["text"].append(ev.get("text") or "")
            elif ch == "tool_start":
                cur["tools"].append({"name": ev.get("tool") or "tool", "chunks": []})
            elif ch == "tool":
                if not cur["tools"]:
                    cur["tools"].append({"name": ev.get("tool") or "tool", "chunks": []})
                cur["tools"][-1]["chunks"].append(ev.get("text") or "")
            elif ch == "done":
                cur["done"] = ev
        lines.append("\n=== Live / Raw Model Stream ===\n")
        for idx, req in enumerate(by_req, 1):
            tag = f"req {req['req']}" if req["req"] is not None else f"turn {idx}"
            if req["think"]:
                lines.append(f"[Thinking ({tag})]\n{''.join(req['think'])}\n")
            if req["text"]:
                lines.append(f"[Assistant ({tag})]\n{''.join(req['text'])}\n")
            for tl in req["tools"]:
                lines.append(f"[Tool Call: {tl['name']} ({tag})]\n{''.join(tl['chunks'])}\n")
            if req["done"]:
                d = req["done"]
                lines.append(f"[Turn finished: reason={d.get('reason') or '?'} · {d.get('predicted_n') or '?'} tok · {d.get('predicted_per_second') or '?'} tok/s]\n")

    return "\n".join(lines).rstrip() + "\n"


def check_path(rel):
    if not isinstance(rel, str) or not rel or len(rel) > 1024 or rel.startswith("/"):
        raise ValueError("Invalid path.")
    parts = rel.split("/")
    if any(p in ("", ".", "..") or any(ord(c) < 32 or ord(c) == 127 for c in p) for p in parts):
        raise ValueError("Invalid path.")
    return rel


def _cached(key, ttl, compute):
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    value = compute()
    with _cache_lock:
        _cache[key] = (now, value)
        for old in [k for k, v in _cache.items() if now - v[0] > 120]:
            del _cache[old]
    return value


def _host_of(state, hosts):
    host = state.get("host")
    if not isinstance(host, str) or host not in hosts:
        raise ValueError("This run's host is not one of the lab's hosts.")
    return fleet.check_name(host, "host")


def _remote(host, args):
    command = "python3 - " + " ".join(shlex.quote(a) for a in args)
    return json.loads(fleet.ssh(host, command, stdin=WORKSPACE_PROBE, timeout=12))


def _tar_path(path, receipt):
    name = (receipt or {}).get("workspace_tar")
    if name is None:
        name = "workspace.tar.gz"
    if name != "workspace.tar.gz":
        return None
    tar = path / name
    try:
        info = os.lstat(tar)
    except OSError:
        return None
    return tar if stat.S_ISREG(info.st_mode) and info.st_size <= TAR_MAX else None


def _tar_list(tar):
    entries = []
    with tarfile.open(tar, "r:gz") as archive:
        for member in archive:
            name = member.name[2:] if member.name.startswith("./") else member.name
            if not name or name == ".":
                continue
            kind = "dir" if member.isdir() else "file" if member.isreg() else "link" if member.issym() or member.islnk() else "other"
            entries.append({"path": name.rstrip("/"), "type": kind, "size": member.size, "mtime": int(member.mtime)})
            if len(entries) >= 3000:
                return {"entries": entries, "truncated": True}
    return {"entries": entries, "truncated": False}


def _tar_read(tar, rel):
    with tarfile.open(tar, "r:gz") as archive:
        for member in archive:
            name = member.name[2:] if member.name.startswith("./") else member.name
            if name != rel:
                continue
            if not member.isreg():
                raise ValueError("Not a regular file.")
            data = archive.extractfile(member).read(FILE_MAX + 1)
            truncated, data = len(data) > FILE_MAX, data[:FILE_MAX]
            binary = b"\0" in data
            text = None if binary else data.decode("utf-8", "replace")
            return {"path": rel, "size": member.size, "text": text, "binary": binary, "truncated": truncated}
    raise ValueError("No such file in the saved workspace.")


def workspace(run_id, hosts):
    """{"source": "host" | "tar" | "none", "entries": [...], "note"?}. Live runs are read on the host."""
    hj = parse_hostjob(run_id)
    if hj:
        host, _ = hj
        if host not in hosts:
            raise ValueError("This run's host is not one of the lab's hosts.")
        fleet.check_name(host, "host")
        found = _cached(("comfy-list", host), 4, lambda: _remote(host, ["comfy-list"]))
        if "error" in found:
            return {"source": "none", "entries": [], "truncated": False, "note": found["error"]}
        return {"source": "host", "host": host, **found}
    path = find_run(run_id)
    state = read_json(path / "state.json") or {}
    status = liveness(state)
    if status in ("live", "stale") and state.get("phase") in ("workspace", "harness", "collect", "score"):
        host = _host_of(state, hosts)
        found = _cached(("list", run_id), 4, lambda: _remote(host, ["list", run_id]))
        if "error" not in found:
            return {"source": "host", "host": host, **found}
        note = found["error"]
    else:
        note = "This run has not reached its workspace phase." if status in ("live", "stale") else None
    tar = _tar_path(path, read_json(path / "receipt.json"))
    if tar:
        mtime = tar.stat().st_mtime
        return {"source": "tar", **_cached(("tar", str(tar), mtime), 600, lambda: _tar_list(tar))}
    return {"source": "none", "entries": [], "truncated": False,
            "note": note or "No workspace is kept for this run (no workspace.tar.gz)."}


def workspace_file(run_id, rel, hosts):
    rel = check_path(rel)
    hj = parse_hostjob(run_id)
    if hj:
        host, _ = hj
        if host not in hosts:
            raise ValueError("This run's host is not one of the lab's hosts.")
        fleet.check_name(host, "host")
        found = _remote(host, ["comfy-read", rel.encode("utf-8").hex()])
        if "error" in found:
            raise ValueError(found["error"])
        return {"source": "host", **found}
    listing = workspace(run_id, hosts)
    if listing["source"] == "host":
        found = _remote(listing["host"], ["read", run_id, rel.encode("utf-8").hex()])
        if "error" in found:
            raise ValueError(found["error"])
        return {"source": "host", **found}
    if listing["source"] == "tar":
        path = find_run(run_id)
        return {"source": "tar", **_tar_read(_tar_path(path, read_json(path / "receipt.json")), rel)}
    raise ValueError(listing.get("note") or "No workspace.")


def workspace_media(run_id, rel, hosts):
    """Bytes of an allowlisted media file in a LIVE run's workspace (read on the host), or None if the run is not
    live, so the caller falls back to workspace.tar.gz. Raises ValueError on probe errors."""
    rel = check_path(rel)
    hj = parse_hostjob(run_id)
    if hj:
        host, _ = hj
        if host not in hosts:
            raise ValueError("This run's host is not one of the lab's hosts.")
        fleet.check_name(host, "host")
        found = _remote(host, ["comfy-media", rel.encode("utf-8").hex()])
        if "error" in found:
            raise ValueError(found["error"])
        import base64
        return base64.b64decode(found.get("b64") or "")
    listing = workspace(run_id, hosts)
    if listing["source"] != "host":
        return None
    found = _remote(listing["host"], ["media", run_id, rel.encode("utf-8").hex()])
    if "error" in found:
        raise ValueError(found["error"])
    import base64
    return base64.b64decode(found.get("b64") or "")


def matrices():
    seen = {}
    for base in run_dirs():
        try:
            items = sorted(base.glob("matrix-*.json"))
        except OSError:
            continue
        for item in items:
            data = read_json(item)
            if data and not item.is_symlink() and data.get("id"):
                mid = data["id"]
                prev = seen.get(mid)
                if prev is None or _ts_num(data.get("updated")) > _ts_num(prev.get("updated")):
                    seen[mid] = {k: data.get(k) for k in ("id", "total", "done", "failed", "updated")}
    return sorted(seen.values(), key=lambda m: -_ts_num(m.get("updated")))
