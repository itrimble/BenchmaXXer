#!/usr/bin/env python3
"""lab_map: classification from a live inventory, unclassified finds, self-checking plan items, offline hosts, the page.
No SSH: the inventories are built here in the shape INVENTORY_PY prints."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import lab_map  # noqa: E402
import lab_map_render  # noqa: E402


def inv(host, presets=(), dirs=None, media=(), voices=(), images=(), fand="inactive"):
    return {"host": host, "online": True, "presets": [{"name": p, "model": "", "boxes": "1", "note": ""} for p in presets],
            "dirs": dirs or {}, "media": [{"path": m, "bytes": 1} for m in media], "trees": {"bench-video": []},
            "voices": list(voices), "images": list(images), "containers": [], "fand": fand, "comfy_listening": False,
            "comfy": {"version": "0.46.3", "nodes": []}, "torch": "2.15.0+rocm10.2.0", "gfx": "gfx1151", "cpu": "AMD",
            "mem_gib": 125, "disk_free_gib": 250, "disk_gib": 1900}


class LabMapTest(unittest.TestCase):
    def test_rules_describe_what_is_found_and_flag_what_is_not(self):
        a = inv("strix1", presets=["glm-flash-fast"], dirs={"extras": ["kokoro-82m", "brand-new-model"], "media": ["minimax-h3"]},
                media=["media/minimax-h3/minimax_h3_fl2va_pruned-Q6_K.gguf"])
        b = inv("strix2", presets=["glm-flash-fast"], dirs={"extras": ["kokoro-82m"], "media": ["minimax-h3", "half-downloaded"]},
                media=["media/minimax-h3/minimax_h3_fl2va_pruned-Q6_K.gguf",
                       "media/minimax-h3/diffusion_models/minimax_h3_fl2va_pruned_bf16.safetensors"])
        groups = {g["cap"]: g for g in lab_map.classify([a, b])}
        video = {r["model"]: r for r in groups["Video with sound"]["rows"]}
        self.assertEqual(video["MiniMax H3 FL2VA · bf16"]["hosts"], ["strix2"])
        self.assertEqual(video["MiniMax H3 FL2VA · GGUF Q6_K"]["rocm"], "switch")
        self.assertEqual({r["model"] for r in groups["Coding agents · one box"]["rows"]}, {"GLM-5.3 Flash"})
        unknown = {r["model"]: r["hosts"] for r in groups["Unclassified"]["rows"]}
        self.assertEqual(unknown, {"extras/brand-new-model": ["strix1"]})   # a folder with only .part files is not listed

    def test_plan_items_check_themselves(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp)
            rid = lab_map.PLAN[0][2]["receipt"]
            (runs / rid).mkdir()
            (runs / rid / "receipt.json").write_text(json.dumps({"score_summary": {"score": 78}}))
            a = inv("strix1", voices=["af_heart"], images=["localhost/bench-sandbox:2026-11-25"])
            b = inv("strix2", voices=[f"v{i}" for i in range(28)], images=["localhost/bench-sandbox:2026-11-28"])
            with mock.patch.object(lab_map, "RUNS", runs):
                plan = {p["title"]: p for p in lab_map.plan_status([a, b])}
        self.assertEqual(plan["Noisy Subtitles unblocked"]["status"], "done")
        self.assertEqual(plan["Frozen fixtures found"]["status"], "doing")   # no receipt in this temp folder
        self.assertEqual(plan["Sandbox image 2026-11-28"]["status"], "doing")
        self.assertEqual(plan["Sandbox image 2026-11-28"]["where"], "on strix2 only")
        self.assertNotEqual(plan["28 English Kokoro voices"]["status"], "done")   # strix1 has one voice
        self.assertEqual(plan["Fans on firmware auto"]["status"], "done")

    def test_offline_host_is_shown_not_hidden_and_the_page_renders(self):
        a = inv("strix1", presets=["halogen-qwen3.8-flash-next"], dirs={"halogen": ["qwen3.8-flash-next"]})
        b = {"host": "strix2", "online": False, "error": "ssh: connect timed out"}
        data = {"built": "2026-11-28 12:00", "hosts": [a, b], "groups": lab_map.classify([a, b]), "plan": lab_map.plan_status([a, b])}
        html = lab_map_render.render(data, fonts="local", theme="dark")
        self.assertIn('<html lang="en" data-theme="dark">', html)
        self.assertIn("strix2 · offline", html)
        self.assertIn("Halogen Qwen3.8 Flash-Next", html)
        self.assertIn("/assets/space-grotesk.ttf", html)
        self.assertNotIn("fonts.googleapis.com", html)   # the dashboard copy makes no web requests

    def test_dashboard_wires_the_section(self):
        index = (ROOT / "index.html").read_text()
        app = (ROOT / "assets" / "app.js").read_text()
        self.assertIn('data-view="labmap"', index)
        self.assertIn('src="/lab-map?theme=dark"', index)
        self.assertIn('"labmap"]', app)
        self.assertIn('elif path == "/lab-map":', (ROOT / "bench.py").read_text())


if __name__ == "__main__":
    unittest.main()
