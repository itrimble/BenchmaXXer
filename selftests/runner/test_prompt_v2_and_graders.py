#!/usr/bin/env python3
"""Tests for Prompt v2, grader fixes (golf/blackout/kanban), and BenchmaXXer branding. No podman, no SSH, no GPU."""
import importlib.util
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from runner import prompt  # noqa: E402
from runner.session import Run  # noqa: E402


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class PromptV2Tests(unittest.TestCase):
    def test_prompt_v3_budget_note_and_receipt_fields(self):
        self.assertEqual(prompt.PROMPT_VERSION, 3)
        note60 = prompt.budget_note(3600)
        self.assertIn("60 minutes", note60)
        self.assertIn("first 10 minutes", note60)
        self.assertIn("bench/run.sh", note60)
        self.assertIn("bench/results.json", note60)
        self.assertIn("bench/REPORT.md", note60)
        note10 = prompt.budget_note(600)
        self.assertIn("10 minutes", note10)
        self.assertIn("early", note10)

        with tempfile.TemporaryDirectory() as tmp:
            r = Run("godot-golf", "mock", "local/m", "strix1", 3600, "p3-test-1", tmp)
            delivered = r.load_prompt()
            pr = r.receipt["prompt"]
            self.assertEqual(pr["version"], 3)
            self.assertIn("60 minutes", pr["budget_note"])
            self.assertIn(b"You have 60 minutes of wall-clock time in total", delivered)
            self.assertEqual(len(pr["delivered_sha256"]), 64)
            self.assertNotEqual(pr["sha256"], pr["delivered_sha256"])

    def test_prompt_v3_content_fixes(self):
        contract = (ROOT / "contract/output-contract.md").read_text()
        self.assertIn("mkdir -p", contract)
        self.assertIn("build-test/", contract)
        self.assertIn("requestAnimationFrame", contract)

        env = (ROOT / "environments/linux-sandbox.md").read_text()
        self.assertNotIn("ffmpeg 9, sox,", env)
        self.assertIn("`sox`", env)
        self.assertIn("`xdotool`", env)
        self.assertIn("`scrot`", env)
        self.assertIn("nlohmann_json", env)
        self.assertIn("llvmpipe", env)
        self.assertIn("action.fcurves", env)
        self.assertIn("SCRIPT ERROR", env)

        golf = (ROOT / "benchmarks/godot-golf/task.md").read_text()
        shot_sec = golf.split("## The shot model", 1)[1].split("## The challenge rules", 1)[0]
        self.assertIn("1.5% or 0.5 m", shot_sec)
        self.assertIn("`penalty_strokes` is `1` on the attempt that ended in water (including the third), else `0`", golf)

        blackout = (ROOT / "benchmarks/godot-blackout/task.md").read_text()
        self.assertIn('"resolution": [1280, 720]', blackout)
        self.assertIn("at least 300\nframes", blackout)
        self.assertIn("Outside the switch room", blackout)
        self.assertIn("Interaction never closes a door", blackout)
        self.assertIn('starting with `"4.7"`', blackout)

        self.assertIn("Math.imul", (ROOT / "benchmarks/dungeon-daily/task.md").read_text())
        self.assertIn("Math.imul", (ROOT / "benchmarks/last-shift-fps/task.md").read_text())
        self.assertIn("linear RGB", (ROOT / "benchmarks/lantern-workshop/task.md").read_text())
        self.assertIn("200 ms", (ROOT / "benchmarks/prism-live-mix/task.md").read_text())
        self.assertIn("y0 < 40 <= y1", (ROOT / "benchmarks/cpp-pinball/task.md").read_text())
        self.assertIn("4294967295", (ROOT / "benchmarks/cpp-voxel/task.md").read_text())
        self.assertIn("false` on every choice", (ROOT / "benchmarks/character-voice/task.md").read_text())
        self.assertIn("Two Workers vs. One: Deliver the Episode", (ROOT / "suite.json").read_text())


class GraderFixTests(unittest.TestCase):
    def test_blackout_route_accepts_resolutions_and_real_halogen_routes(self):
        mod = load_module("blackout_score", ROOT / "benchmarks/godot-blackout/evaluator/score.py")
        for ok_res in ([1280, 720], "1280x720", "1280×720", "1280 x 720", {"width": 1280, "height": 720}):
            self.assertTrue(mod.resolution_is_1280x720(ok_res), ok_res)
        for bad_res in ([800, 600], "1920x1080", {"width": 1280, "height": 800}, None, 1280):
            self.assertFalse(mod.resolution_is_1280x720(bad_res), bad_res)

        halogen_regular = {
            "escaped": "regular", "engine_version": "4.7.2-stable", "renderer": "gl_compatibility",
            "resolution": "1280x720", "frames": 260, "frame_ms": {"mean": 29.6, "p95": 82.6, "max": 83.3},
        }
        # 260 frames (batch1 Halogen, a real 7.7 s walk at ~34 fps) stays below the documented 300-frame floor, which
        # prompt v2 now states; the resolution string form is accepted.
        self.assertEqual(mod.MIN_ROUTE_FRAMES, 300)
        self.assertFalse(mod.route_ok(halogen_regular, "regular", ["frame,ms"] + ["1,16.6"] * 260))
        ok300 = {**halogen_regular, "frames": 300}
        self.assertTrue(mod.route_ok(ok300, "regular", ["frame,ms"] + ["1,16.6"] * 300))
        self.assertFalse(mod.route_ok(ok300, "regular", ["frame,ms"] + ["1,16.6"] * 200))
        self.assertFalse(mod.route_ok(ok300, "emergency", ["frame,ms"] + ["1,16.6"] * 300))

    def test_kanban_ui_check_uses_strict_testid_locators(self):
        ui_path = ROOT / "benchmarks/kanban-board/evaluator/ui_check.mjs"
        txt = ui_path.read_text()
        self.assertIsNone(re.search(r"locator\('\[data-column-id=", txt), "bare data-column-id locator violates Playwright strict mode")
        self.assertIsNone(re.search(r"locator\('\[data-card-id=", txt), "bare data-card-id locator violates Playwright strict mode")
        self.assertIn('[data-testid="column"][data-column-id="post"]', txt)
        self.assertIn('[data-testid="card"][data-card-id="c3"]', txt)
        self.assertIn("--no-sandbox", txt)
        self.assertIn("--disable-dev-shm-usage", txt)
        score_txt = (ROOT / "benchmarks/kanban-board/evaluator/score.py").read_text()
        self.assertIn("mkdir -p .bench-out", score_txt)
        res = subprocess.run(["node", "--check", str(ui_path)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_godot_golf_scorer_creates_output_parent(self):
        txt = (ROOT / "benchmarks/godot-golf/evaluator/score.py").read_text()
        self.assertIn("out.parent.mkdir(parents=True, exist_ok=True)", txt)

    def test_summarize_score_handles_scripted_total_and_max(self):
        import runs_view
        from runner.session import summarize_score

        self.assertEqual(summarize_score({"scripted_total_of_70": 54.8}),
                         {"scripted": 54.8, "of": 70, "file": "score.json"})
        self.assertEqual(summarize_score({"scripted_total": 25.5, "scripted_max": 50}),
                         {"scripted": 25.5, "of": 50, "file": "score.json"})
        self.assertEqual(summarize_score({}), {"scripted": None, "of": None, "file": "score.json"})

        rs = runs_view.receipt_summary(
            {"score_summary": {"scripted": None, "of": None, "file": "score.json"}, "prompt": {"version": 3}},
            raw_score={"scripted_total": 25.5, "scripted_max": 50},
        )
        self.assertEqual(rs["score_summary"], {"scripted": 25.5, "of": 50, "file": "score.json"})
        self.assertEqual(rs["prompt_version"], 3)
        rs_v1 = runs_view.receipt_summary({"prompt": {"sha256": "abc"}})
        self.assertEqual(rs_v1["prompt_version"], 1)

        bo_txt = (ROOT / "benchmarks/godot-blackout/evaluator/score.py").read_text()
        self.assertIn("state_timeout = min(a.timeout, 120)", bo_txt)
        self.assertNotIn("xdpyinfo", bo_txt)

    def test_noisy_subtitles_bom_multiline_name_and_fixture_alias(self):
        mod = load_module("noisy_score", ROOT / "benchmarks/noisy-subtitles/evaluator/score.py")
        srt = "\ufeff1\n00:00:00,500 --> 00:00:02,000\nMIRA: Meet at Lantern\nDeck now.\n"
        parsed = mod.parse_srt(srt)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["text"], "MIRA: Meet at Lantern\nDeck now.")
        cues = [{"start": 0.5, "end": 2.0, "speaker": "MIRA", "text": "Meet at Lantern\nDeck now."}]
        truth = {"lines": [{"n": 1, "start": 0.5, "end": 2.0, "speaker": "MIRA", "text": "Meet at Lantern Deck now."}]}
        q = mod.quality(cues, truth)
        self.assertEqual(q["names"], 1.0)
        score_txt = (ROOT / "benchmarks/noisy-subtitles/evaluator/score.py").read_text()
        self.assertIn('"--fixture-root", "--fixture"', score_txt)

    def test_lantern_workshop_xvfb_no_xdpyinfo(self):
        txt = (ROOT / "benchmarks/lantern-workshop/evaluator/score.py").read_text()
        self.assertNotIn("xdpyinfo", txt)
        self.assertIn("/tmp/.X11-unix/X99", txt)

    def test_cpp_typing_tutor_and_synth_grader_fixes(self):
        tt = (ROOT / "benchmarks/cpp-typing-tutor/evaluator/score.py").read_text()
        self.assertNotIn("or -1e9", tt)
        self.assertIn("isinstance(prev, (int, float))", tt)
        sy = (ROOT / "benchmarks/cpp-synth/evaluator/score.py").read_text()
        self.assertIn('ok, row["wav"] = False, "silent (peak <= 1000)"', sy)

    def test_browser_sandbox_preflight_fails_closed_with_exit_3_and_schema(self):
        import hashlib
        import json
        from unittest import mock

        benches = ("clockwork-rescue", "dungeon-daily", "prism-live-mix", "sand-machine", "tombstone-run")
        hashes = {hashlib.sha256((ROOT / "benchmarks" / b / "evaluator/sandbox.py").read_bytes()).hexdigest() for b in benches}
        self.assertEqual(len(hashes), 1, "the 5 browser evaluator sandbox.py copies should stay identical")

        mod = load_module("sm_sandbox", ROOT / "benchmarks/sand-machine/evaluator/sandbox.py")
        mod.SANDBOX.update(image="localhost/bench-sandbox:2026-11-25", local=False)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "score.json"
            with mock.patch("shutil.which", return_value=None):
                with self.assertRaises(SystemExit) as ctx:
                    mod.preflight("sand-machine", out)
            self.assertEqual(ctx.exception.code, 3)
            rep = json.loads(out.read_text())
            self.assertEqual(rep["scripted_total_of_70"], 0)
            self.assertIn("podman not found", rep["error"])


class BrandingTests(unittest.TestCase):
    def test_benchmaxxer_branding_in_ui(self):
        html = (ROOT / "index.html").read_text()
        self.assertIn("<title>BenchmaXXer: A Curated Experience</title>", html)
        self.assertIn('class="brand-logo" src="/assets/benchmaxxer-logo.png"', html)   # logo replaced the text (27 Nov)
        self.assertIn('alt="BenchmaXXer: a curated local AI eXXperience"', html)
        self.assertTrue((ROOT / "assets/benchmaxxer-logo.png").is_file())
        app_js = (ROOT / "assets/app.js").read_text()
        self.assertIn("BenchmaXXer", app_js)


if __name__ == "__main__":
    unittest.main()
