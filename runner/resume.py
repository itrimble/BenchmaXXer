"""Named budgets and smart resume: the harness phase as one or more segments in the same workspace.

A segment is one harness invocation. While it runs, runner/watch.py's detectors watch its output (loop) and the
workspace (stall). When a segment is stuck (loop/stall: the runner kills it) or ends without finishing (non-zero exit,
crash, context overflow), and resumes are left and at least `min_segment_s` of the budget remains, a fresh
invocation starts in the same workspace with the original prompt bytes plus RESUME_NOTE. A clean exit 0, a timeout and
a provider quota stop are final. All segments share the one --budget. With resume disabled (--no-resume) the
detectors only record what they saw (timing.stuck_seen) and never kill: the old one-shot behaviour.
"""
import dataclasses
import hashlib
import json
import re
import threading
import time

from runner import watch

BUDGET_MIN, BUDGET_MAX = 60, 48 * 3600
DURATION = re.compile(r"^(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m)?(?:(\d+(?:\.\d+)?)s)?$")
RESUME_NOTE = ("Note from the benchmark runner: you were interrupted ({reason}). The workspace /work already contains "
               "your earlier work. Continue from there; do not start over. Finish the task and its bench/ "
               "deliverables.")
REMAINING_NOTE = (" About {mins} minutes of the time budget remain (deadline {hhmm} UTC; the clock was not reset). Put "
                  "every scored bench/run.sh subcommand, bench/results.json and bench/REPORT.md in place before "
                  "polishing anything.")
DEADLINE_NOTE = "Deadline from the benchmark runner: {hhmm} UTC, {mins} minutes from now (check with `date -u`)."
REASON_TEXT = {"loop": "you were repeating the same actions in a loop", "stall": "no file in the workspace changed "
               "for a long time", "context overflow": "the conversation exceeded the model's context window",
               "crash": "the agent process crashed", "exit": "the agent process exited with an error"}
STOP = threading.Event()   # set by run.py's SIGINT/SIGTERM handler: end the current segment, start nothing new
STOP_DETAIL = "stopped by the operator (SIGINT/SIGTERM)"
REGULAR_DETAIL = "stopped: the host was marked for regular coding (scripts/machine-mode.py)"
DNF_TEXT = {"stopped": "stopped by the operator", "provider quota": "provider quota", "loop": "stuck in a loop", "stall": "stalled (no workspace change)",
            "context overflow": "context overflow", "resume failed": "resume failed"}


def parse_duration(value):
    """Seconds from 3600, "3600", "90m", "2h30m", "1.5h", "45s"; ValueError otherwise."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value).strip().lower().replace(" ", "")
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return float(text)
    m = DURATION.match(text)
    if not text or not m or not any(m.groups()):
        raise ValueError(f"not a duration: {value!r} (use seconds or forms like 30m, 3h, 2h30m)")
    h, mi, s = (float(g or 0) for g in m.groups())
    return h * 3600 + mi * 60 + s


def parse_budget(value):
    """(seconds, label) for a harness budget: 30m, 1h, 3h, 4h, 6h, 8h, 12h, plain seconds, 90m, 2h30m ...
    Bounds 60..172800 s. The label is the text as given ("3600" for plain seconds)."""
    seconds = int(round(parse_duration(value)))
    if not BUDGET_MIN <= seconds <= BUDGET_MAX:
        raise ValueError(f"budget {value!r} is {seconds} s; it must be between {BUDGET_MIN} and {BUDGET_MAX} seconds")
    return seconds, str(value).strip()


@dataclasses.dataclass
class ResumePolicy:
    enabled: bool = True
    max_resumes: int = 3
    stall_s: float = 1200.0        # no workspace change for this long while the harness runs -> stalled
    stall_set: bool = False        # stall_s given explicitly; otherwise local models get LOCAL_STALL_S
    check_s: float = 60.0          # how often the workspace fingerprint is taken
    loop_repeats: int = 12         # a block of events repeated this many times in a row ...
    loop_max_period: int = 6       # ... with a block of 1..this many events ...
    loop_min_span_s: float = 60.0  # ... lasting at least this long -> loop
    min_segment_s: float = 120.0   # do not resume with less budget than this left
    tail_lines: int = 50           # last output lines searched for quota / context-overflow messages

    def record(self):
        return dataclasses.asdict(self)

    @classmethod
    def from_options(cls, opts):
        """From a dict of matrix/CLI options (unknown keys ignored); durations may be strings like "20m"."""
        p = cls()
        if opts.get("resume") is False or opts.get("no_resume"):
            p.enabled = False
        for key in ("max_resumes", "loop_repeats", "loop_max_period"):
            if opts.get(key) is not None:
                setattr(p, key, int(opts[key]))
        for key, name in (("stall", "stall_s"), ("stall_s", "stall_s"), ("stall_check", "check_s"),
                          ("loop_span", "loop_min_span_s"), ("min_segment", "min_segment_s")):
            if opts.get(key) is not None:
                setattr(p, name, parse_duration(opts[key]))
                if name == "stall_s":
                    p.stall_set = True
        if p.max_resumes < 0 or p.loop_repeats < 2 or p.loop_max_period < 1 or p.check_s <= 0:
            raise ValueError("invalid resume settings")
        return p


LOCAL_STALL_S = 2400.0  # local models generate 15-35 tok/s and may plan for a long time before writing a file


def for_model(policy, model):
    """The policy for one run: a local model ("local/<preset>") gets the longer default stall unless one was set."""
    if model.startswith("local/") and not policy.stall_set:
        return dataclasses.replace(policy, stall_s=LOCAL_STALL_S)
    return policy


def _hhmm(unix):
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(unix))


def resume_note(reason, left_s=None, deadline=None):
    """The note for a resumed segment; with left_s and deadline (unix time) it also says how much time is left."""
    note = RESUME_NOTE.format(reason=REASON_TEXT.get(reason, reason))
    if left_s is not None and deadline is not None:
        note += REMAINING_NOTE.format(mins=max(0, int(left_s // 60)), hhmm=_hhmm(deadline))
    return note


def deadline_note(budget_s, deadline):
    return DEADLINE_NOTE.format(hhmm=_hhmm(deadline), mins=max(0, round(budget_s / 60)))


def run_segments(run, start, fingerprint):
    """Drive the harness phase of `run` (a session.Run) as segments. `start(n, prompt_bytes, remaining_s)` returns a
    segment handle with .lines() (decoded output lines), .kill(), .expire() (deadline passed), .deadline (unix time)
    and .finish() -> marks dict (exit, timed_out, killed_by_runner, harness_started, version, podman_exit, error).
    `fingerprint()` returns the workspace fingerprint or None. Sets run.segments, run.resumes, run.final, run.marks
    and run.stuck_seen, and writes the transcript with a {"bench_segment": n, ...} line before each resumed segment."""
    pol = run.policy
    original = run.prompt_bytes
    h0 = time.time()
    deadline = h0 + run.budget
    first = deadline_note(run.budget, deadline)   # segment 1 learns the absolute deadline (prompt v2)
    run.receipt.setdefault("prompt", {})["deadline_note"] = first
    prompt = original + b"\n" + first.encode() + b"\n"
    run.segments, run.resumes, run.stuck_seen, run.final = [], [], [], None
    run.receipt.setdefault("prompt", {})
    first_marks = None
    with (run.dir / "transcript.jsonl").open("w", buffering=1) as transcript:  # line-buffered: the lab streams it live
        n = 0
        while True:
            n += 1
            seg_start = time.time()
            try:
                seg = start(n, prompt, run.budget - (seg_start - h0))
            except Exception as error:
                if n == 1:
                    raise
                return _resume_failed(run, n, f"{type(error).__name__}: {error}")
            loop = watch.LoopDetector(pol.loop_repeats, pol.loop_max_period, pol.loop_min_span_s)
            stall = watch.StallDetector(pol.stall_s)
            tail, stuck, lock, done = [], [], threading.Lock(), threading.Event()

            def trip(kind, detail, seg=seg, stuck=stuck, lock=lock):
                with lock:
                    if stuck:
                        return
                    if not pol.enabled:   # observe only: record the first detection of each kind, never kill
                        if kind not in [s["kind"] for s in run.stuck_seen]:
                            run.stuck_seen.append({"kind": kind, "at_s": round(time.time() - h0, 1), "detail": detail})
                        return
                    stuck.append((kind, detail))
                seg.kill()

            def monitor(seg=seg, stall=stall, done=done, trip=trip, stuck=stuck, lock=lock):
                next_fp = time.time() + pol.check_s
                while not done.wait(0.5):
                    if STOP.is_set():   # an operator stop works whatever the resume policy says
                        with lock:
                            if not stuck:
                                stuck.append(("stopped", STOP_DETAIL))
                        seg.kill()
                        return
                    if time.time() > seg.deadline:
                        seg.expire()
                    if time.time() >= next_fp:
                        next_fp = time.time() + pol.check_s
                        try:
                            verdict = stall.observe(fingerprint())
                        except Exception:  # a failed fingerprint (e.g. SSH hiccup) is no evidence either way
                            verdict = None
                        if verdict:
                            trip("stall", verdict)
            watcher = threading.Thread(target=monitor, daemon=True)
            watcher.start()
            try:
                for line in seg.lines():
                    transcript.write(line + "\n")
                    tail.append(line)
                    del tail[:-pol.tail_lines]
                    run.on_line(line)
                    verdict = loop.feed(line)
                    if verdict:
                        trip("loop", verdict)
            finally:
                marks = seg.finish()
                done.set()
                watcher.join(timeout=5)
            transcript.flush()
            problem = marks["error"] if "error" in marks else None if "harness_started" in marks else (
                f"the harness never started in segment {n} (podman exit {marks.get('podman_exit')}, credential "
                f"import exit {marks.get('cred_import_exit')}); see transcript.jsonl")
            if problem and n == 1:
                raise RuntimeError(problem)
            if problem:   # keep segment 1..n-1's work: collect and score it as a DNF instead of a runner error
                return _resume_failed(run, n, problem)
            first_marks = first_marks or marks
            outcome, detail = watch.classify_end(stuck[0] if stuck else None, marks.get("exit"),
                                                 marks.get("timed_out"), marks.get("killed_by_runner"), tail)
            now = time.time()
            run.segments.append({"n": n, "start_s": round(seg_start - h0, 1), "seconds": round(now - seg_start, 1),
                                 "exit": marks.get("exit"), "ended": outcome, "detail": detail,
                                 "prompt_sha256": hashlib.sha256(prompt).hexdigest()})
            run.marks = {**marks, "version": first_marks.get("version", marks.get("version"))}
            left = run.budget - (now - h0)
            if outcome in watch.RESUMABLE:
                why = (None if pol.enabled and len(run.resumes) < pol.max_resumes and left >= pol.min_segment_s
                       else "resume disabled" if not pol.enabled
                       else f"resume limit ({pol.max_resumes}) reached" if len(run.resumes) >= pol.max_resumes
                       else f"only {left:.0f} s of budget left")
                if why is None and _marked_regular(run):
                    run.final = {"outcome": "stopped", "detail": REGULAR_DETAIL,
                                 "not_resumed": "the host is marked for regular coding"}
                    return
                if why is None:
                    at_s = round(now - h0, 1)
                    run.resumes.append({"at_s": at_s, "reason": outcome, "detail": detail})
                    note = resume_note(outcome, left, deadline)
                    run.receipt["prompt"].setdefault("resume_notes", []).append({"segment": n + 1, "text": note})
                    prompt = original + b"\n" + note.encode() + b"\n"
                    transcript.write(json.dumps({"bench_segment": n + 1, "at_s": at_s, "reason": outcome,
                                                 "detail": detail}) + "\n")
                    run.state.update(write=True, resumes=len(run.resumes), resume_reason=outcome)
                    continue
                run.final = {"outcome": outcome, "detail": detail, "not_resumed": why}
            else:
                run.final = {"outcome": outcome, "detail": detail, "not_resumed": None}
            return


def _marked_regular(run):
    """scripts/machine-mode.py regular marks the host, then stops the sandbox container; that stop must not be
    resumed. Runs without a host (tests, --unsafe-local) have no check."""
    check = getattr(run, "host_marked_regular", None)
    return bool(check and check())


def _resume_failed(run, n, problem):
    """A resumed segment could not start: the run ends as a DNF with the earlier segments' work kept."""
    run.segments.append({"n": n, "start_s": None, "seconds": 0.0, "exit": None, "ended": "resume failed",
                         "detail": problem[:300]})
    run.final = {"outcome": "resume failed", "detail": problem[:300], "not_resumed": None}


def timing_fields(run, dnf):
    """Extra receipt timing fields for budgets and resumes (getattr defaults keep old callers working)."""
    segments, resumes = getattr(run, "segments", None) or [], getattr(run, "resumes", None) or []
    pol = getattr(run, "policy", None)
    continued = bool(getattr(run, "continue_from", None))   # a continuation is never a one shot
    out = {"budget_label": getattr(run, "budget_label", None), "resumes": resumes, "resumed": bool(resumes),
           "one_shot": not resumes and not continued, "segments": segments,
           "resume_policy": pol.record() if pol else None, "final_segment": getattr(run, "final", None)}
    if getattr(run, "stuck_seen", None):
        out["stuck_seen"] = run.stuck_seen
    if segments and dnf is None:
        out["complete_s"] = round(sum(s["seconds"] for s in segments), 1)
    return out
