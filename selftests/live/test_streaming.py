"""Offline tests for session streaming: egress.py SSE tap, probe_workspace stream mode, transcript_view deltas/harnesses,
probe_telemetry 3s progress lines, fleet SSE chat parser, stream.py framing and runs_view.model_stream.

    python3 -m unittest discover -s selftests/live -v
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runner"))

import fleet  # noqa: E402
import probe_telemetry  # noqa: E402
import runs_view  # noqa: E402
import stream  # noqa: E402
import transcript_view  # noqa: E402
from runner import egress  # noqa: E402
from runner.harnesses import claude as claude_h, opencode as opencode_h  # noqa: E402


def _chunked(body: bytes, step: int = 19) -> bytes:
    out = bytearray()
    for i in range(0, len(body), step):
        part = body[i:i + step]
        out += f"{len(part):x}\r\n".encode() + part + b"\r\n"
    out += b"0\r\n\r\n"
    return bytes(out)


class EgressSseTapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / "model_stream.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def test_chunked_keepalive_thinking_text_tools_and_scrub(self):
        sink = egress.StreamSink(str(self.log))
        tap = egress.SseTap(sink)
        # Response 1: non-SSE JSON (e.g. GET /v1/models) on keep-alive connection -> must be skipped cleanly
        non_sse = b'{"data":[{"id":"m"}]}'
        resp1 = f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {len(non_sse)}\r\n\r\n".encode() + non_sse
        # Response 2: chunked SSE with reasoning, content, tool_calls, secret, and finish + timings
        sse_lines = [
            {"choices": [{"delta": {"reasoning_content": "Let me think\n"}}]},
            {"choices": [{"delta": {"reasoning_content": "key sk-ant-secretvalue1234567890\n"}}]},
            {"choices": [{"delta": {"content": "Hello "}}]},
            {"choices": [{"delta": {"content": "world\n"}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"name": "shell", "arguments": "{\"cmd\":"}}]}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "\"ls\"}\n"}}]}}]},
            {"choices": [{"delta": {}, "finish_reason": "tool_calls"}],
             "timings": {"prompt_per_second": 412.5, "predicted_per_second": 24.3, "prompt_n": 100, "predicted_n": 12}},
        ]
        body = "".join(f"data: {json.dumps(x)}\n\n" for x in sse_lines).encode() + b"data: [DONE]\n\n"
        resp2 = b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nTransfer-Encoding: chunked\r\n\r\n" + _chunked(body, 23)
        wire = resp1 + resp2
        # Feed in awkward 7-byte slices to test framing across chunk headers & UTF-8 boundaries
        for i in range(0, len(wire), 7):
            tap.feed(wire[i:i + 7])
        tap.close()
        sink.close()

        lines = [json.loads(l) for l in self.log.read_text().splitlines() if l.strip()]
        kinds = [x["k"] for x in lines]
        self.assertIn("think", kinds)
        self.assertIn("text", kinds)
        self.assertIn("tool_start", kinds)
        self.assertIn("tool", kinds)
        self.assertIn("finish", kinds)
        self.assertIn("done", kinds)
        all_text = self.log.read_text()
        self.assertNotIn("sk-ant-secretvalue1234567890", all_text)
        self.assertIn("[REDACTED]", all_text)
        think_text = "".join(x["d"] for x in lines if x["k"] == "think")
        self.assertIn("Let me think", think_text)
        reply_text = "".join(x["d"] for x in lines if x["k"] == "text")
        self.assertEqual(reply_text, "Hello world\n")
        fin = next(x for x in lines if x["k"] == "finish")
        self.assertEqual((fin["reason"], fin["predicted_per_second"]), ("tool_calls", 24.3))

    def test_stream_sink_enforces_byte_cap(self):
        sink = egress.StreamSink(str(self.log), max_bytes=1024)
        for i in range(50):
            sink.emit({"t": i, "req": 1, "k": "text", "d": "x" * 100})
        sink.close()
        lines = [json.loads(l) for l in self.log.read_text().splitlines() if l.strip()]
        self.assertEqual(lines[-1]["k"], "capped")
        self.assertLessEqual(self.log.stat().st_size, 1280)


class TranscriptAndHarnessStreamingTests(unittest.TestCase):
    def test_claude_stream_events_and_harnesses(self):
        ev1 = transcript_view.normalize(json.dumps({
            "type": "stream_event",
            "event": {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": "step 1"}},
        }))
        self.assertEqual(ev1, [{"k": "delta", "channel": "think", "text": "step 1"}])
        ev2 = transcript_view.normalize(json.dumps({
            "type": "stream_event",
            "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "hi"}},
        }))
        self.assertEqual(ev2, [{"k": "delta", "channel": "text", "text": "hi"}])
        ev3 = transcript_view.normalize(json.dumps({
            "type": "stream_event",
            "event": {"type": "content_block_start", "content_block": {"type": "tool_use", "name": "Bash"}},
        }))
        self.assertEqual(ev3[0]["channel"], "tool_start")
        self.assertEqual(ev3[0]["tool"], "Bash")

        ctx = {"run_id": "r1", "model": "opus", "local": None}
        self.assertIn("--include-partial-messages", claude_h.ADAPTER.command(ctx))
        usage = {}
        self.assertIsNone(claude_h.ADAPTER.parse(json.dumps({"type": "stream_event", "event": {}}), usage))
        self.assertEqual(usage, {})

        oc_ctx = {"run_id": "r1", "model": "local/m", "local": {"preset": "m"}}
        self.assertIn("--thinking", opencode_h.ADAPTER.command(oc_ctx))

    def test_grok_mcode_agy_and_model_stream_normalizers(self):
        g = transcript_view.normalize(json.dumps({"type": "thinking_delta", "delta": "hmm"}))
        self.assertEqual(g[0]["channel"], "think")
        m = transcript_view.normalize(json.dumps({"type": "tool_use", "name": "shell", "id": "1", "input": {"command": "ls"}}))
        self.assertEqual((m[0]["k"], m[0]["name"]), ("tool", "shell"))
        s = transcript_view.normalize_stream_line(json.dumps({"t": 1.0, "req": 2, "k": "think", "d": "abc"}))
        self.assertEqual((s["k"], s["channel"], s["text"], s["req"]), ("delta", "think", "abc", 2))
        seg = transcript_view.normalize(json.dumps({"bench_segment": 2, "reason": "stall", "detail": "no change"}))
        self.assertEqual(seg[0]["k"], "step")


class WorkspaceStreamAndTelemetryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        tmp_dir = self.home / ".cache" / "bench-runs" / "r1" / "tmp"
        tmp_dir.mkdir(parents=True)
        self.ms = tmp_dir / "model_stream.jsonl"
        self.ms.write_text('{"t":1,"req":1,"k":"think","d":"one"}\n{"t":2,"req":1,"k":"text","d":"tw')

    def tearDown(self):
        self.tmp.cleanup()

    def probe(self, *args):
        out = subprocess.run([sys.executable, str(ROOT / "probe_workspace.py"), *args], capture_output=True, text=True,
                             timeout=10, env={**os.environ, "HOME": str(self.home)})
        return json.loads(out.stdout)

    def test_probe_workspace_stream_offsets_and_safety(self):
        first = self.probe("stream", "r1", "0")
        self.assertEqual(len(first["lines"]), 1)
        self.assertFalse(first["missing"])
        with self.ms.open("a") as f:
            f.write('o"}\n')
        second = self.probe("stream", "r1", str(first["next"]))
        self.assertEqual(len(second["lines"]), 1)
        self.assertEqual(json.loads(second["lines"][0])["d"], "two")
        self.assertTrue(self.probe("stream", "missing-run", "0")["missing"])
        self.assertIn("error", self.probe("stream", "../r1", "0"))

    def test_probe_telemetry_parses_3s_gen_and_prompt_progress(self):
        lines = [
            json.dumps({
                "_PID": "531293", "_SYSTEMD_USER_UNIT": "llama-server-18083.service",
                "__REALTIME_TIMESTAMP": "1795653419000000",
                "MESSAGE": "24.00.416.572 I slot print_timing: id  0 | task 9462 | n_gen =  10523, tg =  17.47 t/s, tg_3s =  16.59 t/s",
            }),
            json.dumps({
                "_PID": "688816", "_SYSTEMD_USER_UNIT": "llama-server-18084.service",
                "__REALTIME_TIMESTAMP": "1795653420000000",
                "MESSAGE": "12.24.999.170 I slot print_timing: id  0 | task 13375 | prompt processing, n_tokens =   2048, progress = 0.97, t =   4.49 s / 456.47 tokens per second",
            }),
        ]
        with mock.patch.object(probe_telemetry, "_run", return_value="\n".join(lines)):
            reqs, prog = probe_telemetry._timings_and_progress(1795653000.0)
        self.assertEqual(reqs, [])
        self.assertEqual(prog[(531293, 18083)]["tg_3s"], 16.59)
        self.assertEqual(prog[(531293, 18083)]["n_gen_live"], 10523)
        self.assertEqual(prog[(688816, 18084)]["prompt_progress"], 0.97)
        self.assertEqual(prog[(688816, 18084)]["prompt_live_tps"], 456.47)

    def test_fleet_parse_sse_chat_lines_and_sse_framing(self):
        chunks = [
            b'data: {"model":"m1","choices":[{"delta":{"reasoning_content":"plan "}}]}\n',
            b'data: {"model":"m1","choices":[{"delta":{"content":"answer"}}]}\n',
            b'data: {"model":"m1","choices":[{"delta":{},"finish_reason":"stop"}],"timings":{"prompt_per_second":500.5,"predicted_per_second":25.2},"usage":{"prompt_tokens":10,"completion_tokens":2}}\n',
            b'data: [DONE]\n',
        ]
        out = list(fleet.parse_sse_chat_lines(chunks))
        self.assertEqual(out[0], {"kind": "thinking", "text": "plan "})
        self.assertEqual(out[1], {"kind": "text", "text": "answer"})
        reply = out[2]["reply"]
        self.assertEqual(reply["model"], "m1")
        self.assertEqual(reply["choices"][0]["message"]["reasoning_content"], "plan ")
        self.assertEqual(reply["choices"][0]["message"]["content"], "answer")
        self.assertEqual(reply["timings"]["predicted_per_second"], 25.2)

        frame = stream.format_sse("token", {"ok": True}, event_id=7).decode()
        self.assertIn("id: 7\n", frame)
        self.assertIn("event: token\n", frame)
        self.assertIn('data: {"ok":true}\n\n', frame)

    def test_runs_view_local_model_stream(self):
        base = Path(self.tmp.name) / "runs"
        run = base / "pilot-s1"
        run.mkdir(parents=True)
        (run / "state.json").write_text(json.dumps({"run_id": "pilot-s1", "phase": "done", "updated": time.time()}))
        (run / "model_stream.jsonl").write_text('{"t":1,"req":1,"k":"think","d":"abc"}\n')
        runs_view.configure([base])
        try:
            res = runs_view.model_stream("pilot-s1", ["strix1"], 0)
            self.assertEqual(res["source"], "local")
            self.assertEqual(res["events"][0]["text"], "abc")
        finally:
            runs_view.configure([])


if __name__ == "__main__":
    unittest.main()
