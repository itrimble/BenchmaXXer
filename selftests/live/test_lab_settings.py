#!/usr/bin/env python3
"""The lab switches in recipes.json: concurrent pin and split posts must both land, and neither may fail because
another request moved the temporary file."""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bench  # noqa: E402


class LabSettings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "recipes.json"
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(bench, "RECIPES", self.path)
        p.start()
        self.addCleanup(p.stop)

    def write(self, pin, split):
        self.path.write_text(json.dumps({
            "daily": {"model": "halogen-flint", "pin_all_boxes": pin},
            "benchmark": {"split_across_boxes": split},
        }, indent=2) + "\n")

    def test_concurrent_pin_and_split_both_land(self):
        for attempt in range(20):
            self.write(False, False)
            errors = []

            def post(payload):
                try:
                    bench.set_daily_pin(payload)
                except Exception as error:   # noqa: BLE001 - the test reports whatever a request would have seen
                    errors.append(error)

            threads = [threading.Thread(target=post, args=({"pin_all_boxes": True},)),
                       threading.Thread(target=post, args=({"split_across_boxes": True},))]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            data = json.loads(self.path.read_text())
            self.assertEqual(errors, [], f"attempt {attempt}")
            self.assertIs(data["daily"]["pin_all_boxes"], True, f"attempt {attempt}")
            self.assertIs(data["benchmark"]["split_across_boxes"], True, f"attempt {attempt}")

    def test_one_switch_leaves_the_other_alone(self):
        self.write(True, False)
        bench.set_daily_pin({"split_across_boxes": True})
        data = json.loads(self.path.read_text())
        self.assertIs(data["daily"]["pin_all_boxes"], True)
        self.assertIs(data["benchmark"]["split_across_boxes"], True)


if __name__ == "__main__":
    unittest.main()
