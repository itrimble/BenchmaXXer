"""The lab honours scripts/machine-mode.py: a host marked regular gets no recorder work, no smoke test or capture,
and a manual load/reload/unload asks to confirm first. No SSH (fleet.host_mode is replaced)."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bench  # noqa: E402
import recorder  # noqa: E402


def marks(**by_host):
    return mock.patch.object(bench.fleet, "host_mode", lambda host: by_host.get(host, ""))


def mem():
    return {"owned": set(), "hands_off": set(), "failed": {}, "load_failed": {}, "unload_failed": {}}


def idle_status(host, mode=""):
    return {"host": host, "online": True, "mode": mode, "gpu_lock": {"held": False},
            "gtt_total_gib": 120, "gtt_used_gib": 0, "ram_total_gib": 120, "ram_used_gib": 0,
            "models": [{"preset": "glm-flash-fast", "state": "stopped", "present": True, "agent_ready": True,
                        "boxes": 1, "gib": 20}]}


class RegularModeLabTests(unittest.TestCase):
    def test_manual_actions_warn_only_for_the_marked_host(self):
        with marks(strix2="regular"):
            msg = bench.regular_mode_warning(["strix2"], "/unload")
            self.assertTrue(msg.startswith(bench.REGULAR_MODE))
            self.assertIn("Unloading", msg)
            self.assertIsNone(bench.regular_mode_warning(["strix1"], "/load"))
            self.assertIn("strix2 is marked", bench.regular_mode_warning(["strix1", "strix2"], "/load"))
        with marks(strix1="bench", strix2=""):
            self.assertIsNone(bench.regular_mode_warning(["strix1", "strix2"], "/reload"))

    def test_unreachable_host_is_not_marked(self):
        def down(host):
            raise OSError(f"{host}: timed out")
        with mock.patch.object(bench.fleet, "host_mode", down):
            self.assertFalse(bench.marked_regular("strix2"))

    def test_smoke_and_capture_are_refused_on_a_marked_host(self):
        bench_id = bench.CATALOG[0]["id"]
        with marks(strix2="regular"), self.assertRaises(ValueError) as ctx:
            bench._resolve_target(["strix1", "strix2"], bench_id, "strix2/glm-flash-fast")
        self.assertIn("regular coding", str(ctx.exception))
        with marks():
            _, host, preset = bench._resolve_target(["strix1", "strix2"], bench_id, "strix2/glm-flash-fast")
        self.assertEqual((host, preset), ("strix2", "glm-flash-fast"))

    def test_recorder_leaves_a_marked_host_alone(self):
        with mock.patch.object(recorder, "tasks_left", lambda preset, coverage, m: ["some-bench"]):
            free = recorder.assign_work([idle_status("strix2")], mem(), set())
            marked = recorder.assign_work([idle_status("strix2", mode="regular")], mem(), set())
        self.assertEqual([a["kind"] for a in free], ["load"])
        self.assertEqual([(a["kind"], a["preset"]) for a in marked], [("blocked", "regular coding (machine-mode)")])


if __name__ == "__main__":
    unittest.main()
