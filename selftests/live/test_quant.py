"""fleet.quant_info: the quant label the dashboard shows for each preset (27 Nov 2026)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import fleet  # noqa: E402


class QuantInfoTests(unittest.TestCase):
    def test_labels_from_file_names(self):
        cases = {
            "official/u-GLM-5.3-Flash-UD-IQ2_XXS/UD-IQ2_XXS/GLM-5.3-Flash-UD-IQ2_XXS-00001-of-00004.gguf": "UD-IQ2_XXS",
            "official/g/Inkling-2-Mini-Q8_0.gguf": "Q8_0",
            "abliterated/m/gemma-4-26B-A4B-it-heretic-NSFW.Q4_K_M.gguf": "Q4_K_M",
            "official/u/Qwen3.8-27B-UD-Q8_K_XL.gguf": "UD-Q8_K_XL",
            "abliterated/h/Huihui-Qwen3.8-27B-abliterated-bf16.gguf": "BF16",
            "official/I/DeepSeek-V4.1-Flash-1017-GSQ-RCO-IQ1_M-00001-of-00006.gguf": "GSQ-RCO IQ1_M",
        }
        for file, want in cases.items():
            self.assertEqual(fleet.quant_info(file)["label"], want, file)

    def test_other_engines(self):
        self.assertEqual(fleet.quant_info("strixfold/libertai-2.9bpw", "StrixFold")["label"], "EXL3 2.9 bpw")
        self.assertEqual(fleet.quant_info("strixfold/inputs-tp2-c178a012", "StrixFold"), {"label": "EXL3 2.9 bpw", "bpw": 2.9})
        self.assertEqual(fleet.quant_info("halogen/q/qwen38-flash-next-v2.hgn", "Halogen"),
                         {"label": "int4 mix (Halogen v2)", "bpw": 4.16})
        self.assertEqual(fleet.quant_info("halogen/q/other.hgn", "Halogen")["label"], "Halogen .hgn")
        self.assertIsNone(fleet.quant_info("extras/x/model.gguf")["label"])

    def test_bits_per_weight(self):
        q = fleet.quant_info("m-Q4_K_M.gguf", None, 16 * 2**30, {"params_total": 26_000_000_000})
        self.assertEqual(q["bpw"], 5.29)
        self.assertIsNone(fleet.quant_info("m-Q4_K_M.gguf", None, 100, None)["bpw"])


if __name__ == "__main__":
    unittest.main()
