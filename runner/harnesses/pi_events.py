#!/usr/bin/env python3
"""Output filter for pi's JSON mode (standard library only). Runs inside the harness container as
`python3 /run/bench-runner/pi_events.py pi <pi arguments...>`; runner/harnesses/pi.py ships it in the run's ctl/.

pi `--mode json` prints one JSONL record per streamed token: a `message_update` whose `assistantMessageEvent.type`
is text_delta, thinking_delta or toolcall_delta (pi docs/json.md, "Reconstruct streaming messages"). In this runner
every output line becomes a transcript line, a state.json `last_line` and an event for the loop detector, so a local
model writing a long file would grow the transcript by ~250 bytes per token and could look like a loop to
runner/watch.py (the same few delta records again and again). This filter drops exactly those delta records and
passes everything else through unchanged: the session header, *_start and *_end records (text_end, thinking_end and
toolcall_end carry the authoritative content, message_end the complete message and its usage), tool execution,
compaction and retry events, and any non-JSON line (stderr is merged into stdout by inner.py).

Records are split on LF only (json.md: U+2028/U+2029 may appear inside strings and are not record boundaries).
Exit status: in JSON mode "a failed or aborted assistant response appears in the event stream but does not by itself
produce a nonzero exit status" (pi docs/cli-integration.md). Print mode does exit nonzero for a final response with
stop reason error, aborted or length (same page), and the runner treats exit 0 as a clean finish, so when pi exits 0
but its last assistant message_end stopped for one of those reasons, this filter exits FAILED_EXIT (4) instead.
On exit it prints one record {"type": "bench_pi_filter", "dropped_delta_records": N, "pi_exit": code,
"last_stop_reason": reason, "exit": status} so the transcript says what was left out and why the status changed,
then exits with that status (pi's own status otherwise; 128 + signal number for a signal).
SIGTERM to this process is ignored: inner.py signals the whole process group, pi included, and this filter keeps
draining pi's output until pi has exited.
"""
import json
import signal
import subprocess
import sys

DELTAS = ("text_delta", "thinking_delta", "toolcall_delta")
FAILED_STOPS = ("error", "aborted", "length")
FAILED_EXIT = 4


def record(raw, kind):
    """The JSON record on this line if its type is `kind`, else None (cheap byte test first)."""
    if f'"{kind}"'.encode() not in raw:
        return None
    try:
        obj = json.loads(raw)
    except ValueError:
        return None
    return obj if isinstance(obj, dict) and obj.get("type") == kind else None


def is_delta(raw):
    obj = record(raw, "message_update")
    event = obj.get("assistantMessageEvent") if obj else None
    return isinstance(event, dict) and event.get("type") in DELTAS


def assistant_stop(raw):
    """stopReason of an assistant message_end record, else None."""
    obj = record(raw, "message_end")
    msg = obj.get("message") if obj else None
    return msg.get("stopReason") if isinstance(msg, dict) and msg.get("role") == "assistant" else None


def main(argv):
    if not argv:
        print("usage: pi_events.py pi [arguments...]", file=sys.stderr)
        return 2
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE)
    signal.signal(signal.SIGTERM, lambda *_: None)  # a handler, not SIG_IGN: pi (already started) keeps the default
    out, dropped, last_stop = sys.stdout.buffer, 0, None
    for raw in proc.stdout:  # binary iteration splits on b"\n" only
        if is_delta(raw):
            dropped += 1
            continue
        last_stop = assistant_stop(raw) or last_stop
        out.write(raw if raw.endswith(b"\n") else raw + b"\n")
        out.flush()
    code = proc.wait()
    code = 128 - code if code < 0 else code
    status = FAILED_EXIT if code == 0 and last_stop in FAILED_STOPS else code
    out.write(json.dumps({"type": "bench_pi_filter", "dropped_delta_records": dropped, "pi_exit": code,
                          "last_stop_reason": last_stop, "exit": status}).encode() + b"\n")
    out.flush()
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
