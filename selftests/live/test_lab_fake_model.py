#!/usr/bin/env python3
"""lab_fake_model: one scripted tool call in each protocol, then "done" once a tool result comes back."""
import json
import sys
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import lab_fake_model as fake  # noqa: E402

BASH = {"type": "object", "properties": {"command": {"type": "string"}, "description": {"type": "string"}},
        "required": ["command", "description"]}
WRITE = {"type": "object", "properties": {"file_path": {"type": "string"}, "content": {"type": "string"}},
         "required": ["file_path", "content"]}


class FakeModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), fake.Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def post(self, path, body):
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read().decode()

    def sse(self, text):
        return [json.loads(l[6:]) for l in text.splitlines() if l.startswith("data: ") and l != "data: [DONE]"]

    def test_chat_tool_call_then_done(self):
        tools = [{"type": "function", "function": {"name": "bash", "parameters": BASH}}]
        out = json.loads(self.post("/v1/chat/completions", {"model": "m", "messages": [{"role": "user", "content": "x"}], "tools": tools}))
        call = out["choices"][0]["message"]["tool_calls"][0]["function"]
        self.assertEqual(call["name"], "bash")
        args = json.loads(call["arguments"])
        self.assertEqual(args["command"], fake.SHELL_CMD)
        self.assertTrue(args["description"])   # required strings are filled
        chunks = self.sse(self.post("/v1/chat/completions", {"model": "m", "stream": True, "tools": tools,
                                                             "messages": [{"role": "user", "content": "x"}]}))
        self.assertEqual(chunks[-1]["choices"][0]["finish_reason"], "tool_calls")
        done = json.loads(self.post("/v1/chat/completions", {"model": "m", "tools": tools, "messages": [
            {"role": "user", "content": "x"}, {"role": "tool", "tool_call_id": "call_lab1", "content": ""}]}))
        self.assertEqual(done["choices"][0]["message"]["content"], "done")

    def test_write_tool_uses_the_stated_cwd(self):
        tools = [{"type": "function", "function": {"name": "write", "parameters": WRITE}}]
        out = json.loads(self.post("/v1/chat/completions", {"model": "m", "tools": tools, "messages": [
            {"role": "system", "content": "Working directory: /tmp/lab-x1"}, {"role": "user", "content": "x"}]}))
        args = json.loads(out["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"])
        self.assertEqual(args, {"file_path": "/tmp/lab-x1/hello.txt", "content": "lab ok"})

    def test_responses_stream_and_array_command(self):
        tools = [{"type": "function", "name": "shell", "parameters": {"type": "object", "properties": {
            "command": {"type": "array", "items": {"type": "string"}}}, "required": ["command"]}}]
        events = self.sse(self.post("/v1/responses", {"model": "m", "stream": True, "tools": tools, "input": "x"}))
        self.assertEqual(events[0]["type"], "response.created")
        self.assertEqual(events[-1]["type"], "response.completed")
        item = events[-1]["response"]["output"][0]
        self.assertEqual(item["type"], "function_call")
        self.assertEqual(json.loads(item["arguments"])["command"], ["bash", "-lc", fake.SHELL_CMD])
        after = self.sse(self.post("/v1/responses", {"model": "m", "stream": True, "tools": tools, "input": [
            {"type": "function_call_output", "call_id": "call_lab1", "output": ""}]}))
        self.assertEqual(after[-1]["response"]["output"][0]["content"][0]["text"], "done")

    def test_messages_tool_use(self):
        tools = [{"name": "Bash", "input_schema": BASH}]
        events = self.sse(self.post("/v1/messages", {"model": "m", "stream": True, "tools": tools, "max_tokens": 10,
                                                     "messages": [{"role": "user", "content": "x"}]}))
        self.assertEqual([e["type"] for e in events][:2], ["message_start", "content_block_start"])
        self.assertEqual(events[1]["content_block"]["name"], "Bash")
        self.assertEqual(json.loads(events[2]["delta"]["partial_json"])["command"], fake.SHELL_CMD)
        self.assertEqual(events[4]["delta"]["stop_reason"], "tool_use")
        body = json.loads(self.post("/v1/messages", {"model": "m", "tools": tools, "max_tokens": 10, "messages": [
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_lab1", "content": ""}]}]}))
        self.assertEqual(body["content"][0], {"type": "text", "text": "done"})

    def test_no_tools_is_plain_text(self):
        out = json.loads(self.post("/v1/chat/completions", {"model": "m", "messages": [{"role": "user", "content": "title?"}]}))
        self.assertEqual(out["choices"][0]["message"]["content"], "ok")


if __name__ == "__main__":
    unittest.main()
