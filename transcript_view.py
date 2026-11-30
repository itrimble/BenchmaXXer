"""Turn one raw transcript line into short, readable events for the live session view.

The runner keeps each harness's stdout and stderr as runs/<run-id>/transcript.jsonl, already scrubbed of secrets.
OpenCode, Claude Code, Codex, Grok, MCode, Antigravity and dsh print one JSON event per line; stderr, warnings and
anything else are plain text. normalize() returns a list of events, each a small dict:

    {"k": "thinking" | "text" | "tool" | "result" | "delta" | "step" | "error" | "status" | "event" | "raw", ...}

    tool    {"name", "id", "summary", "args" (compact JSON, capped), "status", "output"?}   a tool call
    result  {"id", "text", "status"?}                                                         a tool's result
    delta   {"channel": "think"|"text"|"tool"|"tool_start"|"done", "text", "tool"?}          in-flight token delta
    step    {"text"}                                                                          turn or step marks
    others  {"text"}

Long text is cut to a cap and the event says so ("cut": original length). Nothing here is rendered as HTML: the
page writes every field with textContent.
"""
import json

TEXT_MAX, OUTPUT_MAX, ARGS_MAX, SUMMARY_MAX = 6000, 4000, 2000, 240
SUMMARY_KEYS = ("command", "cmd", "file_path", "filePath", "path", "pattern", "url", "query", "description", "prompt")


def cap(value, limit):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return (text, None) if len(text) <= limit else (text[:limit], len(text))


def put(event, key, value, limit):
    text, cut = cap(value if value is not None else "", limit)
    event[key] = text
    if cut:
        event["cut"] = cut
    return event


def summarize(args):
    if isinstance(args, dict):
        for key in SUMMARY_KEYS:
            if isinstance(args.get(key), str) and args[key].strip():
                return " ".join(args[key].split())[:SUMMARY_MAX]
        return cap(args, SUMMARY_MAX)[0]
    if isinstance(args, str):
        return " ".join(args.split())[:SUMMARY_MAX]
    return ""


def tool(name, call_id, args, status=None, output=None):
    event = {"k": "tool", "name": str(name or "tool")[:80], "id": str(call_id or "")[:120], "summary": summarize(args),
             "args": cap(args if args is not None else {}, ARGS_MAX)[0]}
    if status:
        event["status"] = str(status)[:40]
    if output is not None:
        text, cut = cap(output, OUTPUT_MAX)
        event["output"] = text
        if cut:
            event["output_cut"] = cut
    return event


def result(call_id, output, status=None):
    event = put({"k": "result", "id": str(call_id or "")[:120]}, "text", output, OUTPUT_MAX)
    if status:
        event["status"] = str(status)[:40]
    return event


def text_of(content):
    """Claude/Anthropic content: a string or a list of blocks with text."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(block.get("text", "") if isinstance(block, dict) else str(block) for block in content)
    return "" if content is None else json.dumps(content, ensure_ascii=False)


def opencode(obj):
    part = obj.get("part") if isinstance(obj.get("part"), dict) else {}
    kind = obj.get("type")
    if kind == "text":
        return [put({"k": "text"}, "text", part.get("text", ""), TEXT_MAX)]
    if kind == "reasoning":
        return [put({"k": "thinking"}, "text", part.get("text", ""), TEXT_MAX)]
    if kind == "tool_use":
        st = part.get("state") if isinstance(part.get("state"), dict) else {}
        return [tool(part.get("tool"), part.get("callID") or part.get("id"), st.get("input"), st.get("status"),
                     st.get("output") if "output" in st else st.get("error"))]
    if kind == "step_start":
        return [{"k": "step", "text": "step started"}]
    if kind == "step_finish":
        tokens = part.get("tokens") if isinstance(part.get("tokens"), dict) else {}
        bits = [f"{key} {tokens[key]}" for key in ("input", "output", "reasoning") if tokens.get(key) is not None]
        return [{"k": "step", "text": "step finished" + (f" ({part.get('reason')})" if part.get("reason") else "")
                 + (": " + ", ".join(bits) + " tokens" if bits else "")}]
    if kind in ("error", "retry"):
        err = obj.get("error") if isinstance(obj.get("error"), dict) else {}
        prefix = f"retry {obj.get('attempt')}: " if kind == "retry" else ""
        return [put({"k": "error"}, "text", prefix + str(err.get("message") or obj.get("error") or obj), TEXT_MAX)]
    return None


def claude(obj):
    kind = obj.get("type")
    if kind == "stream_event":
        ev = obj.get("event") if isinstance(obj.get("event"), dict) else {}
        etype = ev.get("type")
        if etype == "content_block_delta":
            delta = ev.get("delta") if isinstance(ev.get("delta"), dict) else {}
            dtype = delta.get("type")
            if dtype == "thinking_delta" and isinstance(delta.get("thinking"), str):
                return [{"k": "delta", "channel": "think", "text": delta["thinking"][:TEXT_MAX]}]
            if dtype == "text_delta" and isinstance(delta.get("text"), str):
                return [{"k": "delta", "channel": "text", "text": delta["text"][:TEXT_MAX]}]
            if dtype == "input_json_delta" and isinstance(delta.get("partial_json"), str):
                return [{"k": "delta", "channel": "tool", "text": delta["partial_json"][:TEXT_MAX]}]
        elif etype == "content_block_start":
            blk = ev.get("content_block") if isinstance(ev.get("content_block"), dict) else {}
            if blk.get("type") == "tool_use" and isinstance(blk.get("name"), str):
                return [{"k": "delta", "channel": "tool_start", "tool": blk["name"][:80], "text": ""}]
        elif etype == "message_stop":
            return [{"k": "delta", "channel": "done", "text": ""}]
        return []
    if kind == "system":
        return [{"k": "status", "text": f"system: {obj.get('subtype', '')}"[:SUMMARY_MAX]}]
    if kind == "result":
        bits = [f"{obj.get('subtype', '')}", f"turns {obj.get('num_turns')}"]
        return [put({"k": "status"}, "text", "result: " + ", ".join(bits) + ("\n\n" + obj["result"] if isinstance(obj.get("result"), str) else ""), TEXT_MAX)]
    message = obj.get("message") if isinstance(obj.get("message"), dict) else {}
    events = []
    for block in message.get("content") if isinstance(message.get("content"), list) else []:
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype == "text":
            events.append(put({"k": "text"}, "text", block.get("text", ""), TEXT_MAX))
        elif btype in ("thinking", "redacted_thinking"):
            events.append(put({"k": "thinking"}, "text", block.get("thinking") or "(redacted thinking)", TEXT_MAX))
        elif btype in ("tool_use", "server_tool_use"):
            events.append(tool(block.get("name"), block.get("id"), block.get("input")))
        elif btype == "tool_result":
            events.append(result(block.get("tool_use_id"), text_of(block.get("content")), "error" if block.get("is_error") else None))
    return events or None


def codex(obj):
    kind = obj.get("type", "")
    if kind in ("thread.started", "turn.started"):
        return [{"k": "step", "text": kind.replace(".", " ")}]
    if kind == "turn.completed":
        usage = obj.get("usage") if isinstance(obj.get("usage"), dict) else {}
        return [{"k": "step", "text": f"turn completed: input {usage.get('input_tokens')}, output {usage.get('output_tokens')} tokens"}]
    if kind in ("error", "turn.failed"):
        err = obj.get("error") if isinstance(obj.get("error"), dict) else {}
        return [put({"k": "error"}, "text", obj.get("message") or err.get("message") or obj, TEXT_MAX)]
    item = obj.get("item") if isinstance(obj.get("item"), dict) else None
    if item is None:
        return None
    itype, done = item.get("type"), kind == "item.completed"
    if itype == "reasoning":
        return [put({"k": "thinking"}, "text", item.get("text", ""), TEXT_MAX)] if done else []
    if itype == "agent_message":
        return [put({"k": "text"}, "text", item.get("text", ""), TEXT_MAX)] if done else []
    if itype == "command_execution":
        if not done:
            return [tool("exec", item.get("id"), {"command": item.get("command", "")}, item.get("status"))]
        return [result(item.get("id"), item.get("aggregated_output", ""), f"exit {item.get('exit_code')}")]
    if itype == "file_change":
        changes = item.get("changes") if isinstance(item.get("changes"), list) else []
        listed = ", ".join(f"{c.get('kind')} {c.get('path')}" for c in changes if isinstance(c, dict))
        return [tool("file_change", item.get("id"), {"path": listed or "(no paths)"}, item.get("status"))] if done else []
    if itype in ("mcp_tool_call", "web_search", "todo_list"):
        return [tool(itype, item.get("id"), item.get("arguments") or item.get("query") or item.get("items") or {}, item.get("status"))] if done else []
    return [put({"k": "event"}, "text", f"{itype}: " + cap(item, SUMMARY_MAX)[0], TEXT_MAX)] if done else []


def generic_stream(obj):
    """Normalizer for Grok (`streaming-json`), MCode (`stream-json`), Antigravity (`stream-json`) and dsh."""
    kind = obj.get("type") or obj.get("event")
    if kind in ("thinking", "reasoning", "thought"):
        return [put({"k": "thinking"}, "text", obj.get("text") or obj.get("thinking") or obj.get("content") or "", TEXT_MAX)]
    if kind in ("thinking_delta", "reasoning_delta"):
        return [{"k": "delta", "channel": "think", "text": str(obj.get("delta") or obj.get("text") or "")[:TEXT_MAX]}]
    if kind in ("text_delta", "content_delta", "delta"):
        txt = obj.get("delta") if isinstance(obj.get("delta"), str) else (obj.get("text") or obj.get("content") or "")
        return [{"k": "delta", "channel": "text", "text": str(txt)[:TEXT_MAX]}] if txt else []
    if kind in ("text", "message", "assistant", "assistant_message", "response"):
        body = obj.get("text") or text_of(obj.get("content")) or text_of((obj.get("message") or {}).get("content") if isinstance(obj.get("message"), dict) else None)
        if body:
            return [put({"k": "text"}, "text", body, TEXT_MAX)]
        return None
    if kind in ("tool_call", "tool_use", "function_call"):
        name = obj.get("tool") or obj.get("name") or (obj.get("function") or {}).get("name")
        cid = obj.get("callId") or obj.get("call_id") or obj.get("id")
        args = obj.get("input") if "input" in obj else (obj.get("arguments") if "arguments" in obj else obj.get("args"))
        return [tool(name, cid, args, obj.get("status"), obj.get("output"))]
    if kind in ("tool_result", "function_result"):
        cid = obj.get("callId") or obj.get("call_id") or obj.get("tool_use_id") or obj.get("id")
        out = obj.get("result") if "result" in obj else (obj.get("output") if "output" in obj else obj.get("content", obj.get("error", "")))
        return [result(cid, text_of(out) if isinstance(out, list) else out, obj.get("status") or ("error" if obj.get("is_error") else None))]
    if kind in ("error", "fatal"):
        err = obj.get("error")
        msg = err.get("message") if isinstance(err, dict) else (obj.get("message") or err or obj)
        return [put({"k": "error"}, "text", str(msg), TEXT_MAX)]
    if kind == "status":
        return [{"k": "status", "text": " ".join(f"{k} {v}" for k, v in obj.items() if k != "type")[:SUMMARY_MAX]}]
    if kind in ("session", "init", "start"):
        return [{"k": "status", "text": f"{kind} started"}]
    if kind in ("done", "complete", "completed", "finish"):
        return [{"k": "step", "text": f"{kind}"}]
    return None


def normalize_stream_line(line):
    """Normalize one line from model_stream.jsonl (written by egress.py's SseTap)."""
    stripped = line.strip()
    if not stripped:
        return None
    try:
        obj = json.loads(stripped)
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    k = obj.get("k")
    if k in ("think", "text", "tool"):
        text = obj.get("d")
        if not isinstance(text, str) or not text:
            return None
        ev = {"k": "delta", "channel": k, "text": text[:TEXT_MAX], "req": obj.get("req"), "t": obj.get("t")}
        if obj.get("tool"):
            ev["tool"] = str(obj["tool"])[:80]
        return ev
    if k == "tool_start":
        return {"k": "delta", "channel": "tool_start", "tool": str(obj.get("tool") or "tool")[:80], "text": "", "req": obj.get("req"), "t": obj.get("t")}
    if k in ("done", "finish"):
        ev = {"k": "delta", "channel": "done", "text": "", "req": obj.get("req"), "t": obj.get("t")}
        for field in ("reason", "prompt_per_second", "predicted_per_second", "prompt_n", "predicted_n"):
            if field in obj:
                ev[field] = obj[field]
        return ev
    if k == "capped":
        return {"k": "delta", "channel": "capped", "text": "Live stream log reached size cap.", "t": obj.get("t")}
    return None


def normalize(line):
    """One transcript line (str) -> a list of events. Never raises."""
    stripped = line.strip()
    if not stripped:
        return []
    try:
        obj = json.loads(stripped) if stripped.startswith("{") else None
    except ValueError:
        obj = None
    if not isinstance(obj, dict):
        return [put({"k": "raw"}, "text", stripped, TEXT_MAX)]
    if "bench_segment" in obj:
        return [{"k": "step", "text": f"resumed segment {obj.get('bench_segment')}: {obj.get('reason', '')} ({obj.get('detail', '')})".strip()[:SUMMARY_MAX]}]
    try:
        for parser in (opencode if isinstance(obj.get("part"), dict) or obj.get("sessionID") else None,
                       claude if obj.get("type") in ("system", "assistant", "user", "result", "stream_event") else None,
                       codex if "." in str(obj.get("type", "")) or isinstance(obj.get("item"), dict) or obj.get("type") == "error" else None,
                       generic_stream):
            if parser is None:
                continue
            events = parser(obj)
            if events is not None:
                return events
    except (AttributeError, TypeError, ValueError):
        pass
    return [put({"k": "event", "type": str(obj.get("type", ""))[:60]}, "text", stripped, ARGS_MAX)]
