"""Multiplexed Server-Sent Events (SSE) stream for the Local AI Lab browser interface (stdlib only).

    GET /events?live=1&runs=id1,id2&offsets=id1:N,id2:M&soffsets=id1:K&since=T

Pushes:
  event: live        telemetry & live runs delta (every ~1.5 s)
  event: run         updated state.json / receipt summary for a subscribed run (on change)
  event: transcript  new normalized transcript.jsonl events for a subscribed run (~200 ms latency)
  event: token       in-flight local model token deltas from model_stream.jsonl (~300 ms local / ~1.2 s host SSH)

Using a single multiplexed SSE stream avoids HTTP/1.1's 6-connection-per-origin limit when watching two
machines side by side alongside /catalog and /artifact/ requests. Strictly read-only.
"""
import json
import os
import time
from urllib.parse import parse_qs

import live
import runs_view

MAX_RUNS = 4
TICK_S = 0.2
LIVE_EVERY_S = 1.5
REMOTE_STREAM_EVERY_S = 1.2
HEARTBEAT_S = 15.0


def format_sse(event_name, payload, event_id=None):
    """Format one Server-Sent Event frame as UTF-8 bytes."""
    lines = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    if event_name:
        lines.append(f"event: {event_name}")
    data = json.dumps(payload, separators=(",", ":"))
    for part in data.splitlines() or [""]:
        lines.append(f"data: {part}")
    lines.append("")
    lines.append("")
    return "\n".join(lines).encode("utf-8")


def _parse_offsets(raw):
    out = {}
    for item in (raw or "").split(","):
        if ":" not in item:
            continue
        rid, _, off = item.partition(":")
        rid = rid.strip()
        if rid and off.strip().isdigit():
            try:
                runs_view.check_run_id(rid)
                out[rid] = int(off.strip())
            except ValueError:
                pass
    return out


def _parse_runs(raw):
    seen, out = set(), []
    for item in (raw or "").split(","):
        rid = item.strip()
        if not rid or rid in seen:
            continue
        try:
            runs_view.check_run_id(rid)
        except ValueError:
            continue
        seen.add(rid)
        out.append(rid)
        if len(out) >= MAX_RUNS:
            break
    return out


def _send(handler, raw_bytes):
    handler.wfile.write(raw_bytes)
    handler.wfile.flush()


def serve_events(handler, query, hosts, sampler):
    """Stream SSE frames until the client disconnects."""
    params = parse_qs(query, max_num_fields=12)
    one = lambda k, default="": (params.get(k) or [default])[0]
    want_live = one("live", "1") != "0"
    run_ids = _parse_runs(one("runs", ""))
    t_offsets = _parse_offsets(one("offsets", ""))
    s_offsets = _parse_offsets(one("soffsets", ""))
    since_raw = one("since", "")
    try:
        since = float(since_raw) if since_raw else None
    except ValueError:
        since = None

    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
    handler.send_header("Cache-Control", "no-cache, no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("X-Accel-Buffering", "no")
    handler.send_header("Connection", "keep-alive")
    handler.end_headers()

    state_sig = {}
    t_next = {rid: t_offsets.get(rid) for rid in run_ids}
    s_next = {rid: s_offsets.get(rid) for rid in run_ids}
    last_remote_stream = {rid: 0.0 for rid in run_ids}
    finished_runs = set()
    last_live = 0.0
    last_sent = time.monotonic()

    try:
        _send(handler, format_sse("ready", {"runs": run_ids, "live": want_live}))
        while True:
            now = time.monotonic()
            sent_any = False

            # 1. Live telemetry & overview payload
            if want_live and now - last_live >= LIVE_EVERY_S:
                last_live = now
                try:
                    payload = live.live_payload(sampler, since)
                    max_t = since or 0.0
                    for view in (payload.get("hosts") or {}).values():
                        for pt in view.get("series") or []:
                            pt_t = pt.get("t")
                            if isinstance(pt_t, (int, float)) and pt_t > max_t:
                                max_t = pt_t
                    if max_t > 0:
                        since = max_t
                    _send(handler, format_sse("live", payload))
                    sent_any = True
                except (OSError, ValueError):
                    pass

            # 2. Subscribed runs: state.json, transcript.jsonl, model_stream.jsonl (plus synthetic host GPU/ComfyUI jobs)
            for rid in run_ids:
                if runs_view.parse_hostjob(rid):
                    if now - last_remote_stream[rid] < REMOTE_STREAM_EVERY_S and rid in state_sig:
                        continue
                    last_remote_stream[rid] = now
                    try:
                        detail = runs_view.run_detail(rid, live.TITLES)
                        comfy = detail.get("comfyui") or {}
                        sig = (detail.get("status"), detail.get("last_line"), detail.get("transcript_bytes"),
                               comfy.get("running"), comfy.get("pending"), comfy.get("step_cur"), comfy.get("tree"))
                        if sig != state_sig.get(rid):
                            state_sig[rid] = sig
                            _send(handler, format_sse("run", detail))
                            sent_any = True
                    except ValueError:
                        pass
                    try:
                        prev_off = t_next.get(rid)
                        part = runs_view.transcript(rid, prev_off, hosts=hosts)
                        changed = prev_off is None or part.get("reset") or part.get("events") or part.get("next") != prev_off
                        t_next[rid] = part.get("next", 0)
                        if changed:
                            _send(handler, format_sse("transcript", {"run_id": rid, **part}))
                            sent_any = True
                    except (OSError, ValueError):
                        pass
                    continue

                try:
                    run_dir = runs_view.find_run(rid)
                except ValueError:
                    continue

                # 2a. state.json / receipt.json change detection
                try:
                    st_stat = os.stat(run_dir / "state.json")
                    rc_path = run_dir / "receipt.json"
                    rc_m = os.stat(rc_path).st_mtime_ns if rc_path.exists() else 0
                    sig = (st_stat.st_mtime_ns, st_stat.st_size, rc_m)
                except OSError:
                    sig = None
                if sig != state_sig.get(rid):
                    state_sig[rid] = sig
                    try:
                        detail = runs_view.run_detail(rid, live.TITLES)
                        _send(handler, format_sse("run", detail))
                        sent_any = True
                        if detail.get("status") in runs_view.TERMINAL:
                            finished_runs.add(rid)
                        else:
                            finished_runs.discard(rid)
                    except ValueError:
                        pass

                # 2b. transcript.jsonl incremental reads
                try:
                    tr_path = run_dir / "transcript.jsonl"
                    cur_size = os.stat(tr_path).st_size if tr_path.exists() else 0
                except OSError:
                    cur_size = 0
                prev_off = t_next.get(rid)
                if prev_off is None or cur_size != prev_off:
                    for _ in range(4):
                        try:
                            part = runs_view.transcript(rid, t_next.get(rid))
                        except ValueError:
                            break
                        changed = prev_off is None or part.get("reset") or part.get("events") or part.get("next") != prev_off
                        t_next[rid] = part.get("next", 0)
                        prev_off = t_next[rid]
                        if changed:
                            _send(handler, format_sse("transcript", {"run_id": rid, **part}))
                            sent_any = True
                        if not part.get("behind"):
                            break

                # 2c. model_stream.jsonl incremental reads (local file instant; remote host throttled)
                local_ms = run_dir / "model_stream.jsonl"
                if local_ms.is_file() and not local_ms.is_symlink():
                    try:
                        ms_size = os.stat(local_ms).st_size
                    except OSError:
                        ms_size = 0
                    prev_s = s_next.get(rid)
                    if prev_s is None or ms_size != prev_s:
                        try:
                            part = runs_view.model_stream(rid, hosts, prev_s)
                            s_next[rid] = part.get("next", 0)
                            if part.get("events") or part.get("reset"):
                                _send(handler, format_sse("token", {"run_id": rid, **part}))
                                sent_any = True
                        except (OSError, ValueError):
                            pass
                elif rid not in finished_runs and now - last_remote_stream[rid] >= REMOTE_STREAM_EVERY_S:
                    last_remote_stream[rid] = now
                    try:
                        part = runs_view.model_stream(rid, hosts, s_next.get(rid))
                        if not part.get("missing"):
                            prev_s = s_next.get(rid)
                            s_next[rid] = part.get("next", 0)
                            if part.get("events") or part.get("reset") or (prev_s is None and part.get("size")):
                                _send(handler, format_sse("token", {"run_id": rid, **part}))
                                sent_any = True
                    except (OSError, ValueError):
                        pass

            if sent_any:
                last_sent = now
            elif now - last_sent >= HEARTBEAT_S:
                _send(handler, b": keepalive\n\n")
                last_sent = now

            time.sleep(TICK_S)
    except (BrokenPipeError, ConnectionResetError, OSError):
        return
