#!/usr/bin/env python3
"""A fake model server for testing coding CLIs without a GPU (scripts/lab-cli-smoke.py --fake).

It answers like the lab router on 127.0.0.1 in all three protocols the lab serves: OpenAI Chat Completions, OpenAI
Responses (Codex) and Anthropic Messages (Claude Code), streamed or not. Its whole behaviour is one scripted job:

  1. a request that offers tools and has no tool result yet gets ONE tool call that creates hello.txt containing
     "lab ok" (a shell tool if the CLI offers one, else a write tool, with arguments built from the tool's schema);
  2. a request that carries a tool result gets the text "done";
  3. anything else (titles, summaries) gets the text "ok".

So a CLI passes only if it sends tools, runs the call it gets back, and returns the result: the same loop a real
model drives. Every request is logged as one JSON line (path, tools offered, what was answered) for diagnosis.

  python3 lab_fake_model.py [--port 18150] [--log FILE]
"""
import argparse
import json
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODELS = ["halogen-qwen3.8-flash-next", "glm-flash-fast", "libstrix-inkling2-mini", "qwen27b-q8", "dsv41"]
CONTENT = "lab ok"
SHELL_CMD = f"printf '{CONTENT}' > hello.txt"
PATH_KEYS = ("filePath", "file_path", "path", "filename", "absolute_path", "file")
TEXT_KEYS = ("content", "contents", "text", "file_text", "data")
CMD_KEYS = ("command", "cmd", "commands", "script")
LOG = None


# ---- choosing and filling a tool -------------------------------------------------------------------------------

def tools_of(req, kind):
    """[(name, schema, style)] offered by the request; style is "function" or "custom" (a Responses freeform tool)."""
    out = []
    for t in req.get("tools") or []:
        if kind == "chat" and t.get("type") == "function":
            f = t.get("function") or {}
            out.append((f.get("name", ""), f.get("parameters") or {}, "function"))
        elif kind == "responses" and t.get("type") in ("function", "custom"):
            out.append((t.get("name", ""), t.get("parameters") or {}, t["type"]))
        elif kind == "messages" and t.get("name"):
            out.append((t["name"], t.get("input_schema") or {}, "function"))
    return out


def cwd_hint(req):
    """The working directory a CLI states in its system prompt, if any (write tools often want an absolute path)."""
    text = json.dumps(req)
    m = re.search(r"(?i)(?:working directory|current directory|cwd|workdir)[^/]{0,40}(/[^\s\"'<>\\]+)", text)
    return m.group(1).rstrip(".,;:)") if m else None


def fill(schema, mode, req):
    """Arguments for a shell or write tool, following the schema's own property names and types."""
    props = schema.get("properties") or {}
    required = schema.get("required") or []
    args = {}
    for key, spec in props.items():
        typ = spec.get("type") if isinstance(spec, dict) else None
        if mode == "shell" and key in CMD_KEYS:
            args[key] = ["bash", "-lc", SHELL_CMD] if typ == "array" else SHELL_CMD
        elif mode == "write" and key in PATH_KEYS:
            base = cwd_hint(req)
            args[key] = f"{base}/hello.txt" if base else "hello.txt"
        elif mode == "write" and key in TEXT_KEYS:
            args[key] = CONTENT
        elif key in required:
            args[key] = {"integer": 60000, "number": 60000, "boolean": False, "array": [],
                         "object": {}}.get(typ, "create hello.txt")
    return args


def choose(tools, req):
    """(name, args or freeform input, style), or None when no usable tool is offered."""
    def has(schema, keys):
        return any(k in (schema.get("properties") or {}) for k in keys)
    shells = [t for t in tools if re.search(r"(?i)shell|bash|exec|terminal|run_command", t[0]) and has(t[1], CMD_KEYS)]
    writes = [t for t in tools if re.search(r"(?i)write|create_file", t[0]) and has(t[1], PATH_KEYS) and has(t[1], TEXT_KEYS)]
    if shells:
        name, schema, style = shells[0]
        return name, fill(schema, "shell", req), style
    if writes:
        name, schema, style = writes[0]
        return name, fill(schema, "write", req), style
    patch = [t for t in tools if t[2] == "custom" and "patch" in t[0]]
    if patch:   # Codex's freeform apply_patch
        return patch[0][0], f"*** Begin Patch\n*** Add File: hello.txt\n+{CONTENT}\n*** End Patch\n", "custom"
    return None


def has_tool_result(req, kind):
    if kind == "chat":
        return any(m.get("role") == "tool" for m in req.get("messages") or [])
    if kind == "responses":
        items = req.get("input") if isinstance(req.get("input"), list) else []
        return any(isinstance(i, dict) and i.get("type") in ("function_call_output", "custom_tool_call_output") for i in items)
    for m in req.get("messages") or []:
        if isinstance(m.get("content"), list) and any(b.get("type") == "tool_result" for b in m["content"] if isinstance(b, dict)):
            return True
    return False


def decide(req, kind):
    tools = tools_of(req, kind)
    if has_tool_result(req, kind):
        return ("text", "done", None), [t[0] for t in tools]
    pick = choose(tools, req) if tools else None
    return (("call", pick, None) if pick else ("text", "ok", None)), [t[0] for t in tools]


# ---- the three wire formats ----------------------------------------------------------------------------------

def usage(kind):
    if kind == "messages":
        return {"input_tokens": 100, "output_tokens": 10}
    if kind == "responses":
        return {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110,
                "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}}
    return {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110}


def chat_body(model, answer, stream):
    kind, val, _ = answer
    now = int(time.time())
    if kind == "call":
        name, args, _style = val
        call = {"index": 0, "id": "call_lab1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
        if not stream:
            return {"id": "chatcmpl-lab", "object": "chat.completion", "created": now, "model": model, "usage": usage("chat"),
                    "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {"role": "assistant", "content": None,
                                                                                         "tool_calls": [{k: v for k, v in call.items() if k != "index"}]}}]}
        return [{"choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [call]}, "finish_reason": None}]},
                {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": usage("chat")}]
    if not stream:
        return {"id": "chatcmpl-lab", "object": "chat.completion", "created": now, "model": model, "usage": usage("chat"),
                "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": val}}]}
    return [{"choices": [{"index": 0, "delta": {"role": "assistant", "content": val}, "finish_reason": None}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": usage("chat")}]


def responses_item(answer):
    kind, val, _ = answer
    if kind == "call":
        name, args, style = val
        if style == "custom":
            return {"type": "custom_tool_call", "id": "ctc_lab1", "call_id": "call_lab1", "name": name, "input": args, "status": "completed"}
        return {"type": "function_call", "id": "fc_lab1", "call_id": "call_lab1", "name": name, "arguments": json.dumps(args), "status": "completed"}
    return {"type": "message", "id": "msg_lab1", "role": "assistant", "status": "completed",
            "content": [{"type": "output_text", "text": val, "annotations": []}]}


def responses_events(model, answer):
    item = responses_item(answer)
    base = {"id": "resp_lab1", "object": "response", "created_at": int(time.time()), "model": model}
    ev = [("response.created", {"response": {**base, "status": "in_progress", "output": []}})]
    started = dict(item, status="in_progress")
    if item["type"] == "message":
        started["content"] = []
    elif item["type"] == "function_call":
        started["arguments"] = ""
    else:
        started["input"] = ""
    ev.append(("response.output_item.added", {"output_index": 0, "item": started}))
    if item["type"] == "message":
        text = item["content"][0]["text"]
        part = {"type": "output_text", "text": "", "annotations": []}
        ev += [("response.content_part.added", {"item_id": item["id"], "output_index": 0, "content_index": 0, "part": part}),
               ("response.output_text.delta", {"item_id": item["id"], "output_index": 0, "content_index": 0, "delta": text}),
               ("response.output_text.done", {"item_id": item["id"], "output_index": 0, "content_index": 0, "text": text}),
               ("response.content_part.done", {"item_id": item["id"], "output_index": 0, "content_index": 0,
                                               "part": dict(part, text=text)})]
    elif item["type"] == "function_call":
        ev += [("response.function_call_arguments.delta", {"item_id": item["id"], "output_index": 0, "delta": item["arguments"]}),
               ("response.function_call_arguments.done", {"item_id": item["id"], "output_index": 0, "arguments": item["arguments"]})]
    else:
        ev += [("response.custom_tool_call_input.delta", {"item_id": item["id"], "output_index": 0, "delta": item["input"]}),
               ("response.custom_tool_call_input.done", {"item_id": item["id"], "output_index": 0, "input": item["input"]})]
    ev += [("response.output_item.done", {"output_index": 0, "item": item}),
           ("response.completed", {"response": {**base, "status": "completed", "output": [item], "usage": usage("responses")}})]
    return [(name, dict(data, type=name, sequence_number=i)) for i, (name, data) in enumerate(ev)]


def messages_block(answer):
    kind, val, _ = answer
    if kind == "call":
        name, args, _style = val
        return {"type": "tool_use", "id": "toolu_lab1", "name": name, "input": args}, "tool_use"
    return {"type": "text", "text": val}, "end_turn"


def messages_events(model, answer):
    block, stop = messages_block(answer)
    msg = {"id": "msg_lab1", "type": "message", "role": "assistant", "model": model, "content": [],
           "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 100, "output_tokens": 1}}
    start = dict(block, input={}) if block["type"] == "tool_use" else dict(block, text="")
    delta = ({"type": "input_json_delta", "partial_json": json.dumps(block["input"])} if block["type"] == "tool_use"
             else {"type": "text_delta", "text": block["text"]})
    ev = [("message_start", {"message": msg}), ("content_block_start", {"index": 0, "content_block": start}),
          ("content_block_delta", {"index": 0, "delta": delta}), ("content_block_stop", {"index": 0}),
          ("message_delta", {"delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 10}}),
          ("message_stop", {})]
    return [(name, dict(data, type=name)) for name, data in ev]


# ---- server --------------------------------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_sse(self, events):
        """events: [(event name or None, data dict or "[DONE]")]."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        for name, data in events:
            chunk = (f"event: {name}\n" if name else "") + "data: " + (data if isinstance(data, str) else json.dumps(data)) + "\n\n"
            self.wfile.write(chunk.encode())
            self.wfile.flush()

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/v1/models", "/models"):
            return self.send_json({"object": "list", "data": [{"id": m, "object": "model", "owned_by": "lab-fake",
                                                               "context_length": 131072} for m in MODELS]})
        if path == "/health":
            return self.send_json({"fake": True, "models": MODELS, "boxes": {}, "busy": []})
        self.send_json({"error": {"message": f"fake model: no GET {path}"}}, 404)

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            req = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except ValueError:
            return self.send_json({"error": {"message": "not JSON"}}, 400)
        model = req.get("model") or MODELS[0]
        stream = bool(req.get("stream"))
        if path.endswith(("/count_tokens", "/input_tokens")):
            return self.send_json({"input_tokens": 100, "object": "response.input_tokens"})
        kind = {"/v1/chat/completions": "chat", "/chat/completions": "chat", "/v1/responses": "responses",
                "/responses": "responses", "/v1/messages": "messages"}.get(path)
        if not kind:
            return self.send_json({"error": {"message": f"fake model: no POST {path}"}}, 404)
        answer, offered = decide(req, kind)
        if LOG:
            with open(LOG, "a") as f:
                f.write(json.dumps({"t": round(time.time(), 1), "path": path, "stream": stream, "model": model,
                                    "tools": offered, "answer": answer[0], "tool": answer[1][0] if answer[0] == "call" else None,
                                    "args": answer[1][1] if answer[0] == "call" else answer[1]}) + "\n")
        if kind == "chat":
            body = chat_body(model, answer, stream)
            if not stream:
                return self.send_json(body)
            base = {"id": "chatcmpl-lab", "object": "chat.completion.chunk", "created": int(time.time()), "model": model}
            return self.send_sse([(None, dict(base, **c)) for c in body] + [(None, "[DONE]")])
        if kind == "responses":
            events = responses_events(model, answer)
            return self.send_sse(events) if stream else self.send_json(events[-1][1]["response"])
        events = messages_events(model, answer)
        if stream:
            return self.send_sse(events)
        block, stop = messages_block(answer)
        msg = dict(events[0][1]["message"], content=[block], stop_reason=stop, usage={"input_tokens": 100, "output_tokens": 10})
        return self.send_json(msg)


def main():
    global LOG
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=18150)
    ap.add_argument("--log")
    a = ap.parse_args()
    LOG = a.log
    server = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    server.daemon_threads = True
    sys.stderr.write(f"lab fake model on 127.0.0.1:{a.port}\n")
    server.serve_forever()


if __name__ == "__main__":
    main()
