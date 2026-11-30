"""bench.halogen_sharing_warning: warn before a second engine shares a box with Halogen (the 2026-11-26 stall)."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bench  # noqa: E402

HALO = {"preset": "halogen-qwen3.8-flash-next", "recipe_engine": "Halogen"}
GLM = {"preset": "glm-flash-fast", "recipe_engine": "llama.cpp"}
GEMMA = {"preset": "gemma4-heretic", "recipe_engine": "llama.cpp"}


def status(*models):
    return {"models": [dict(m) for m in models]}


class HalogenWarningTests(unittest.TestCase):
    def warn(self, st, preset):
        with mock.patch.object(bench.fleet, "probe", lambda host: st):
            return bench.halogen_sharing_warning("strix2", preset)

    def test_loading_beside_running_halogen_warns(self):
        st = status({**HALO, "state": "running"}, {**GEMMA, "state": "stopped"})
        msg = self.warn(st, "gemma4-heretic")
        self.assertTrue(msg.startswith(bench.HALOGEN_SHARED))
        self.assertIn("Halogen", msg)

    def test_loading_halogen_beside_another_model_warns(self):
        st = status({**HALO, "state": "stopped"}, {**GLM, "state": "running"})
        self.assertIn("glm-flash-fast", self.warn(st, "halogen-qwen3.8-flash-next"))

    def test_no_warning_when_box_is_free_or_reloading_halogen_itself(self):
        self.assertIsNone(self.warn(status({**HALO, "state": "stopped"}, {**GLM, "state": "stopped"}), "glm-flash-fast"))
        self.assertIsNone(self.warn(status({**HALO, "state": "running"}), "halogen-qwen3.8-flash-next"))
        self.assertIsNone(self.warn(status({**GLM, "state": "running"}, {**GEMMA, "state": "stopped"}), "gemma4-heretic"))


if __name__ == "__main__":
    unittest.main()
