#!/usr/bin/env python3
"""Check the OpenCode wiring of a search run with the real `opencode` binary, but no model, no keys and no network:

  python3 selftests/runner/opencode_search_check.py        (PATH must find opencode; on a strix host prepend
                                                             $HOME/.local/share/mise/shims)

It starts, all on 127.0.0.1 and in a temporary HOME (the user's OpenCode config, data and background service are
not touched; OpenCode runs with --standalone):
  - fake provider APIs (selftests/runner/search_fakes.py) and runner/egress.py --search on a /tmp socket folder;
  - a fake OpenAI-compatible model server that answers the first turn with one websearch_web_search tool call and
    the second with "done";
  - `opencode run` with exactly the per-run opencode.json and argv the opencode adapter builds for local/q.
PASS needs: the tool list OpenCode sends to the model has websearch_web_search and websearch_web_fetch and neither
built-in webfetch nor websearch; the tool call completes; the gateway logs it. Verified with OpenCode 2.3.2 on the
Mac on 2026-11-25; not yet run against 2.4.1 on the hosts. No GPU, no tokens; safe while benchmarks run.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(HERE)]
from runner import harnesses, search  # noqa: E402
from search_fakes import FakeEnv, Gate  # noqa: E402

SEEN = []


def chunk(delta, finish=None):
    return "data: " + json.dumps({"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": "q",
                                  "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}) + "\n\n"


class Model(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):   # /v1/models
        body = json.dumps({"object": "list", "data": [{"id": "q", "object": "model"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        tools = [t.get("function", t).get("name") for t in req.get("tools") or []]
        answered = any(m.get("role") == "tool" for m in req.get("messages", []))
        SEEN.append({"tools": tools, "tool_result": next((str(m.get("content"))[:300] for m in req["messages"]
                                                          if m.get("role") == "tool"), None)})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        if "websearch_web_search" in tools and not answered:
            call = {"index": 0, "id": "call_1", "type": "function",
                    "function": {"name": "websearch_web_search", "arguments": json.dumps({"query": "golf drift"})}}
            out = chunk({"role": "assistant", "tool_calls": [call]}) + chunk({}, "tool_calls")
        else:
            out = chunk({"role": "assistant", "content": "done"}) + chunk({}, "stop")
        self.wfile.write((out + "data: [DONE]\n\n").encode())


def main():
    model = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    with FakeEnv(), tempfile.TemporaryDirectory() as tmp:
        home, work = Path(tmp) / "home", Path(tmp) / "work"
        (home / ".config/opencode").mkdir(parents=True)
        work.mkdir()
        gate = Gate(Path(tmp) / "search")
        try:
            ctx = {"run_id": "oc-check", "model": "local/q", "budget_s": 600, "host": socket.gethostname(),
                   "local": {"preset": "q", "port": 18090, "ctx": 65536}, "proxy": None,
                   "base_url": f"http://127.0.0.1:{model.server_address[1]}/v1",
                   "search": search.ctx_entry(search.parse(True), gate.sock, str(ROOT / "tools/websearch_mcp.py"))}
            ad = harnesses.get("opencode")
            ad.check(ctx)
            (home / ".config/opencode/opencode.json").write_text(ad.files(ctx)["opencode.json"])
            argv = [a if a != "{PROMPT_TEXT}" else "Search the web for golf drift, then say done." for a in ad.command(ctx)]
            version = subprocess.run(["opencode", "--version"], capture_output=True, text=True).stdout.strip()
            out = subprocess.run(argv, cwd=work, env={"PATH": os.environ["PATH"], "HOME": str(home)},
                                 capture_output=True, text=True, timeout=300)
        finally:
            gate.stop()
            model.shutdown()
        log = gate.log.read_text()
    events = [json.loads(l) for l in out.stdout.splitlines() if l.startswith("{")]
    calls = [e["part"] for e in events if e.get("type") == "tool_use"]
    tools = SEEN[0]["tools"] if SEEN else []
    checks = {
        "opencode exited 0": out.returncode == 0,
        "model saw websearch_web_search and websearch_web_fetch": {"websearch_web_search", "websearch_web_fetch"} <= set(tools),
        "built-in webfetch/websearch not offered": not {"webfetch", "websearch"} & set(tools),
        "tool call completed": any(c.get("tool") == "websearch_web_search" and c["state"]["status"] == "completed"
                                   for c in calls),
        "model got the results": bool(SEEN[1:] and "Result 1" in (SEEN[1]["tool_result"] or "")),
        "gateway logged it": "web_search golf%20drift ok:exa" in log,
    }
    print(f"{version}; tools offered: {', '.join(tools) or '(no model request)'}")
    for name, ok in checks.items():
        print(f"  {'ok  ' if ok else 'FAIL'} {name}")
    if not all(checks.values()):
        print(out.stdout[-2000:], out.stderr[-2000:], log, sep="\n")
    print("PASS" if all(checks.values()) else "FAIL")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
