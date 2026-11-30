"""Progress files the runner keeps while it works. Other clients (the web UI, the TUI) read them; keep this stable.

All files are written atomically: the JSON goes to a temporary file in the same folder, is flushed and fsynced, and
is renamed over the target. A reader never sees a half-written file. Paths are relative to the repository root.

runs/<run-id>/state.json  (one per run; rewritten at least every 2 s while the harness works, on every phase change)
    run_id        str    e.g. "20261125-153012-godot-golf-claude-opus-a1b2" or "<matrix-id>-<bench>-<harness>-<model>-r1"
    benchmark     str    benchmark id (folder under benchmarks/)
    harness       str    adapter name: claude, codex, opencode, pi, dsh, mcode, grok, antigravity, mock
    model         str    model id as given on the command line ("local/<preset>" for a llama-server preset)
    host          str    SSH alias of the machine that runs the container ("local" in --unsafe-local mock runs)
    phase         str    queued | workspace | harness | collect | score | done | failed
                           queued     waiting for the host's GPU lock (see below); `error` is null, `reason` says why
                           workspace  creating the empty workspace and staging the runner files on the host
                           harness    the agent is working inside the sandbox container
                           collect    copying the workspace and transcript out of the host
                           score      the benchmark's evaluator/score.py is running (its own sandbox, no network)
                           done       finished and scored (the harness itself may still have failed or timed out:
                                      see harness_exit / timed_out in the receipt)
                           failed     the runner could not finish (infrastructure error); `error` says why
    phase_started float  Unix time the current phase began
    started       float  Unix time the run began (including time queued)
    budget_s      int    wall-clock budget for the harness phase
    elapsed_s     float  seconds since the harness phase began (0 before it, frozen after it)
    wall_s        float  seconds since the run began, queue included (frozen at done/failed)
    phase_s       object seconds spent in each finished phase so far, e.g. {"queued": 0.4, "workspace": 3.1,
                         "harness": 812.6, "collect": 2.0, "score": 19.5}; a phase entered twice (queued) adds up
    complete_s    float|null  set at the end: the harness's own time when the agent stopped by itself with a clean
                         exit inside the budget; null (did not finish, "DNF") when it timed out, crashed or was killed.
                         The receipt's "timing" block says which (dnf_reason).
    tokens_in     int|null  input tokens the harness reported so far (null: harness reports none / not parsed yet)
    tokens_out    int|null  output tokens, same rules
    last_line     str    last harness output line, scrubbed of anything that looks like a secret, max 200 chars
    score         object|null  summary once scored: {"scripted": 70.0, "of": 70, "file": "score.json"}
    error         str|null     set when phase is failed
    reason        str|null     human-readable note for the current phase (e.g. who holds the GPU lock)
    resumes       int    how many times the harness was restarted in the same workspace so far (0 = one shot)
    resume_reason str|null     why the latest resume happened: loop | stall | context overflow | crash | exit
                         (null while there has been none); see runner/resume.py and the receipt's timing.resumes
    continued_from str|null    the paused run whose saved workspace this run started from (--continue-from);
                         null for a run that started empty
    updated       float  Unix time of this write

runs/<run-id>/receipt.json  written once at the end (done or failed); see runner/session.py finish() and timing().
    Fields added with named budgets and smart resume (all others unchanged):
    prompt.sha256           still the SHA-256 of the ORIGINAL task prompt only
    prompt.resume_notes     [{"segment": n, "text": str}] the note appended to the original prompt bytes for each
                            resumed segment (absent when there was no resume)
    prompt.version          the run's prompt version: 2 from 27 Nov 2026, 3 (runner/prompt.py PROMPT_VERSION) by default
                            since then, 4 when asked for (--prompt-version / matrix "prompt_version"; adds the
                            benchmark's task.v4.md, run id ends -p4); absent on v1 receipts
    prompt.budget_note      the "## Time budget" section appended to the task prompt (v2); fixed bytes per budget
    prompt.delivered_sha256 SHA-256 of task prompt + budget note (+ search/continuation notes), before the runner's
                            per-segment line; prompt.deadline_note is that line for segment 1 (the absolute deadline)
    timing.segments[].prompt_sha256  SHA-256 of the exact bytes each segment received (deadline or resume note included)
    timing.budget_s         int, seconds (as before); timing.budget_label: the budget as given ("3h", "2h30m", "3600")
    timing.complete_s       when the final segment ended cleanly: the sum of all segments' seconds (restart gaps
                            excluded); null for a DNF
    timing.dnf_reason       adds "provider quota" (quota/429 message; never resumed), "stuck in a loop",
                            "stalled (no workspace change)" and "context overflow" (resume limit or budget reached),
                            and "resume failed" (a resumed segment could not start; earlier work is still scored)
    timing.resumes          [{"at_s": seconds since the harness phase began, "reason": loop | stall |
                            context overflow | crash | exit, "detail": str}]
    timing.resumed          bool; timing.one_shot: true only with zero resumes
    timing.segments         [{"n", "start_s", "seconds", "exit", "ended", "detail"}] one per harness invocation;
                            ended: finished | timeout | killed | provider quota | loop | stall | context overflow |
                            crash | exit | resume failed
    timing.final_segment    {"outcome", "detail", "not_resumed"} how the last segment ended and, for a resumable
                            outcome, why it was not resumed (resume disabled / limit reached / budget left)
    timing.resume_policy    the thresholds used (enabled, max_resumes, stall_s, check_s, loop_repeats,
                            loop_max_period, loop_min_span_s, min_segment_s, tail_lines)
    timing.stuck_seen       only with --no-resume: [{"kind": loop|stall, "at_s", "detail"}] detections that were
                            recorded but not acted on
    Fields added with web search (runner/search.py):
    search                  {"enabled": false} on the offline track; otherwise {"enabled": true, "provider",
                            "fetch_via", "caps": {"searches", "fetches"}, "searches", "fetches" (calls admitted under
                            the caps, cache hits included), "cache_hits": {"searches", "fetches"}, "cap_hits":
                            {"searches", "fetches"} (calls refused at the cap), "cap_reached" bool, "refused_urls"
                            (web_fetch URL policy), "bad_requests", "errors" (provider failures), "fetch_fallbacks"
                            (Firecrawl failed, Exa answered), "replay_misses", "missing_keys", "shared_cache",
                            "replay_from", "replay_only", "stats_found" (false: the gateway's stats were not read
                            back, counts are null), "cache": "search-cache.tar.gz" or null, "log": "network.log"}
    prompt.search_note      the note appended to the prompt bytes of a search run (prompt.sha256 excludes it)
    network.search_socket   bool: the gate served search.sock
    Fields added with continue-from-a-saved-workspace (runner/continuation.py; absent on other runs):
    continued_from          {"run_id": the paused run, "prior_harness_s": its state.json elapsed_s (null: not found),
                            "prior_files" / "prior_symlinks": counted in the copied work/ (null: copy not reached),
                            "prior_budget_s", "prior_host", "prior_harness", "prior_model" (from its state.json or
                            null), "prior_state": the state.json path read (null: none found), "budget_s": this run's
                            budget, "budget_basis": "explicit" / "original budget B s minus U s already used = L s"
                            (", raised to the 600 s minimum") / "default (...unknown)", "source": the host folder}
    prompt.continuation_note  the note appended (after a newline) to the original prompt bytes; prompt.sha256
                            excludes it, and resume notes come after it
    timing.one_shot         false for a continuation, even with zero resumes (timing.resumes counts only this run's)
runs/<run-id>/search-cache.tar.gz  search runs: every normalised result the model was given, one <sha256>.json per
                                 distinct request ({"tool", "args", "result"}); the input of --search-replay-from.
runs/<run-id>/transcript.jsonl  the harness's stdout+stderr as raw lines, scrubbed. Most harnesses print one JSON
                                 event per line, but lines are NOT guaranteed to be JSON (stderr, warnings, plain text).
                                 Before each resumed segment the runner writes one boundary line of its own:
                                 {"bench_segment": n, "at_s": float, "reason": str, "detail": str}.
runs/<run-id>/workspace.tar.gz  the workspace after the harness phase (omitted when a credential leak was found).
runs/<run-id>/network.log  one line per connection the egress proxy allowed or denied (host, port, verdict).
runs/<run-id>/score.json  the scorer's full output.

runs/matrix-<matrix-id>.json  (matrix mode; rewritten whenever any cell changes)
    {"id": str, "file": str, "total": int, "done": int, "failed": int, "updated": float,
     "cells": [{"run_id", "benchmark", "harness", "model", "host", "repeat", "phase", "elapsed_s", "wall_s",
                "complete_s", "tokens_in", "tokens_out", "score", "error", "skipped", "resumes",
                "continued_from" (paused run id or null), "continue_budget" (that entry's own budget or null)}]}
    "done" counts cells that reached done or failed or were skipped because a receipt already existed.

Per-host GPU lock (shared convention with the auto-recorder in bench.py/recorder.py)
    File: $XDG_RUNTIME_DIR/bench-gpu.lock on the target host (/run/user/1000/bench-gpu.lock for uid 1000).
    The lock is an exclusive flock(2) on that file. Whoever holds it owns the host's GPU and model servers.
    The runner holds it for the whole run (workspace, harness, collect and score), through a long-lived
    `ssh host bash -c '... flock -n 9 ...; cat'` process: when the runner exits or dies, the SSH channel closes,
    the remote shell exits and the kernel releases the lock. Nothing has to clean it up.
    A --suite batch holds that same flock across every cell on the host. It releases the flock when the queue
    finishes or the process exits. Between cells the recorder still sees the lock and does not load, unload, or
    send a prompt.
    A --schedule plan uses that same hold. Between cells the worker claims files from runs/queue-<id>/pending
    while the flock is still held. --schedule submit writes a file there and does not take the lock. The cell
    already on the clock finishes first. A claimed file with no receipt returns to pending on the next start.
    Body: after locking, the holder rewrites the file (same inode) with one JSON line
        {"owner": "runner", "run_id": str, "pid": <runner pid on the controller>, "host_pid": <holder shell pid>,
         "model_host": <the box whose model the run dials; null for a matrix, which may dial either>,
         "controller": <controller hostname>, "started": <unix time>}
    and truncates it on a clean release. The body is informational only: a stale body with no flock holder means
    nobody holds the lock. To check: `flock -n 9` on an fd opened on the file (fails => busy), then read the body.
    A second owner (e.g. the recorder, owner "recorder") must use the same file and flock, and must not start GPU
    work while it cannot take the lock. The runner waits (phase "queued", reason names the holder) while it is busy.
    Before starting, the runner also refuses to run if any llama-server unit it did not ask for is "loading" on the
    host (it never loads or unloads models itself).
"""
import json
import os
from pathlib import Path
import tempfile
import threading
import time

PHASES = ("queued", "workspace", "harness", "collect", "score", "done", "failed")
LAST_LINE_MAX = 200


def write_json_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class RunState:
    """runs/<run-id>/state.json, thread-safe. `on_change` is called (with the state dict) after every write."""

    def __init__(self, run_dir, run_id, benchmark, harness, model, host, budget_s, on_change=None):
        self.path = Path(run_dir) / "state.json"
        self.lock = threading.Lock()
        self.on_change = on_change
        now = time.time()
        self.harness_started = None
        self.data = {"run_id": run_id, "benchmark": benchmark, "harness": harness, "model": model, "host": host,
                     "phase": "queued", "phase_started": now, "started": now, "budget_s": int(budget_s),
                     "elapsed_s": 0.0, "wall_s": 0.0, "phase_s": {}, "complete_s": None,
                     "tokens_in": None, "tokens_out": None, "last_line": "", "score": None,
                     "error": None, "reason": None, "resumes": 0, "resume_reason": None, "continued_from": None,
                     "updated": now}
        self.flush()

    def flush(self):
        with self.lock:
            now = time.time()
            if self.harness_started is not None and self.data["phase"] == "harness":
                self.data["elapsed_s"] = round(now - self.harness_started, 1)
            if self.data["phase"] not in ("done", "failed"):
                self.data["wall_s"] = round(now - self.data["started"], 1)
            self.data["updated"] = now
            snapshot = dict(self.data)
            write_json_atomic(self.path, snapshot)
        if self.on_change:
            self.on_change(snapshot)
        return snapshot

    def phase(self, name, reason=None):
        if name not in PHASES:
            raise ValueError(f"unknown phase {name}")
        with self.lock:
            if self.data["phase"] == "harness" and name != "harness" and self.harness_started is not None:
                self.data["elapsed_s"] = round(time.time() - self.harness_started, 1)
                self.harness_started = None
            now = time.time()
            self._close_phase(now)
            if name == "done":
                self.data["wall_s"] = round(now - self.data["started"], 1)
            self.data.update(phase=name, phase_started=now, reason=reason)
            if name == "harness":
                self.harness_started = time.time()
                self.data["elapsed_s"] = 0.0
        return self.flush()

    def update(self, write=False, **fields):
        with self.lock:
            if "last_line" in fields and fields["last_line"] is not None:
                fields["last_line"] = str(fields["last_line"])[:LAST_LINE_MAX]
            self.data.update(fields)
        if write:
            self.flush()

    def fail(self, error):
        with self.lock:
            if self.harness_started is not None:
                self.data["elapsed_s"] = round(time.time() - self.harness_started, 1)
                self.harness_started = None
            now = time.time()
            self._close_phase(now)
            self.data["wall_s"] = round(now - self.data["started"], 1)
            self.data.update(phase="failed", phase_started=now, error=str(error)[:2000])
        return self.flush()

    def get(self, key):
        with self.lock:
            return self.data.get(key)

    def _close_phase(self, now):
        """Add the time spent in the current phase to phase_s (caller holds the lock)."""
        current = self.data["phase"]
        if current in ("done", "failed"):
            return
        spent = self.data["phase_s"].get(current, 0.0) + max(0.0, now - self.data["phase_started"])
        self.data["phase_s"] = {**self.data["phase_s"], current: round(spent, 1)}

    def timings(self, now=None):
        """phase_s including the time spent so far in the current phase (for the receipt, written before 'done')."""
        now = time.time() if now is None else now
        with self.lock:
            out = dict(self.data["phase_s"])
            current = self.data["phase"]
            if current not in ("done", "failed"):
                out[current] = round(out.get(current, 0.0) + max(0.0, now - self.data["phase_started"]), 1)
            return out


class Ticker(threading.Thread):
    """Rewrites state.json every `every` seconds until stopped (keeps elapsed_s and tokens fresh)."""

    def __init__(self, state, every=1.0):
        super().__init__(daemon=True)
        self.state, self.every, self.stop_event = state, every, threading.Event()

    def run(self):
        while not self.stop_event.wait(self.every):
            try:
                self.state.flush()
            except OSError:
                pass

    def stop(self):
        self.stop_event.set()
        self.join(timeout=5)


class MatrixState:
    """runs/matrix-<id>.json: one summary row per cell, updated from each run's state changes."""

    CELL_KEYS = ("phase", "elapsed_s", "wall_s", "complete_s", "tokens_in", "tokens_out", "score", "error", "resumes")

    def __init__(self, path, matrix_id, source, cells):
        self.path, self.lock = Path(path), threading.Lock()
        self.data = {"id": matrix_id, "file": str(source), "total": len(cells), "done": 0, "failed": 0,
                     "updated": time.time(), "cells": cells}
        self.write()

    def write(self):
        with self.lock:
            cells = self.data["cells"]
            self.data["done"] = sum(1 for c in cells if c.get("phase") in ("done", "failed") or c.get("skipped"))
            self.data["failed"] = sum(1 for c in cells if c.get("phase") == "failed")
            self.data["updated"] = time.time()
            write_json_atomic(self.path, self.data)

    def add_cell(self, cell):
        """Append one cell claimed from the schedule queue. False if that run id is already in the matrix."""
        with self.lock:
            if any(item["run_id"] == cell["run_id"] for item in self.data["cells"]):
                return False
            self.data["cells"].append(cell)
        self.write()
        return True

    def cell_update(self, run_id, snapshot=None, **fields):
        with self.lock:
            cell = next(c for c in self.data["cells"] if c["run_id"] == run_id)
            if snapshot:
                cell.update({k: snapshot.get(k) for k in self.CELL_KEYS})
            cell.update(fields)
        self.write()
