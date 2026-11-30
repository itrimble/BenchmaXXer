"""Open a finished run's saved game on this Mac by itself, so it can be played without clicking anything.

A watcher thread in `bench.py web` (never on --watch-only labs; off with --no-autoplay) polls the run list. When a run
it saw live is now done or failed, or one finished within RECENT_S before the server started, and its
workspace.tar.gz is saved, it calls artifact_preview.launch_on_mbp: a Godot project opens as the game, a web project
opens its isolated localhost preview in the default browser, and anything else with a build (bench/run.sh, CMake,
Make) is built and started with `bench/run.sh play` under the same macOS sandbox as a game (no network, writes only to
its folder; builds were left manual until 26 Nov, when they still ran unsandboxed).
It also starts blind AI judging (judging_ai) for finished runs with
manual rubric items. Each run is launched at most once: runs/play/.autoplayed.json records it (under an flock, so two labs cannot both
launch it), and a user-stopped (aborted) run is skipped.
"""
import fcntl
import json
import subprocess
import sys
import threading
import time

import artifact_preview
import runs_view

STATE = artifact_preview.PLAY_ROOT / ".autoplayed.json"
RECENT_S = 900
POLL_S = 10
TERMINAL = ("done", "failed")


def pick_mode(meta):
    kinds = (meta or {}).get("launch_kinds") or []
    if "godot" in kinds and (meta or {}).get("godot_available") is not False:
        return "godot"
    if "web" in kinds:
        return "web"
    if "build" in kinds:
        return "build"   # sandboxed build, then bench/run.sh play (artifact_preview.launch_on_mbp)
    return None


def due(runs, seen_live, started_at, done_ids, now):
    """Runs to launch now: terminal, has a saved workspace with a game, not launched before, and either seen live by
    this process or finished within RECENT_S of this process starting."""
    out = []
    for run in runs:
        rid = run.get("run_id")
        if not rid or rid in done_ids or run.get("status") not in TERMINAL:
            continue
        updated = runs_view._ts_num(run.get("updated"))
        if rid not in seen_live and updated < started_at - RECENT_S:
            continue
        meta = run.get("artifacts_meta") or {}
        if not meta.get("has_tar"):
            continue  # finished but not archived yet: try again next poll
        mode = pick_mode(meta)
        if mode:
            out.append((rid, mode))
    return out


def _claim(rid):
    """Record rid in the state file; False if another lab (or an earlier pass) already did."""
    STATE.parent.mkdir(parents=True, exist_ok=True)
    with open(STATE.with_suffix(".lock"), "a") as lockf:
        fcntl.flock(lockf, fcntl.LOCK_EX)
        try:
            done = json.loads(STATE.read_text()) if STATE.exists() else {}
        except ValueError:
            done = {}
        if rid in done:
            return False
        done[rid] = int(time.time())
        STATE.write_text(json.dumps(done, indent=1) + "\n")
        return True


def claimed():
    try:
        return set(json.loads(STATE.read_text()))
    except (OSError, ValueError):
        return set()


def launch(rid, mode):
    res = artifact_preview.launch_on_mbp(rid, mode)
    if res.get("url"):
        subprocess.Popen(["open", res["url"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return res


def judge_finished(runs, seen_live, started_at, hosts, asked):
    """Start blind AI judging for finished runs (seen live, or finished recently) that have manual rubric items and no
    AI judgments yet. One background job at a time; judging_ai skips busy hosts and uncalibrated judges."""
    import judging_ai
    if judging_ai.status()["state"] == "running":
        return
    judged = {r.get("run_id") for r in judging_ai.ai_records()}
    todo = [r["run_id"] for r in runs
            if r.get("status") in TERMINAL and r["run_id"] not in judged and r["run_id"] not in asked
            and (r.get("score_checks") or {}).get("manual")
            and (r["run_id"] in seen_live or runs_view._ts_num(r.get("updated")) >= started_at - RECENT_S)]
    if todo:
        asked.update(todo)
        judging_ai.start(todo, hosts)
        print(f"autoplay: AI judging started for {', '.join(todo)}", file=sys.stderr, flush=True)


def loop(stop=None, hosts=None):
    started_at = time.time()
    seen_live = set()
    asked = set()
    while not (stop and stop.is_set()):
        try:
            runs = runs_view.list_runs()
            seen_live |= {r["run_id"] for r in runs if r.get("status") in ("live", "stale")}
            for rid, mode in due(runs, seen_live, started_at, claimed(), time.time()):
                if not _claim(rid):
                    continue
                res = launch(rid, mode)
                print(f"autoplay: {rid}: {res.get('message')}", file=sys.stderr, flush=True)
            if hosts:
                judge_finished(runs, seen_live, started_at, hosts, asked)
        except Exception as error:  # a bad run folder must not stop the watcher
            print(f"autoplay: {error}", file=sys.stderr, flush=True)
        time.sleep(POLL_S)


def start(hosts=None):
    threading.Thread(target=loop, kwargs={"hosts": hosts}, name="autoplay", daemon=True).start()
