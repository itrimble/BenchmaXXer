#!/usr/bin/env python3
"""Stuck-harness detectors (standard library only, no runner imports: this file is also copied to the host and run
there as `python3 watch.py fingerprint DIR`).

Loop: every harness output line is normalised (volatile JSON keys such as ids, timestamps, usage and cost dropped;
  ISO/epoch timestamps, UUIDs, long hex ids and millisecond durations in the text replaced) and hashed; blank and
  very short lines, empty JSON objects and keep-alive events (type ping/heartbeat/keepalive) are skipped. The harness
  is "in a loop" when the newest events are one block of 1..max_period events repeated `repeats` times in a row
  (period 1 = the same event again and again) AND that repeating stretch has lasted at least `min_span_s` seconds
  (a burst of identical lines printed in one go, e.g. an error spammed by a tool, is not a loop; an agent issuing
  the same tool call for minutes is).
Stall: the workspace fingerprint (file count, total bytes, newest mtime and a digest of path/size/mtime) has not
  changed for `stall_s` seconds while the harness is still running. Caches and harness state folders are ignored
  (IGNORE_DIRS), so a Godot import cache refresh or `git status` touching .git/index is not progress.
End of a segment (classify_end, on the segment's last output lines only): provider quota > loop/stall kill >
  timeout > runner kill > context overflow > clean exit 0 > crash (signal or no exit status) > non-zero exit.
  Quota matches only after a non-zero exit, a crash or a kill. Overflow matches at any exit code; after exit 0 only
  in the last 3 non-empty lines, and the line must also read like an error.
"""
import hashlib
import json
import os
import re
import sys
import time
from collections import deque

IGNORE_DIRS = frozenset({".godot", ".import", ".git", "__pycache__", ".cache", ".pytest_cache", ".mypy_cache",
                         ".ruff_cache", ".npm", ".opencode", ".claude", ".codex", ".gemini", ".grok", ".dsh",
                         ".mcode", ".antigravity"})
VOLATILE_KEYS = frozenset({"id", "uuid", "time", "timestamp", "ts", "created", "created_at", "createdat", "updated",
                           "updated_at", "updatedat", "date", "duration", "duration_ms", "durationms", "elapsed",
                           "elapsed_ms", "usage", "tokens", "token_usage", "tokenusage", "cost", "cost_usd",
                           "total_cost_usd", "snapshot", "signature", "request_id", "requestid", "seq", "sequence"})
TEXT_VOLATILE = [
    (re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:[.,]\d+)?(?:Z|[+-]\d\d:?\d\d)?"), "<ts>"),
    (re.compile(r"\b\d\d:\d\d:\d\d(?:\.\d+)?\b"), "<ts>"),
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "<uuid>"),
    (re.compile(r"\b(?:call|toolu|msg|req|run|ses|prt|item|resp|chatcmpl)_[A-Za-z0-9-]{6,}\b"), "<id>"),
    (re.compile(r"\b[0-9a-fA-F]{16,}\b"), "<hex>"),
    (re.compile(r"\b\d{10,13}(?:\.\d+)?\b"), "<epoch>"),
    (re.compile(r"\b\d+(?:\.\d+)?\s?(?:ms|us|µs|ns)\b"), "<dur>"),
]
QUOTA = re.compile(r"usage limit reached|quota (?:exceeded|exhausted)|exceeded your current quota|insufficient_quota"
                   r"|too many requests|rate[_ ]limit(?:ed|_exceeded| exceeded| reached)|status(?: code)?[ :=]*429"
                   r"|\b429\b[^\n]{0,40}(?:too many|rate|limit|quota)", re.I)
CONTEXT = re.compile(r"context[_ ](?:length|window)[_ ]exceeded|exceeds? (?:the )?(?:available |maximum )?context"
                     r"|maximum context length|context (?:window|length) (?:is )?(?:full|exceeded|overflow)"
                     r"|prompt is too long|too many tokens|input is too long for (?:the|this) model"
                     r"|context size (?:has been )?exceeded|n_ctx|context overflow", re.I)
ERRORISH = re.compile(r"error|exception|fail|fatal|abort", re.I)
KEEPALIVE = re.compile(r"^(?:ping|pong|heart.?beat|keep.?alive)$", re.I)
MIN_EVENT_CHARS = 4
CLEAN_TAIL = 3
RESUMABLE = ("loop", "stall", "context overflow", "crash", "exit")


# ---- loop -------------------------------------------------------------------------------------------------------

def _strip(obj):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if kl in VOLATILE_KEYS or kl.endswith(("_id", "uuid")) or str(k).endswith(("Id", "ID")):
                continue
            out[k] = _strip(v)
        return out
    if isinstance(obj, list):
        return [_strip(v) for v in obj]
    return obj


def normalize(line):
    """A stable form of one output line for loop comparison ("" for lines that never count: blank or very short
    lines, empty JSON, and keep-alive events, which a harness may print while a slow model is still generating)."""
    text = line.strip()
    if text.startswith("{"):
        try:
            obj = _strip(json.loads(text))
        except ValueError:
            obj = None
        if isinstance(obj, dict):
            kind = str(obj.get("type") or obj.get("event") or "")
            if not obj or KEEPALIVE.search(kind):
                return ""
            text = json.dumps(obj, sort_keys=True, separators=(",", ":"))
    for pattern, repl in TEXT_VOLATILE:
        text = pattern.sub(repl, text)
    return text if len(text) >= MIN_EVENT_CHARS else ""


class LoopDetector:
    """Tracks, for every period p in 1..max_period, how long the newest events have been periodic with period p
    (event[i] == event[i - p]) and since when. Unbounded in time, O(max_period) memory and work per event."""

    def __init__(self, repeats=12, max_period=6, min_span_s=60.0, clock=time.monotonic):
        self.repeats, self.max_period = max(2, int(repeats)), max(1, int(max_period))
        self.min_span_s, self.clock = float(min_span_s), clock
        self.events = deque(maxlen=self.max_period + 1)   # (hash, time, excerpt), newest last
        self.run = [0] * (self.max_period + 1)            # run[p]: consecutive newest events equal to event - p
        self.since = [0.0] * (self.max_period + 1)        # time of the first event of that periodic stretch

    def feed(self, line):
        """Add one output line; returns a description when the newest events are a loop, else None."""
        norm = normalize(line)
        if not norm:
            return None
        now = self.clock()
        self.events.append((hashlib.sha1(norm.encode()).hexdigest(), now, norm[:160]))
        ev, found = self.events, None
        for p in range(1, self.max_period + 1):
            if len(ev) > p and ev[-1][0] == ev[-1 - p][0]:
                if self.run[p] == 0:
                    self.since[p] = ev[-1 - p][1]
                self.run[p] += 1
            else:
                self.run[p] = 0
            length = self.run[p] + p          # events in the periodic stretch
            if found is None and self.run[p] and length >= p * self.repeats and now - self.since[p] >= self.min_span_s:
                what = "the same event" if p == 1 else f"the same {p}-event cycle"
                found = (f"{what} repeated {length // p} times in a row over {now - self.since[p]:.0f} s: "
                         f"{ev[-1][2]}")
        return found


# ---- stall ------------------------------------------------------------------------------------------------------

def fingerprint(root, ignore=IGNORE_DIRS):
    """{"files", "bytes", "newest", "digest"} of the files under root, skipping ignored folders and symlinks."""
    h, files, size, newest = hashlib.sha1(), 0, 0, 0.0
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in ignore)
        for name in sorted(names):
            path = os.path.join(folder, name)
            try:
                st = os.lstat(path)
            except OSError:
                continue
            if not os.path.isfile(path) or os.path.islink(path):
                continue
            files, size, newest = files + 1, size + st.st_size, max(newest, st.st_mtime)
            h.update(f"{os.path.relpath(path, root)}\0{st.st_size}\0{st.st_mtime_ns}\n".encode())
    return {"files": files, "bytes": size, "newest": round(newest, 3), "digest": h.hexdigest()}


class StallDetector:
    def __init__(self, stall_s=1200.0, clock=time.monotonic):
        self.stall_s, self.clock = float(stall_s), clock
        self.last, self.changed = None, clock()

    def observe(self, fp):
        """Record one fingerprint (None = could not read: ignored); returns a description once stalled."""
        now = self.clock()
        if fp is None:
            return None
        key = fp.get("digest") if isinstance(fp, dict) else fp
        if key != self.last:
            self.last, self.changed = key, now
            return None
        idle = now - self.changed
        if idle >= self.stall_s:
            files = fp.get("files") if isinstance(fp, dict) else "?"
            spent = f"{idle / 60:.1f} min" if idle >= 120 else f"{idle:.1f} s"
            return f"no workspace change for {spent} ({files} files)"
        return None


# ---- end of a segment -------------------------------------------------------------------------------------------

def _hit(tail, pattern, clean):
    """Newest tail line matching pattern. After a clean exit 0 only the last CLEAN_TAIL non-empty lines count and the
    line must also read like an error, so an overflow the harness recovered from earlier, or a final summary that
    merely mentions a context window, does not turn a finish into a failure."""
    lines = [l for l in tail if l.strip()]
    for line in reversed(lines[-CLEAN_TAIL:] if clean else lines):
        if pattern.search(line) and (not clean or ERRORISH.search(line)):
            return line.strip()[:200]
    return None


def classify_end(stuck, exit_code, timed_out=False, killed=False, tail=()):
    """(outcome, detail) for a finished harness segment. stuck: None or (kind "loop"/"stall", detail).
    Outcomes: provider quota | loop | stall | timeout | killed | context overflow | finished | crash | exit."""
    clean = exit_code in (0, "0") and not timed_out and not killed
    quota = None if clean else _hit(tail, QUOTA, False)   # a 429 the harness retried past is not a quota stop
    context = _hit(tail, CONTEXT, clean)
    if quota:
        return "provider quota", quota
    if stuck:
        return stuck[0], stuck[1]
    if timed_out:
        return "timeout", "budget exhausted"
    if killed:
        return "killed", "killed by the runner past the budget"
    if context:
        return "context overflow", f"exit {exit_code}: {context}"
    if exit_code in (0, "0"):
        return "finished", "exit 0"
    if exit_code is None:
        return "crash", "no exit status (the harness or its container died)"
    try:
        code = int(exit_code)
    except (TypeError, ValueError):
        return "crash", f"exit {exit_code}"
    if code < 0 or code >= 128:
        return "crash", f"exit {code} (signal {abs(code) if code < 0 else code - 128})"
    return "exit", f"exit {code}"


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "fingerprint":
        print(json.dumps(fingerprint(sys.argv[2])))
    else:
        sys.exit("usage: watch.py fingerprint DIR")
