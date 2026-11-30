#!/usr/bin/env python3
"""lab_router: model routing, the benchmarks-first refusal, and byte-for-byte streaming through a fake model server."""
import json
import socket
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import lab_router  # noqa: E402

STREAM = (b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","type":"function",'
          b'"function":{"name":"read","arguments":"{\\"path\\":"}}]}}]}\n\n'
          b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"\\"a.txt\\"}"}}]},'
          b'"finish_reason":"tool_calls"}]}\n\ndata: [DONE]\n\n')


class FakeModel(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    seen = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeModel.seen.append((self.path, body))
        if body.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()
            for part in STREAM.split(b"\n\n")[:-1]:
                self.wfile.write(part + b"\n\n")
                self.wfile.flush()
            return
        out = json.dumps({"model": body["model"], "choices": [{"message": {"role": "assistant", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "read", "arguments": "{}"}}]}, "finish_reason": "tool_calls"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class StubFleet:
    def __init__(self, data):
        self.data = data

    def snapshot(self, force=False):
        return self.data


def fleet(port, mode="bench", lock="", bench=()):
    return {"models": [{"id": "halogen-qwen3.8-flash-next", "host": "here", "port": port, "ctx": 262144, "engine": "Halogen"},
                       {"id": "glm-flash-fast", "host": "there", "port": 18083, "ctx": 131072, "engine": "llama.cpp"}],
            "boxes": {"here": {"online": True, "mode": mode, "lock": lock, "bench": list(bench)},
                      "there": {"online": True, "mode": "bench", "lock": "", "bench": []}}}


class RouterTest(unittest.TestCase):
    def setUp(self):
        self.model = serve(FakeModel)
        FakeModel.seen = []
        self.router = ThreadingHTTPServer(("127.0.0.1", 0), lab_router.Handler)
        self.router.daemon_threads = True
        self.router.fleet = StubFleet(fleet(self.model.server_port))
        self.router.flights = lab_router.Flights()
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        logp = mock.patch.object(lab_router, "LOG_PATH", Path(self.tmp.name) / "requests.jsonl")
        logp.start()
        self.addCleanup(logp.stop)
        self.addCleanup(self.tmp.cleanup)
        threading.Thread(target=self.router.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.router.server_port}"
        patch = mock.patch.object(lab_router, "local_name", return_value="here")
        patch.start()
        self.addCleanup(patch.stop)

    def tearDown(self):
        for s in (self.router, self.model):
            s.shutdown()
            s.server_close()

    def post(self, path, payload):
        req = urllib.request.Request(self.base + path, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_models_lists_what_is_running(self):
        with urllib.request.urlopen(self.base + "/v1/models", timeout=10) as r:
            ids = [m["id"] for m in json.load(r)["data"]]
        self.assertEqual(ids, ["halogen-qwen3.8-flash-next", "glm-flash-fast"])

    def test_tool_call_round_trip_and_prefix_name(self):
        code, body = self.post("/v1/chat/completions", {"model": "halogen", "messages": [], "tools": [{"type": "function"}]})
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["choices"][0]["finish_reason"], "tool_calls")
        path, sent = FakeModel.seen[-1]
        self.assertEqual((path, sent["model"]), ("/v1/chat/completions", "halogen-qwen3.8-flash-next"))
        self.assertEqual(sent["tools"], [{"type": "function"}])

    def test_stream_passes_through_byte_for_byte(self):
        code, body = self.post("/v1/chat/completions", {"model": "halogen-qwen3.8-flash-next", "stream": True, "messages": []})
        self.assertEqual(code, 200)
        self.assertEqual(body, STREAM)

    def test_not_running_and_unknown_routes(self):
        code, body = self.post("/v1/chat/completions", {"model": "gemma-4", "messages": []})
        self.assertEqual(code, 404)
        self.assertIn("not running", json.loads(body)["error"]["message"])
        code, _ = self.post("/v1/audio/speech", {"model": "halogen"})
        self.assertEqual(code, 404)
        self.assertEqual(FakeModel.seen, [])

    def test_responses_and_messages_pass_through(self):
        for path in ("/v1/responses", "/v1/messages"):
            code, _ = self.post(path, {"model": "halogen", "input": "hi"})
            self.assertEqual(code, 200)
            self.assertEqual(FakeModel.seen[-1][0], path)

    def test_benchmarks_come_first(self):
        self.router.fleet = StubFleet(fleet(self.model.server_port, lock="runner"))
        code, body = self.post("/v1/chat/completions", {"model": "halogen", "messages": []})
        self.assertEqual(code, 503)
        self.assertIn("coding mode", json.loads(body)["error"]["message"])
        # a bench container on the other box also refuses, unless this box is in coding mode
        busy_there = fleet(self.model.server_port)
        busy_there["boxes"]["there"]["bench"] = ["bench-run-1"]
        self.router.fleet = StubFleet(busy_there)
        self.assertEqual(self.post("/v1/chat/completions", {"model": "halogen", "messages": []})[0], 503)
        busy_there["boxes"]["here"]["mode"] = "regular"
        self.assertEqual(self.post("/v1/chat/completions", {"model": "halogen", "messages": []})[0], 200)
        self.assertEqual(len(FakeModel.seen), 1)

    def test_strixfold_lock_alone_is_not_a_benchmark(self):
        self.assertEqual(lab_router.benchmark_busy({"a": {"lock": "strixfold", "bench": []}, "b": {"lock": "", "bench": []}}), [])
        self.assertEqual(lab_router.benchmark_busy({"a": {"lock": "unknown", "bench": []}}), ["a"])

    def test_unreachable_box_is_offline_not_empty(self):
        failed = mock.Mock(returncode=255, stdout="", stderr="ian@x: Permission denied (publickey).\n")
        with mock.patch.object(lab_router.subprocess, "run", return_value=failed):
            with self.assertRaises(OSError) as err:
                lab_router.run_on("there", "true")
        self.assertIn("Permission denied", str(err.exception))
        data = fleet(self.model.server_port)
        data["models"] = data["models"][:1]
        data["boxes"]["there"] = {"online": False, "error": "OSError: there: Permission denied (publickey)."}
        self.router.fleet = StubFleet(data)
        code, body = self.post("/v1/chat/completions", {"model": "glm-flash-fast", "messages": []})
        self.assertEqual(code, 404)
        self.assertIn("cannot reach there", json.loads(body)["error"]["message"])

    def test_browser_pages_are_refused(self):
        def raw(headers, method="POST"):
            req = urllib.request.Request(self.base + "/v1/chat/completions", method=method, headers=headers,
                                         data=b'{"model": "halogen", "messages": []}' if method == "POST" else None)
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status
            except urllib.error.HTTPError as e:
                e.read()
                return e.code
        json_ct = {"Content-Type": "application/json"}
        self.assertEqual(raw({**json_ct, "Origin": "https://evil.example"}), 403)
        self.assertEqual(raw({**json_ct, "Host": "evil.example:%d" % self.router.server_port}), 403)
        self.assertEqual(raw({"Content-Type": "text/plain"}), 415)
        self.assertEqual(FakeModel.seen, [])
        self.assertEqual(raw(json_ct), 200)

    def test_only_the_boxes_a_benchmark_uses_are_refused(self):
        # a run on "there" whose model is on "there": coding on "here" goes through
        local_run = fleet(self.model.server_port)
        local_run["boxes"]["there"].update(lock="runner", model_host="there", bench=["bench-run-1"])
        self.router.fleet = StubFleet(local_run)
        self.assertEqual(self.post("/v1/chat/completions", {"model": "halogen", "messages": []})[0], 200)
        # a split run on "there" dialing the model on "here": refused
        split = fleet(self.model.server_port)
        split["boxes"]["there"].update(lock="runner", model_host="here", bench=["bench-run-1"])
        self.router.fleet = StubFleet(split)
        code, body = self.post("/v1/chat/completions", {"model": "halogen", "messages": []})
        self.assertEqual(code, 503)
        self.assertIn("using here", json.loads(body)["error"]["message"])
        self.assertEqual(lab_router.boxes_in_use({"a": {"lock": "matrix", "bench": []}, "b": {"lock": ""}}), {"a", "b"})

    def test_request_log_has_timing_tokens_and_client(self):
        req = urllib.request.Request(self.base + "/v1/chat/completions", headers={
            "Content-Type": "application/json", "User-Agent": "codex_exec/0.172.0 (Linux)"},
            data=json.dumps({"model": "halogen", "messages": []}).encode())
        with urllib.request.urlopen(req, timeout=10) as r:
            r.read()
        for _ in range(50):
            if lab_router.LOG_PATH.exists():
                break
            time.sleep(0.05)
        entry = json.loads(lab_router.LOG_PATH.read_text().splitlines()[-1])
        self.assertEqual((entry["client"], entry["model"], entry["status"]), ("codex", "halogen-qwen3.8-flash-next", 200))
        self.assertIsNotNone(entry["first_byte_s"])
        self.assertGreater(entry["request_bytes"], 0)

    def test_usage_and_flights(self):
        tail = b'data: {"usage":{"prompt_tokens":4211,"completion_tokens":37}}\n\ndata: [DONE]'
        self.assertEqual(lab_router.usage_of(tail), {"prompt_tokens": 4211, "completion_tokens": 37})
        anth = b'"usage":{"input_tokens":900,"output_tokens":1}} ... "usage":{"output_tokens":55}}'
        self.assertEqual(lab_router.usage_of(anth), {"prompt_tokens": 900, "completion_tokens": 55})
        f = lab_router.Flights()
        k1, ahead1 = f.start("m", "h", "codex", "/v1/responses")
        k2, ahead2 = f.start("m", "h", "opencode", "/v1/chat/completions")
        self.assertEqual((ahead1, [a["client"] for a in ahead2]), ([], ["codex"]))
        self.assertEqual(len(f.snapshot()), 2)
        f.end(k1); f.end(k2)
        self.assertEqual(f.snapshot(), [])

    def test_parse_state_model_host(self):
        st = lab_router.parse_state('LOCK {"owner": "runner", "model_host": "strix2"}\nBENCH x \n')
        self.assertEqual(st["model_host"], "strix2")
        self.assertIsNone(lab_router.parse_state('LOCK {"owner": "runner", "model_host": "$(rm -rf)"}\n')["model_host"])

    def test_parse_state(self):
        st = lab_router.parse_state('LOCK {"owner": "runner", "run_id": "x"}\nBENCH bench-run-abc \n')
        self.assertEqual((st["lock"], st["bench"]), ("runner", ["bench-run-abc"]))
        self.assertEqual(lab_router.parse_state("LOCK \nBENCH \n")["lock"], "")

    def test_remote_dial_really_reads_the_reply(self):
        """The other-box path end to end with a real pipe (a stand-in for ssh -W that answers like a model server).
        Until 28 Nov this was only mocked, and read1() on the unbuffered pipe crashed every cross-box request."""
        reply = "HTTP/1.1 200 OK\\r\\nContent-Length: 2\\r\\n\\r\\nok"
        fake_ssh = [sys.executable, "-c", f"import sys; sys.stdin.buffer.read1(1); sys.stdout.write('{reply}'); sys.stdout.flush()"]
        with mock.patch.object(lab_router, "ssh_base", return_value=fake_ssh):
            send, recv, close = lab_router.open_upstream({"host": "there", "port": 18102})
            send(b"POST /v1/chat/completions HTTP/1.1\r\n\r\n")
            got = b""
            while True:
                chunk = recv()
                if not chunk:
                    break
                got += chunk
            close()
        self.assertTrue(got.startswith(b"HTTP/1.1 200 OK"))
        self.assertTrue(got.endswith(b"ok"))

    def test_ssh_drops_dead_connections(self):
        argv = " ".join(lab_router.SSH)
        self.assertIn("ServerAliveInterval=15", argv)
        self.assertIn("ServerAliveCountMax=4", argv)

    def test_remote_dial_is_ssh_w_to_loopback(self):
        with mock.patch.object(lab_router.subprocess, "Popen") as popen:
            lab_router.open_upstream({"host": "there", "port": 18083})
        argv = popen.call_args[0][0]
        self.assertEqual(argv[argv.index("-W") + 1], "127.0.0.1:18083")
        self.assertEqual(argv[-1], "there")

    def test_listens_on_loopback_only(self):
        src = (ROOT / "lab_router.py").read_text()
        self.assertIn('ThreadingHTTPServer((LOOPBACK, a.port)', src)
        self.assertEqual(lab_router.LOOPBACK, "127.0.0.1")
        with self.assertRaises(OSError):   # nothing answers on a non-loopback address of this machine
            ip = socket.gethostbyname(socket.gethostname())
            if ip.startswith("127."):
                raise OSError("only loopback here")
            socket.create_connection((ip, self.router.server_port), timeout=2)


if __name__ == "__main__":
    unittest.main()
