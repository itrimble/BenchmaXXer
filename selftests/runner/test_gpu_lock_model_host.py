#!/usr/bin/env python3
"""The GPU lock says which box serves the run's model, so lab_router can leave the other box open for coding."""
import json
import re
import shlex
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from runner import hostexec, session  # noqa: E402


class FakeHost:
    name = "strix1"

    def argv(self, script):
        return ["bash", "-c", script]


class LockBodyTest(unittest.TestCase):
    def body(self, **kw):
        seen = {}

        def popen(argv, **_):
            seen["script"] = argv[-1]
            proc = mock.Mock()
            proc.stdout.readline.return_value = b"LOCKED\n"
            return proc
        with mock.patch.object(hostexec.subprocess, "Popen", popen):
            self.assertTrue(hostexec.GpuLock(FakeHost(), "run-1", **kw).try_acquire())
        quoted = re.match(r"BODY=(.+)\n", seen["script"]).group(1)
        return json.loads(shlex.split(quoted)[0])

    def test_model_host_in_the_lock(self):
        self.assertEqual(self.body(model_host="strix2")["model_host"], "strix2")
        self.assertIsNone(self.body()["model_host"])   # a matrix: unknown, so the router assumes both boxes

    def test_a_run_names_the_box_it_dials(self):
        self.assertEqual(session.preset_host("strix1", "strix2"), "strix2")
        self.assertEqual(session.preset_host("strix1", None), "strix1")
        src = (ROOT / "runner" / "session.py").read_text()
        self.assertIn("GpuLock(self.host, self.run_id, model_host=preset_host(self.host_name, self.model_host))", src)


if __name__ == "__main__":
    unittest.main()
