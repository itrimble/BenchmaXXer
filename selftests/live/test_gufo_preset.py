#!/usr/bin/env python3
"""Gufo presets: a container on 18140 marks the one Gufo preset as running, and its port is accepted."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import fleet  # noqa: E402


def model(state="stopped"):
    return {"preset": "qwen4-35b-a3b", "recipe_engine": "Gufo", "state": state, "port": None,
            "running_ctx": None, "vision_live": None}


class Gufo(unittest.TestCase):
    def test_a_running_container_marks_the_preset_running(self):
        m = model()
        fleet._attach_gufo([m], [{"port": 18140, "model": "qwen4-35b-a3b", "state": "running", "ctx": 262144,
                                  "vision_live": True, "engine": {"name": "Gufo"}}])
        self.assertEqual((m["state"], m["port"], m["engine"]["name"]), ("running", 18140, "Gufo"))
        self.assertEqual((m["running_ctx"], m["vision_live"]), (262144, True))

    def test_a_starting_container_is_loading(self):
        m = model()
        fleet._attach_gufo([m], [{"port": 18140, "model": "qwen4-35b-a3b", "state": "loading", "ctx": None,
                                  "engine": {"name": "Gufo"}}])
        self.assertEqual(m["state"], "loading")

    def test_no_container_leaves_the_preset_alone(self):
        m = model()
        fleet._attach_gufo([m], [])
        self.assertEqual((m["state"], m["port"]), ("stopped", None))

    def test_gufo_port_is_accepted(self):
        self.assertEqual(fleet.check_port(18140), 18140)


if __name__ == "__main__":
    unittest.main()
