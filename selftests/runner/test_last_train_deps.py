#!/usr/bin/env python3
"""Last Train fixture pins. No podman, no SSH, no GPU. The bench stays blocked."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "evalkit"))

import comfy  # noqa: E402
from runner import comfyhost, prompt, schedule  # noqa: E402
from runner.session import VOICE_BENCH, VOICE_URL, Run  # noqa: E402

BENCH = ROOT / "benchmarks" / "last-train-below-trailer"
FIXTURE = BENCH / "fixture"


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def video_graph():
    return {
        "1": {"class_type": "SaveVideo", "inputs": {"filename_prefix": "clip", "format": "auto", "video": ["2", 0]}},
        "2": {"class_type": "CreateVideo", "inputs": {"fps": 24.0, "images": ["3", 0]}},
        "3": {"class_type": "EmptyMiniMaxH3LatentAV", "inputs": {"height": 320, "length": 5, "width": 512}},
    }


class LastTrainDepsTest(unittest.TestCase):
    def test_bench_stays_unranked_and_out_of_suites(self):
        models = json.loads((FIXTURE / "models.json").read_text())
        readme = (BENCH / "evaluator" / "README.md").read_text()
        self.assertNotIn("ranked", models)   # candidate-facing: evaluator state lives in the README and score.py
        self.assertNotIn("status", models)
        self.assertEqual([v["file"] for v in models["video"]][:2],
                         ["minimax_h3_fl2va_pruned_bf16.safetensors", "qwen3vl_32b_minimax_h3_bf16.safetensors"])
        self.assertEqual(len(models["voice"]["voices"]), 28)
        self.assertIn("am_michael", {v["name"] for v in models["voice"]["voices"]})
        self.assertEqual(models["voice"]["license"]["spdx"], "Apache-2.0")
        self.assertTrue(models["voice"]["license"]["weights_sha256_matches_card"])
        names = ("mechanic-front.png", "mechanic-side.png", "mechanic-back.png",
                 "station-platform.png", "station-tunnel.png", "station-gate.png")
        from runner.fixtures import plate_problems
        missing = [name for name in names if not (FIXTURE / "references" / name).is_file()]
        # The public repository leaves the plates out (research licence); then the run must refuse, one problem each.
        self.assertEqual(len(plate_problems("last-train-below-trailer")), len(missing))
        self.assertIn("last-train-below-trailer", schedule.BLOCKED)
        self.assertIn("Do not rank results from a host that lacks any of it.", readme)
        sys.path.insert(0, str(BENCH / "evaluator"))
        import score as trailer_score
        self.assertFalse(trailer_score.score(str(FIXTURE))["ranked"])
        host = (ROOT / "environments" / "comfyui-video-host.md").read_text()
        self.assertIn("minimax_h3_fl2va_pruned_bf16.safetensors", host)
        self.assertIn("minimax_music3_dit_fp16.safetensors", host)
        self.assertNotIn("Q6_K", host)
        self.assertIn("Blender 5.3.0", host)
        self.assertIn(VOICE_URL + "/speak", host)
        self.assertIn("28 installed English", host)
        self.assertNotIn("0.0.0.0", host)
        self.assertNotIn("environments/comfyui-host.md", host)
        self.assertEqual(prompt.profile_for("last-train-below-trailer"), "comfyui-video-host")
        from tools.evalkit import comfy
        for node in sorted(comfy.video_allowed()):   # the profile lists exactly what the scorer accepts
            self.assertIn(node, host)

    def test_music_copies_match_the_library_hashes(self):
        library = json.loads((ROOT / "media" / "cc0-music" / "sources.json").read_text())
        stems = json.loads((FIXTURE / "music" / "stems.json").read_text())
        self.assertIn("which is an edit, not a stem", stems["note"])   # the 32-40 s drop is the edit's job
        self.assertEqual(stems["license"], "CC0-1.0")
        by_id = {row["id"]: row for row in library["sources"]}
        self.assertEqual(set(by_id), {row["id"] for row in stems["sources"]})
        for row in stems["sources"]:
            path = FIXTURE / "music" / row["file"]
            self.assertEqual(sha256(path), row["sha256"])
            self.assertEqual(sha256(ROOT / "media" / "cc0-music" / row["file"]), by_id[row["id"]]["sha256"])
            self.assertEqual(row["license"], "CC0-1.0")

    def test_video_nodes_stay_off_the_image_allowlist(self):
        before = set(comfy.ALLOWED)
        widened = comfy.video_allowed()
        widened.add("WanImageToVideo")
        self.assertEqual(set(comfy.ALLOWED), before)
        self.assertNotIn("SaveVideo", comfy.ALLOWED)
        self.assertIn("SaveImage", comfy.ALLOWED)
        self.assertTrue(comfy.VIDEO_EXTRA <= widened)
        graph = video_graph()
        rejected = comfy.validate_api(graph)
        self.assertTrue(any("SaveVideo" in item and "allowlist" in item for item in rejected))
        self.assertIn("graph has no SaveImage node", rejected)
        self.assertEqual(comfy.validate_api(graph, allowed=comfy.video_allowed(), require_save="SaveVideo"), [])
        graph["9"] = {"class_type": "WanImageToVideo", "inputs": {"width": 512}}
        leaked = comfy.validate_api(graph, allowed=comfy.video_allowed(), require_save="SaveVideo")
        self.assertTrue(any("WanImageToVideo" in item for item in leaked))

    def test_licenses_name_the_opened_sources(self):
        record = json.loads((FIXTURE / "licenses.json").read_text())
        self.assertEqual(record["kokoro"]["spdx"], "Apache-2.0")
        self.assertEqual(record["kokoro"]["weights_sha256"],
                         "496dba118d1a58f5f3db2efc88dbdc216e0483fc89fe6e47ee1f2c53f18ad1e4")
        self.assertTrue(record["kokoro"]["candidate_reachable"])
        self.assertIn("espeak-ng", record["kokoro"]["phonemizer"])
        qwen = FIXTURE / record["qwen_image"]["text"]
        self.assertIn("FOR NON-COMMERCIAL PURPOSES ONLY", qwen.read_text())
        self.assertIn("September 20, 2026", qwen.read_text())
        mini = (FIXTURE / record["minimax_h3"]["text"]).read_text()
        self.assertIn("August 2, 2026", mini)
        self.assertIn("Nanonoble Pte. Ltd.", mini)
        self.assertIn("United States of America", mini)
        self.assertTrue(record["minimax_h3"]["pin_kept"])
        notice = (FIXTURE / "licenses" / "NOTICE.txt").read_text()
        self.assertIn("Qwen RESEARCH LICENSE AGREEMENT", notice)

    def test_extra_model_paths_are_held_aside_and_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            yaml = root / "extra_model_paths.yaml"
            yaml.write_text("base_path: /home/ian/models\n")
            held = root / comfyhost.HELD_EXTRA
            with comfyhost.without_extra_model_paths(root):
                self.assertFalse(yaml.exists())
                self.assertEqual(held.read_text(), "base_path: /home/ian/models\n")
            self.assertEqual(yaml.read_text(), "base_path: /home/ian/models\n")
            self.assertFalse(held.exists())
            held.write_text("stale\n")
            with self.assertRaises(RuntimeError):
                with comfyhost.without_extra_model_paths(root):
                    pass
            self.assertEqual(yaml.read_text(), "base_path: /home/ian/models\n")
            held.unlink()
            yaml.unlink()
            yaml.symlink_to("elsewhere")
            with self.assertRaises(RuntimeError):
                with comfyhost.without_extra_model_paths(root):
                    pass

    @unittest.skipUnless(
        (ROOT / "selftests" / "big" / "last-train-below-trailer" / "good" / "out" / "trailer.mp4").is_file(),
        "trailer.mp4 fixtures are git-ignored (82 MB) and exist only where they were generated")
    def test_score_uses_only_the_export_checks(self):
        scorer = BENCH / "evaluator" / "score.py"
        good = ROOT / "selftests" / "big" / "last-train-below-trailer" / "good"
        mutated = ROOT / "selftests" / "big" / "last-train-below-trailer" / "mutated"
        good_report = json.loads(subprocess.check_output([sys.executable, str(scorer), str(good)], text=True))
        bad_report = json.loads(subprocess.check_output([sys.executable, str(scorer), str(mutated)], text=True))
        self.assertFalse(good_report["ranked"])
        self.assertEqual(good_report["scripted_total_of_16"], 16)
        self.assertEqual(good_report["manual_unscored"], 84)
        self.assertEqual(sum(good_report["points"].values()), 16)
        self.assertFalse(good_report["checks"]["graphs"]["present"])
        self.assertLess(bad_report["scripted_total_of_16"], 16)
        self.assertEqual(bad_report["points"]["video-format"], 2)
        self.assertEqual(bad_report["points"]["audio-present"], 0)

    def test_make_fixtures_dry_run_writes_graphs(self):
        script = BENCH / "evaluator" / "make_fixtures.py"
        with tempfile.TemporaryDirectory() as tmp:
            fx, hid = Path(tmp) / "fx", Path(tmp) / "hid"
            subprocess.check_call([sys.executable, str(script), "--dry-run",
                                   "--fixture-out", str(fx), "--hidden-out", str(hid)])
            record = json.loads((fx / "plates.json").read_text())
            self.assertEqual(len(record["plates"]), 6)
            self.assertTrue((hid / "graphs" / "mechanic-front.t2i.api.json").is_file())
            self.assertFalse(list(fx.glob("*.png")))

    def test_harness_starts_a_unix_voice_socket_for_this_bench_only(self):
        inner = (ROOT / "runner" / "inner.py").read_text()
        self.assertIn("18082=/run/bench-net/voice.sock", inner)
        self.assertEqual(VOICE_BENCH, "last-train-below-trailer")
        with tempfile.TemporaryDirectory() as tmp:
            voiced = Run(VOICE_BENCH, "mock", "mock/good", "strix1", 60, "t-voice", tmp)
            voiced.ctx = {"local": None}
            script = voiced.harness_script()
            # The lab mounts its short /tmp socket folder at /run/bench-net, so the voice socket lives there.
            self.assertIn(f'ctl/gen-vo.py --serve "{voiced.remote_sock}/voice.sock"', script)
            self.assertIn("kokoro-v1_0.pth", script)
            self.assertIn("ctl/gen-vo.py --check-voices", script)
            self.assertNotIn("--listen", script)
            self.assertNotIn("0.0.0.0", script)
            self.assertIn("--comfy-port 8188", script)   # the video ComfyUI, started by the runner for this bench
            other = Run("godot-golf", "mock", "mock/good", "strix1", 60, "t-novoice", tmp)
            other.ctx = {"local": None}
            quiet = other.harness_script()
            self.assertNotIn("gen-vo.py", quiet)
            self.assertNotIn("voice.sock", quiet)

    def test_runner_starts_the_video_tree_for_the_trailer_only(self):
        from runner import comfyhost
        from runner.session import COMFY_BENCHES, VIDEO_BENCHES
        self.assertEqual(VIDEO_BENCHES, {"last-train-below-trailer"})
        self.assertFalse(VIDEO_BENCHES & COMFY_BENCHES)   # never the image tree or the image scorer flags
        src = (ROOT / "runner" / "session.py").read_text()
        self.assertIn('video = " --video" if self.bench in VIDEO_BENCHES else ""', src)
        self.assertIn('ctl/comfyhost.py start{video} --run-dir', src)
        # safetensors pins need no GGUF loader text; a GGUF pin still does
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in comfyhost.VIDEO_FILES:
                (root / name).write_bytes(b"x")
            needs_loader = any(n.endswith(".gguf") for n in comfyhost.VIDEO_FILES)
            self.assertEqual(bool(comfyhost.video_refused(root, "")), needs_loader)
            self.assertEqual(comfyhost.video_refused(root, "minimax_h3"), [])


if __name__ == "__main__":
    unittest.main()
