"""Model-tree linking and the CPU dialogue exporter. No GPU and no ComfyUI."""
import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


stage = load("stage_comfy_trees", "stage-comfy-trees.py")
voice = load("gen_vo", "gen-vo.py")


class StageTest(unittest.TestCase):
    def test_open_comfy_port_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit):
                stage.apply(tmp, True)
            self.assertEqual(list(Path(tmp).rglob("*")), [])

    def test_link_then_unlink_keeps_the_staging_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src.bin"
            src.write_bytes(b"weights")
            first = root / "comfy" / "src.bin"
            second = root / "video" / "src.bin"
            self.assertEqual(stage.link_file(src, first, 7), "linked")
            self.assertEqual(stage.link_file(src, second, 7), "linked")
            self.assertEqual(stage.link_file(src, second, 7), "kept")
            self.assertEqual(stage.unlink_if_backed(first, second), "unlinked")
            self.assertFalse(first.exists())
            self.assertEqual(second.read_bytes(), b"weights")
            self.assertEqual(src.read_bytes(), b"weights")

    def test_last_link_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "only.bin"
            src.write_bytes(b"only")
            with self.assertRaises(SystemExit):
                stage.unlink_if_backed(src, src)

    def test_wrong_size_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "a.bin"
            src.write_bytes(b"nope")
            with self.assertRaises(SystemExit):
                stage.link_file(src, Path(tmp) / "b.bin", 99)


class VoiceTest(unittest.TestCase):
    def test_sheet_plans_local_voice_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            voice_file = root / "voices" / "af_heart.pt"
            voice_file.parent.mkdir()
            voice_file.write_bytes(b"voice")
            sheet = root / "lines.json"
            sheet.write_text('[{"id": "mech_01", "voice": "af_heart", "text": "The station is closing."}]')
            jobs = voice.plan(voice.load_sheet(sheet), root / "vo", root)
            self.assertEqual(jobs[0]["wav"], root / "vo" / "mech_01.wav")
            self.assertEqual(jobs[0]["voice"], voice_file)

    def test_bad_id_and_missing_voice_are_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sheet = root / "lines.csv"
            sheet.write_text("id,voice,text\n../x,af_heart,hello\n")
            with self.assertRaises(SystemExit):
                voice.load_sheet(sheet)
            (root / "voices").mkdir()
            with self.assertRaises(SystemExit):
                voice.voice_file(root, "af_heart")

    def test_peak_normalize_lowers_only_a_hot_signal(self):
        quiet = voice.peak_normalize([0.1, -0.2])
        self.assertEqual(quiet, [0.1, -0.2])
        hot = voice.peak_normalize([1.0, -0.5])
        self.assertAlmostEqual(max(abs(sample) for sample in hot), voice.CEILING)

    def test_module_does_not_import_torch(self):
        self.assertNotIn("torch", voice.__dict__)
        self.assertEqual(os.environ["CUDA_VISIBLE_DEVICES"], "")

    def test_speak_socket_returns_a_wav_and_refuses_other_voices(self):
        with tempfile.TemporaryDirectory() as tmp:
            sock = Path(tmp) / "voice.sock"

            def synth(text, voice_name):
                self.assertEqual(voice_name, "af_heart")
                return b"RIFF" + text.encode()

            httpd = voice.bind_server(sock, synth)
            self.assertEqual(httpd.socket.family, socket.AF_UNIX)
            self.assertEqual(sock.stat().st_mode & 0o077, 0)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                status, body, ctype = voice.ask(sock, "POST", "/speak",
                                                 {"text": "The station is closing.", "voice": "af_heart"})
                self.assertEqual((status, ctype), (200, "audio/wav"))
                self.assertEqual(body, b"RIFFThe station is closing.")
                status, body, ctype = voice.ask(sock, "POST", "/speak",
                                                 {"text": "no", "voice": "ff_siwis"})   # French: not pinned
                self.assertEqual(status, 400)
                self.assertIn("not installed", body.decode())
                status, body, ctype = voice.ask(sock, "POST", "/speak", {"text": "x" * 401})
                self.assertEqual(status, 400)
                status, body, ctype = voice.ask(sock, "GET", "/voices")
                listed = json.loads(body)
                self.assertEqual(listed["voices"], sorted(voice.VOICES))
                self.assertIn({"name": "am_michael", "accent": "American", "gender": "male", "grade": "C+"},
                              listed["details"])
                self.assertNotIn("torch", voice.__dict__)
            finally:
                httpd.shutdown()
                httpd.server_close()

    def test_pinned_voices_are_english_and_hash_checked(self):
        self.assertEqual(len(voice.VOICES), 28)
        self.assertTrue(all(name[:2] in ("af", "am", "bf", "bm") for name in voice.VOICES))
        self.assertTrue(all(len(pin[0]) == 64 for pin in voice.VOICES.values()))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "voices").mkdir()
            (root / "voices" / "bm_george.pt").write_bytes(b"not the real voice")
            voice._VERIFIED.discard("bm_george")
            with self.assertRaises(ValueError) as ctx:
                voice.pinned_voice_file(root, "bm_george")
            self.assertIn("does not match", str(ctx.exception))
            with self.assertRaises(ValueError):
                voice.pinned_voice_file(root, "ff_siwis")
            problems = voice.voice_problems(root)
            self.assertEqual(len(problems), 28)   # 27 missing + one changed
            out = subprocess.run([sys.executable, str(ROOT / "scripts" / "gen-vo.py"), "--check-voices",
                                  "--model-dir", str(root)], capture_output=True, text=True)
            self.assertEqual(out.returncode, 1)
            self.assertIn("0 of 28 pinned voices ready", out.stdout)

    def test_tcp_address_is_refused(self):
        with self.assertRaises(SystemExit):
            voice.socket_path("127.0.0.1:18082")
        with self.assertRaises(SystemExit):
            voice.socket_path("voice.sock")

    def test_relay_forwards_loopback_to_the_unix_socket(self):
        with tempfile.TemporaryDirectory() as tmp:
            sock = Path(tmp) / "voice.sock"
            httpd = voice.bind_server(sock, lambda text, voice_name: b"RIFF")
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            probe = socket.socket()
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
            probe.close()
            proc = subprocess.Popen([sys.executable, str(ROOT / "runner" / "relay.py"), f"{port}={sock}"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                status = None
                for _ in range(50):
                    try:
                        import urllib.request
                        with urllib.request.urlopen(f"http://127.0.0.1:{port}/voices", timeout=1) as resp:
                            status = resp.status
                            payload = json.loads(resp.read())
                        break
                    except OSError:
                        time.sleep(0.05)
                self.assertEqual(status, 200)
                self.assertIn("af_heart", payload["voices"])
            finally:
                proc.kill()
                proc.wait()
                httpd.shutdown()
                httpd.server_close()


class ImageTreeTest(unittest.TestCase):
    def test_image_tree_rejects_the_video_model(self):
        from runner.comfyhost import image_tree_problems
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("qwen_image_2.1_bf16.safetensors", "qwen3vl_8b_bf16.safetensors",
                         "qwen_image_2.1_vae_bf16.safetensors"):
                (root / name).write_bytes(b"x")
            self.assertEqual(image_tree_problems(root), [])
            (root / "minimax_h3_fl2va_pruned_bf16.safetensors").write_bytes(b"x")
            self.assertTrue(any("video model" in item for item in image_tree_problems(root)))
