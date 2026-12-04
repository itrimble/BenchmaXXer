"""fleet: more than one Halogen model on a box (Flash-Next and the Flint preview, 4 Dec 2026)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import fleet  # noqa: E402


def presets():
    return [{"preset": "halogen-qwen3.8-flash-next", "recipe_engine": "Halogen", "state": "stopped",
             "file": "halogen/qwen3.8-flash-next/qwen38-flash-next-v2.hgn"},
            {"preset": "halogen-flint", "recipe_engine": "Halogen", "state": "stopped", "file": "halogen/flint-int4"},
            {"preset": "mellum", "recipe_engine": "llama.cpp", "state": "stopped", "file": "extras/m.gguf"}]


class HalogenPresetsTest(unittest.TestCase):
    def running(self, models):
        return [m["preset"] for m in models if m["state"] == "running"]

    def test_the_container_name_picks_the_preset(self):
        m = presets()
        fleet._attach_halogen(m, [{"engine": {"name": "Halogen", "exe": "ghcr.io/x/halogen@sha256:1"},
                                    "model": "halogen-qwen3.8-flash-next", "port": 18102}])
        self.assertEqual(self.running(m), ["halogen-qwen3.8-flash-next"])
        m = presets()
        fleet._attach_halogen(m, [{"engine": {"name": "Halogen", "exe": "ghcr.io/x/halogen:0.21.0-flint-preview"},
                                    "model": "flint", "port": 18102}])
        self.assertEqual(self.running(m), ["halogen-flint"])

    def test_one_halogen_preset_still_matches_without_a_name(self):
        m = presets()[:1]
        fleet._attach_halogen(m, [{"engine": {"name": "Halogen"}, "port": 18102}])
        self.assertEqual(self.running(m), ["halogen-qwen3.8-flash-next"])

    def test_flint_label(self):
        self.assertEqual(fleet.quant_info("halogen/flint-int4", "Halogen")["label"], "int4 (Flint, Halogen preview)")
        self.assertEqual(fleet.quant_info("halogen/flint-v1.1-int4", "Halogen")["label"], "int4 (Flint, Halogen preview)")

    def test_checkpoint_paths(self):
        self.assertEqual(fleet._halogen_checkpoint({"file": "halogen/flint-int4"}), "halogen/flint-int4")
        self.assertEqual(fleet._halogen_checkpoint({"file": "halogen/flint-v1.1-int4"}), "halogen/flint-v1.1-int4")
        self.assertTrue(fleet._halogen_checkpoint({"file": "halogen/q/qwen38-flash-next-v2.hgn"}).endswith(".hgn"))
        for bad in ("halogen/../etc/x.hgn", "official/flint-int4", "halogen/q/model.gguf"):
            with self.assertRaises(ValueError):
                fleet._halogen_checkpoint({"file": bad})


if __name__ == "__main__":
    unittest.main()
