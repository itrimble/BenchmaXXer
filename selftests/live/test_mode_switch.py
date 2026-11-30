"""The dashboard's work-mode switch (POST /host/<h>/mode -> bench.mode_switch): a preview that changes nothing, then a
confirm that hands machine-mode's apply() exactly the plan that was shown. No SSH: inspect/apply/set_mode are replaced."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bench  # noqa: E402

HOSTS = ["strix1", "strix2"]


def snap(**kw):
    base = {"host": "strix1", "error": None, "containers": ["bench-run-6b66a1d1d6ea"], "other_containers": [],
            "llama_ports": [18083], "other_units": [], "rpc": "inactive", "lock_held": False, "lock_owner": "",
            "mode": "bench", "gtt_used": 0, "gtt_total": 0, "download": False, "comfy": False, "strixfold": []}
    base.update(kw)
    return base


class ModeSwitchTests(unittest.TestCase):
    def setUp(self):
        self.mm = bench.machine_mode()
        self.calls = []
        for name, fn in (("inspect", lambda host: snap(host=host)),
                         ("apply", lambda host, free, expected: self.calls.append(("apply", host, free, expected))),
                         ("set_mode", lambda host, mode: self.calls.append(("set_mode", host, mode)))):
            patcher = mock.patch.object(self.mm, name, fn)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_route_accepts_mode(self):
        self.assertEqual(bench.HOST_ACTION_ROUTE.match("/host/strix1/mode").group(2), "mode")

    def test_regular_preview_changes_nothing_and_lists_the_plan(self):
        code, body = bench.mode_switch(HOSTS, "strix1", {"mode": "regular"})
        self.assertEqual(code, 200)
        self.assertTrue(body["needs_confirm"])
        self.assertEqual(body["plan"], [["podman-stop", "bench-run-6b66a1d1d6ea"]])
        self.assertIn("stop sandbox container bench-run-6b66a1d1d6ea", body["message"])
        self.assertEqual(self.calls, [])
        code, body = bench.mode_switch(HOSTS, "strix1", {"mode": "regular", "free_gpu": True})
        self.assertEqual(body["plan"], [["podman-stop", "bench-run-6b66a1d1d6ea"], ["unload-llama", 18083]])
        self.assertIn("free its GPU", body["message"])
        self.assertEqual(self.calls, [])

    def test_regular_confirm_applies_exactly_the_shown_plan(self):
        _, preview = bench.mode_switch(HOSTS, "strix1", {"mode": "regular", "free_gpu": True})
        code, body = bench.mode_switch(HOSTS, "strix1", {"mode": "regular", "free_gpu": True, "confirm": True,
                                                         "plan": preview["plan"]})
        self.assertEqual((code, body["mode"]), (200, "regular"))
        self.assertEqual(self.calls, [("apply", "strix1", True,
                                       (("podman-stop", "bench-run-6b66a1d1d6ea"), ("unload-llama", 18083)))])

    def test_confirm_without_a_plan_or_with_a_bad_one_is_refused(self):
        for bad in (None, "x", [["podman-stop"]], [{"k": 1}]):
            with self.assertRaises(ValueError):
                bench.mode_switch(HOSTS, "strix1", {"mode": "regular", "confirm": True, "plan": bad})
        self.assertEqual(self.calls, [])

    def test_bench_previews_then_only_marks(self):
        code, body = bench.mode_switch(HOSTS, "strix2", {"mode": "bench"})
        self.assertEqual((code, body["needs_confirm"], body["plan"]), (200, True, []))
        self.assertEqual(self.calls, [])
        code, body = bench.mode_switch(HOSTS, "strix2", {"mode": "bench", "confirm": True})
        self.assertEqual(self.calls, [("set_mode", "strix2", "bench")])

    def test_unknown_host_or_mode_is_refused(self):
        with self.assertRaises(ValueError):
            bench.mode_switch(HOSTS, "grokbox", {"mode": "bench"})
        with self.assertRaises(ValueError):
            bench.mode_switch(HOSTS, "strix1", {"mode": "party"})
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
