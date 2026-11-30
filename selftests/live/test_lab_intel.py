"""Tests for lab_intel: sweeps, catalog enrichment, tool preflights, health warnings, Wilson CI, and sanitization."""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import lab_intel  # noqa: E402


class LabIntelTests(unittest.TestCase):
    def test_wilson_ci_bounds(self):
        self.assertEqual(lab_intel.wilson_ci(0, 0), (0.0, 0.0))
        lo, hi = lab_intel.wilson_ci(5, 5)
        self.assertGreater(lo, 0.5)
        self.assertEqual(hi, 1.0)
        lo2, hi2 = lab_intel.wilson_ci(3, 5)
        self.assertLess(lo2, 0.6)
        self.assertGreater(hi2, 0.6)
        self.assertGreaterEqual(lo2, 0.0)
        self.assertLessEqual(hi2, 1.0)

    def test_http_bench_extraction_and_sanitization(self):
        fake_statuses = [{
            "host": "strix2",
            "online": True,
            "firewall_on": True,
            "http_benches": [{
                "id": "session-20261125-193640:halogen-client",
                "session": "session-20261125-193640",
                "label": "halogen-0.20.7-v2-mtp",
                "model": "qwen3.8-flash-next",
                "started": "2026-11-25T19:38:00Z",
                "decode_code": {"median_decode_tok_s": 92.41, "median_ttft_s": 0.181, "median_power_w": 55.2},
                "decode_prose": {"median_decode_tok_s": 56.1},
                "prefill_8k": {"median_prefill_tok_s": 1350.4},
                "prefill_32k": {"median_prefill_tok_s": 1448.1},
            }],
            "health": {
                "disk_root": {"total_gib": 1850.0, "free_gib": 120.0, "used_pct": 93.5},
                "temp_sudo": False,
                "cpu_governor": "performance",
                "power_dpm": "auto",
                "ttm_limit_gib": 120.0,
                "amd_iommu_off": False,
                "iommu_pt": False,
                "tb_mtu": 1500,
                "llama_tuning": {"hip": True, "rocwmma_fattn": False, "hipblaslt_env": False, "vulkan_build": True, "rpc": True},
                "cli_tools": ["podman", "ffmpeg"],
            },
        }]
        sweeps = lab_intel.load_sweep_benchmarks(fake_statuses)
        halogen = [s for s in sweeps if s["engine"] == "Halogen"]
        self.assertEqual(len(halogen), 1)
        self.assertAlmostEqual(halogen[0]["decode_0k"], 92.41, places=2)
        self.assertAlmostEqual(halogen[0]["prefill_32k"], 1448.1, places=1)

        health = lab_intel.fleet_health_report(fake_statuses)
        self.assertTrue(any("94%" in w["text"] or "93%" in w["text"] for w in health["warnings"] if w["level"] == "warn"))
        self.assertTrue(any("WMMA FlashAttention" in w["text"] for w in health["warnings"] if w["level"] == "info"))
        self.assertTrue(any("MTU is 1500" in w["text"] for w in health["warnings"] if w["level"] == "info"))
        self.assertTrue(any("iommu=pt" in w["text"] for w in health["warnings"] if w["level"] == "info"))

        blob = json.dumps({
            "sweeps": sweeps,
            "catalog": lab_intel.load_model_catalog(),
            "preflights": lab_intel.load_tool_preflights(),
            "health": health,
        })
        self.assertIsNone(re.search(r"169\.254\.\d+\.\d+", blob), "Link-local IPv4 leaked")
        self.assertIsNone(re.search(r"\bfe80:", blob, re.I), "Link-local IPv6 leaked")
        self.assertNotIn("/Users/", blob, "Local macOS user path leaked")
        self.assertNotIn("/home/", blob, "Local Linux home path leaked")


if __name__ == "__main__":
    unittest.main()
