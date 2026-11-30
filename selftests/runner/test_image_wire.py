"""Image-score arguments and the split-box model dial. No SSH, no ComfyUI, no GPU."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from runner import egress  # noqa: E402
from runner.comfyhost import VIDEO_FILES, video_refused  # noqa: E402
from runner.session import (  # noqa: E402
    COMFY_URL, Run, egress_model_args, fixture_cache, image_fixture_files, image_input_errors, image_score_flags,
)


def running(host="strix2"):
    return {"host": host, "online": True, "models": [{
        "preset": "q", "state": "running", "port": 18083, "ctx": 65536, "running_ctx": 65536,
        "engine": "llama.cpp", "arch": "qwen", "gib": 1.0,
    }]}


class ScoreArgvTest(unittest.TestCase):
    def setUp(self):   # these tests build dummy caches to check staging; the lock has its own tests
        p = mock.patch("runner.fixtures.image_lock_problems", return_value=[])
        p.start()
        self.addCleanup(p.stop)

    def test_flags_use_the_pristine_copy_and_loopback_comfy(self):
        remote = '"$HOME/.cache/bench-runs/img1"'
        idle = image_score_flags("comfyui-game-trailer", remote, False)
        self.assertIn(f"--fixture {remote}/pristine", idle)
        self.assertNotIn("work/fixture", idle)
        self.assertNotIn("--hidden", idle)
        self.assertNotIn("--comfy", idle)
        live = image_score_flags("comfyui-game-trailer", remote, True)
        self.assertIn(f"--comfy {COMFY_URL}", live)
        self.assertEqual(COMFY_URL, "http://127.0.0.1:8188")
        hidden = image_score_flags("comfyui-damage-states", remote, True)
        self.assertIn(f"--hidden {remote}/hidden", hidden)
        self.assertNotIn("work/fixture", hidden)
        self.assertNotIn("/work/hidden", hidden)
        self.assertEqual(image_score_flags("godot-golf", remote, True), "")

    def test_missing_fixtures_fail_closed_and_create_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            before = sorted(root.rglob("*"))
            errors = image_input_errors("comfyui-damage-states", root)
            self.assertEqual(before, sorted(root.rglob("*")))
            text = "; ".join(errors)
            self.assertIn("pristine fixture", text)
            self.assertIn("hidden inputs", text)
            self.assertIn("make_fixtures.py", text)
            with self.assertRaises(FileNotFoundError):
                image_fixture_files("comfyui-game-trailer", root)
            self.assertEqual(image_input_errors("godot-golf", root), [])
            with self.assertRaises(ValueError):
                fixture_cache(ROOT)

    def test_hidden_is_staged_outside_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bench = root / "comfyui-damage-states"
            still = bench / "fixture" / "stills"
            still.mkdir(parents=True)
            (still / "a.png").write_bytes(b"png")
            secret = bench / "hidden" / "sources"
            secret.mkdir(parents=True)
            (secret / "foundry.png").write_bytes(b"hid")
            masks = bench / "hidden" / "masks"
            masks.mkdir()
            (masks / "foundry_flood.png").write_bytes(b"mask")
            files = image_fixture_files("comfyui-damage-states", root)
            self.assertIn("work/fixture/stills/a.png", files)
            self.assertIn("pristine/stills/a.png", files)
            self.assertEqual(files["work/fixture/stills/a.png"], files["pristine/stills/a.png"])
            self.assertIn("hidden/sources/foundry.png", files)
            self.assertNotIn("work/fixture/sources/foundry.png", files)
            self.assertTrue(all(not key.startswith("work/") for key in files if key.startswith("hidden/")))
            link = still / "leak.png"
            link.symlink_to(secret / "foundry.png")
            with self.assertRaises(FileNotFoundError) as caught:
                image_fixture_files("comfyui-damage-states", root)
            self.assertIn("symlink", str(caught.exception))

    def test_score_refuses_before_any_remote_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp) / "runs"
            cache = Path(tmp) / "cache"
            cache.mkdir()
            previous = os.environ.get("BENCH_FIXTURE_ROOT")
            os.environ["BENCH_FIXTURE_ROOT"] = str(cache)

            class Host:
                def run(self, *args, **kwargs):
                    raise AssertionError("score started a remote command")

            try:
                run = Run("comfyui-damage-states", "mock", "mock/good", "strix1", 60, "t-score", runs,
                          model_host="strix2")
                run.host = Host()
                run.comfy_started = True
                with self.assertRaises(FileNotFoundError) as caught:
                    run.score()
            finally:
                if previous is None:
                    os.environ.pop("BENCH_FIXTURE_ROOT", None)
                else:
                    os.environ["BENCH_FIXTURE_ROOT"] = previous
            self.assertIn("refusing to score", str(caught.exception))
            self.assertIn("pristine fixture", str(caught.exception))
            self.assertIn("hidden inputs", str(caught.exception))
            self.assertEqual(run.model_host, "strix2")


class DialTest(unittest.TestCase):
    def test_ssh_w_targets_loopback_on_the_alias(self):
        argv = egress.ssh_w_argv(18083, "strix1", "/tmp/bench-cm")
        self.assertEqual(argv, [
            "ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "-o", "ControlMaster=auto",
            "-o", "ControlPath=/tmp/bench-cm/%C", "-o", "ControlPersist=300",
            "-W", "127.0.0.1:18083", "strix1",
        ])
        self.assertNotIn("bash", argv)
        self.assertNotIn("-L", argv)
        self.assertNotIn("0.0.0.0", " ".join(argv))
        self.assertNotIn("50052", " ".join(argv))
        for bad in ("STRIX1", "strix 1", "strix1;rm", "../strix1", ""):
            with self.assertRaises(ValueError):
                egress.ssh_w_argv(18083, bad, "/tmp/bench-cm")
        with self.assertRaises(ValueError):
            egress.ssh_w_argv(18082, "strix1", "/tmp/bench-cm")
        with self.assertRaises(ValueError):
            egress.ssh_w_argv(8188, "strix1", "/tmp/bench-cm")

    def test_same_host_stays_a_local_socket_and_comfy_ignores_the_peer(self):
        self.assertEqual(egress.model_dial(18083, None, "strix2", "/tmp/bench-cm"), ("tcp", "127.0.0.1", 18083))
        self.assertEqual(egress.model_dial(18083, "strix2", "strix2", "/tmp/bench-cm"), ("tcp", "127.0.0.1", 18083))
        kind, argv = egress.model_dial(18083, "strix1", "strix2", "/tmp/bench-cm")
        self.assertEqual(kind, "ssh-w")
        self.assertEqual(argv[-2:], ["127.0.0.1:18083", "strix1"])
        self.assertEqual(egress.dial_plan("comfy", 8188, "strix1", "strix2"), ("tcp", "127.0.0.1", 8188))
        with self.assertRaises(ValueError):
            egress.dial_plan("comfy", 8189, "strix1", "strix2")
        self.assertEqual(egress.model_log_target(18083, "strix1", "strix2"), "127.0.0.1:18083 via strix1")
        self.assertEqual(egress.model_log_target(18083, "strix2", "strix2"), "127.0.0.1:18083")
        self.assertNotIn("0.0.0.0", egress.model_log_target(18083, "strix1", "strix2"))

    def test_bad_host_exits_before_a_dial(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run([sys.executable, str(ROOT / "runner/egress.py"), "--dir", tmp,
                                   "--model-port", "18083", "--model-host", "Bad Host", "--max-seconds", "1"],
                                  capture_output=True, text=True, timeout=10)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("Invalid host", proc.stderr)
            self.assertEqual(list(Path(tmp).glob("*")), [])
            proc = subprocess.run([sys.executable, str(ROOT / "runner/egress.py"), "--dir", tmp,
                                   "--model-port", "22", "--model-host", "strix1", "--max-seconds", "1"],
                                  capture_output=True, text=True, timeout=10)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("18083", proc.stderr)
            self.assertEqual(list(Path(tmp).glob("*")), [])


class PreflightDialTest(unittest.TestCase):
    """The split-box dial only. The lab's fixture gate (runner/fixtures.py) refuses comfyui-game-trailer until its
    fixtures are frozen; that refusal has its own tests, so it is stubbed out here."""

    def setUp(self):
        from unittest import mock
        from runner import session as session_mod
        patcher = mock.patch.object(session_mod.fixturelib, "resolve", lambda bench, **kw: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_comfy_cell_reads_the_preset_on_the_llm_host(self):
        seen = []

        def probe(host):
            seen.append(host)
            if host == "strix1":
                return {"host": host, "online": True, "models": [
                    {"preset": "glm", "state": "stopped", "port": None}]}
            return running(host)

        with tempfile.TemporaryDirectory() as tmp:
            run = Run("comfyui-game-trailer", "mock", "local/q", "strix1", 600, "t-dial", tmp,
                      probe=probe, model_host="strix2")
            run.preflight()
            self.assertEqual(seen, ["strix1", "strix2"])
            self.assertEqual(run.ctx["local"]["host"], "strix2")
            self.assertEqual(run.ctx["local"]["port"], 18083)
            script = run.harness_script()
            self.assertIn("--model-port 18083", script)
            self.assertIn("--model-host strix2", script)
            self.assertIn("--comfy-port 8188", script)
            self.assertNotIn("0.0.0.0", script)
            self.assertNotIn("50052", script)
            self.assertEqual(egress_model_args(run.ctx["local"], "strix1"), "--model-port 18083 --model-host strix2")
            self.assertEqual(egress_model_args(run.ctx["local"], "strix2"), "--model-port 18083")

    def test_same_host_does_not_ssh_and_a_stopped_preset_names_the_model_host(self):
        def probe(host):
            if host != "strix2":
                raise AssertionError(host)
            return running(host)

        with tempfile.TemporaryDirectory() as tmp:
            run = Run("godot-golf", "mock", "local/q", "strix2", 600, "t-local", tmp,
                      probe=probe, model_host="strix2")
            self.assertIsNone(run.model_host)
            run.preflight()
            self.assertNotIn("--model-host", run.harness_script())
            stopped = running("strix1")
            stopped["models"] = [dict(stopped["models"][0], state="stopped")]

            def split(host):
                if host == "strix2":
                    return {"host": host, "online": True, "models": []}
                return stopped

            other = Run("comfyui-game-trailer", "mock", "local/q", "strix2", 600, "t-down", tmp, probe=split,
                        model_host="strix1")
            with self.assertRaises(RuntimeError) as caught:
                other.preflight()
            self.assertIn("strix1", str(caught.exception))
            self.assertIn("stopped", str(caught.exception))


class VideoRefuseTest(unittest.TestCase):
    def test_gguf_pins_need_the_h3_loader_and_safetensors_pins_do_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in VIDEO_FILES:
                (root / name).write_bytes(b"")
            refused = video_refused(root, "qwen_image, wan, ltxv")
            if any(n.endswith(".gguf") for n in VIDEO_FILES):
                self.assertTrue(any("minimax_h3" in item for item in refused))
            else:   # the bf16 pins load with ComfyUI's own loaders
                self.assertEqual(refused, [])
            self.assertEqual(video_refused(root, "architecture minimax_h3"), [])
            self.assertTrue(any("missing video model tree" in item for item in video_refused(root / "nope", "minimax_h3")))


if __name__ == "__main__":
    unittest.main()
