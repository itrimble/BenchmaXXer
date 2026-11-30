"""libstrix (vLLM) as a lab engine: port 18130 allowed end to end, 'loading' until vLLM answers, the ~80% GPU
reservation counted as the model's memory, loaded only alone, unloaded through libstrix-serve, and stopped by machine
mode's --free-gpu. No SSH (fleet.ssh and fleet.probe are replaced)."""
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import fleet  # noqa: E402
from runner import egress  # noqa: E402

spec = importlib.util.spec_from_file_location("machine_mode", ROOT / "scripts" / "machine-mode.py")
mm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mm)

GIB = 2 ** 30
PRESET = {"name": "libstrix-inkling2-mini", "file": "libstrix/Inkling-2-Mini", "ctx": 131072, "note": "", "boxes": 1,
          "recipe_engine": "libstrix", "arch": None, "vision": False, "bytes": 20 * 10 ** 9, "present": True}


def raw(extras=(), servers=(), gtt_used=1):
    return {"error": None, "servers": list(servers), "presets": [dict(PRESET)], "cpus": 32, "cpu_pct": 1,
            "ram_total": 124 * GIB, "ram_used": 10 * GIB, "gtt_total": 120 * GIB, "gtt_used": gtt_used * GIB,
            "ppt_w": 15, "edge_c": 40, "uptime_s": 1, "extra_servers": list(extras)}


def extra(state):
    return {"port": 18130, "model": "libstrix-inkling2-mini" if state == "running" else "libstrix", "state": state,
            "ctx": 131072 if state == "running" else None, "engine": {"name": "libstrix"}}


def probed(r):
    with mock.patch.object(fleet, "ssh", return_value=json.dumps(r)):
        return fleet.probe("strix2")


class LibstrixEngineTests(unittest.TestCase):
    def test_port_is_allowed_by_fleet_and_egress(self):
        self.assertEqual(fleet.check_port(18130), 18130)
        self.assertIn(18130, egress.MODEL_PORTS)
        self.assertNotIn(18130, range(18100, 18121))   # clear of StrixFold's ports

    def test_memory_is_the_reservation_not_the_file(self):
        m = fleet.find(probed(raw()), "libstrix-inkling2-mini")
        self.assertEqual((m["state"], m["gib"], m["mem_headroom_gib"]), ("stopped", 96.0, 0))
        self.assertEqual(m["quant"]["label"], "NVFP4/MXFP8 (libstrix)")

    def test_loading_until_vllm_answers_then_running(self):
        self.assertEqual(fleet.find(probed(raw([extra("loading")])), "libstrix-inkling2-mini")["state"], "loading")
        m = fleet.find(probed(raw([extra("running")])), "libstrix-inkling2-mini")
        self.assertEqual((m["state"], m["port"], m["running_ctx"]), ("running", 18130, 131072))

    def test_load_refuses_beside_another_engine_or_used_memory(self):
        halogen = {"port": 18102, "model": "halogen-qwen3.8-flash-next", "state": "running", "engine": {"name": "Halogen"}}
        for r in (raw([halogen], gtt_used=30), raw(gtt_used=20)):
            status = probed(r)
            with mock.patch.object(fleet, "probe", return_value=status), mock.patch.object(fleet, "ssh") as ssh:
                with self.assertRaises(ValueError):
                    fleet.load("strix2", "libstrix-inkling2-mini")
                ssh.assert_not_called()

    def test_load_and_unload_go_through_libstrix_serve(self):
        idle, up = probed(raw()), probed(raw([extra("running")]))
        with mock.patch.object(fleet, "probe", side_effect=[idle, up]), mock.patch.object(fleet, "ssh") as ssh:
            got = fleet.load("strix2", "libstrix-inkling2-mini")
        cmd = ssh.call_args.args[1]
        self.assertIn("libstrix-serve.sh", cmd)
        self.assertIn('start 18130 "$HOME/models/libstrix/Inkling-2-Mini" libstrix-inkling2-mini', cmd)
        self.assertGreaterEqual(ssh.call_args.kwargs["timeout"], 2700)
        self.assertEqual(got["state"], "running")
        with mock.patch.object(fleet, "ssh") as ssh:
            fleet.unload("strix2", 18130)
        self.assertIn("libstrix-serve.sh", ssh.call_args.args[1])
        self.assertIn("stop 18130", ssh.call_args.args[1])

    def test_a_bad_preset_folder_is_refused(self):
        status = probed(raw())
        status["models"][0]["file"] = "libstrix/../etc"
        with mock.patch.object(fleet, "probe", return_value=status), mock.patch.object(fleet, "ssh") as ssh:
            with self.assertRaises(ValueError):
                fleet.load("strix2", "libstrix-inkling2-mini")
            ssh.assert_not_called()


class VllmReasoningFieldTests(unittest.TestCase):
    """vLLM (libstrix) sends thinking as "reasoning", llama.cpp and Halogen as "reasoning_content"."""

    def test_smoke_reply_reads_either_name(self):
        import bench
        for key in ("reasoning", "reasoning_content"):
            reply = {"model": "p", "choices": [{"message": {"content": "", key: "plan the shot"}}]}
            self.assertEqual(bench._reply_text(reply, "p"), "plan the shot")

    def test_stream_tap_records_vllm_thinking(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "s.jsonl"
            sink = egress.StreamSink(str(log))
            tap = egress.SseTap(sink)
            body = b"".join(b"data: " + json.dumps(x).encode() + b"\n\n" for x in (
                {"choices": [{"delta": {"reasoning": "think first\n"}}]},
                {"choices": [{"delta": {"content": "answer\n"}}]})) + b"data: [DONE]\n\n"
            tap.feed(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
            tap.close()
            sink.close()
            kinds = [json.loads(l)["k"] for l in log.read_text().splitlines() if l.strip()]
        self.assertIn("think", kinds)
        self.assertIn("text", kinds)


class MachineModeLibstrixTests(unittest.TestCase):
    def snap(self, **kw):
        base = {"host": "strix2", "error": None, "containers": ["libstrix-18130"], "other_containers": [],
                "llama_ports": [], "other_units": [], "rpc": "inactive", "lock_held": False, "lock_owner": "",
                "mode": "", "gtt_used": 0, "gtt_total": 0, "download": False, "comfy": False, "strixfold": []}
        base.update(kw)
        return base

    def test_free_gpu_stops_libstrix_and_plain_regular_leaves_it(self):
        self.assertEqual(mm.plan(self.snap()), ())
        self.assertEqual(mm.plan(self.snap(), free_gpu=True), (("libstrix-stop", 18130),))
        self.assertIn("libstrix", mm.describe(("libstrix-stop", 18130)))
        with self.assertRaises(ValueError):
            mm.describe(("libstrix-stop", "18130; rm -rf ~"))
        self.assertIn("left running: libstrix-18130", mm.format_actions({"strix2": ()}, [self.snap()]))

    def test_inspect_lists_the_container(self):
        self.assertIn("(?:halogen|libstrix)", mm.INSPECT)
        compile(mm.INSPECT, "inspect", "exec")


if __name__ == "__main__":
    unittest.main()
