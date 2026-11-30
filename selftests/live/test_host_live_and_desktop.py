"""Offline tests for synthetic host-side ComfyUI/GPU jobs in Watch AI Work and desktop preview/Screen Sharing routes.

    python3 -m unittest selftests/live/test_host_live_and_desktop.py -v
"""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import artifact_preview  # noqa: E402
import host_desktop  # noqa: E402
import probe_telemetry  # noqa: E402
import runs_view  # noqa: E402


def hexpath(text):
    return text.encode("utf-8").hex()


class ComfyWorkspaceProbeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        (self.home / "secret").mkdir()
        (self.home / "secret" / "key").write_text("PRIVATE")
        comfy_dir = self.home / ".cache" / "bench-comfy-video"
        comfy_dir.mkdir(parents=True)
        (comfy_dir / "comfy.log").write_bytes(
            b"[INFO] got prompt\n"
            b"\r  5%|#         | 1/20 [00:07<02:15, 7.13s/it]"
            b"\r 50%|#####     | 10/20 [00:54<00:54, 5.44s/it]\n"
            b"[INFO] Prompt executed in 112.85 seconds\n"
        )
        fix_dir = self.home / ".cache" / "bench-fixtures"
        stills = fix_dir / "comfyui-game-trailer" / "fixture" / "stills"
        stills.mkdir(parents=True)
        (fix_dir / "make.log").write_text("built platform.png\nbuilt worker.png\n")
        (stills / "platform.png").write_bytes(b"\x89PNG\r\n\x1a\nfake-png")
        os.symlink(self.home / "secret" / "key", fix_dir / "evil-link.txt")

    def tearDown(self):
        self.tmp.cleanup()

    def probe(self, *args):
        out = subprocess.run(
            [sys.executable, str(ROOT / "probe_workspace.py"), *args],
            capture_output=True, text=True, timeout=10,
            env={**os.environ, "HOME": str(self.home)},
        )
        return json.loads(out.stdout)

    def test_comfy_log_splits_cr_tqdm_and_tracks_offsets(self):
        first = self.probe("comfy-log", "0")
        self.assertFalse(first["missing"])
        self.assertEqual(first["log_rel"], "bench-comfy-video/comfy.log")
        self.assertIn("[INFO] got prompt", first["lines"])
        self.assertTrue(any("50%|" in ln for ln in first["lines"]))
        self.assertEqual(first["fixture_lines"], ["built platform.png", "built worker.png"])
        log_file = self.home / ".cache" / "bench-comfy-video" / "comfy.log"
        with log_file.open("ab") as fh:
            fh.write(b"\r 75%|#######   | 15/20 [01:20<00:26, 5.40s/it]\r")
        second = self.probe("comfy-log", str(first["next"]))
        self.assertEqual(len(second["lines"]), 1)
        self.assertIn("75%|", second["lines"][0])

    def test_comfy_list_read_media_and_symlink_safety(self):
        listed = {e["path"]: e for e in self.probe("comfy-list")["entries"]}
        self.assertIn("fixtures/comfyui-game-trailer/fixture/stills/platform.png", listed)
        self.assertIn("logs/bench-comfy-video/comfy.log", listed)
        self.assertEqual(listed["fixtures/evil-link.txt"]["type"], "link")

        read_ok = self.probe("comfy-read", hexpath("fixtures/make.log"))
        self.assertIn("built platform.png", read_ok["text"])

        media_ok = self.probe("comfy-media", hexpath("fixtures/comfyui-game-trailer/fixture/stills/platform.png"))
        self.assertEqual(base64.b64decode(media_ok["b64"]), b"\x89PNG\r\n\x1a\nfake-png")

        for bad in (
            "fixtures/evil-link.txt",
            "fixtures/../../secret/key",
            "logs/../secret/key",
            "logs/other-dir/foo.log",
            "other/file.txt",
        ):
            res = self.probe("comfy-read", hexpath(bad))
            self.assertIn("error", res, bad)
            self.assertNotIn("PRIVATE", json.dumps(res))


class HostJobSynthesisTests(unittest.TestCase):
    def setUp(self):
        with runs_view._host_jobs_lock:
            runs_view._host_jobs.clear()

    def tearDown(self):
        with runs_view._host_jobs_lock:
            runs_view._host_jobs.clear()

    def test_sync_host_jobs_for_comfyui_and_suppresses_when_real_run_live(self):
        now = time.time()
        live_hosts = {
            "strix1": {
                "online": True,
                "gpu_lock": {"held": True, "owner": "runner", "run_id": "media-fix-2026-11-27", "started": now - 120},
                "comfyui": {
                    "up": True, "port": 8188, "pid": 1234, "tree": "bench-video", "version": "0.46.3",
                    "running": 1, "pending": 0, "step_pct": 45, "step_cur": 9, "step_tot": 20,
                    "last_line": "45%|████ | 9/20 [00:49<01:00, 5.50s/it]", "log_bytes": 9105,
                },
            },
            "strix2": {"online": True, "gpu_lock": {"held": False}, "comfyui": None},
        }
        syn = runs_view.sync_host_jobs(live_hosts, existing_runs=[])
        self.assertEqual(len(syn), 1)
        job = syn[0]
        self.assertEqual(job["run_id"], "hostjob-strix1--media-fix-2026-11-27")
        self.assertEqual(job["status"], "live")
        self.assertTrue(job["synthetic"])
        self.assertEqual(job["model"], "ComfyUI (bench-video)")
        self.assertEqual(runs_view.parse_hostjob(job["run_id"]), ("strix1", "media-fix-2026-11-27"))
        self.assertEqual(runs_view.run_detail(job["run_id"])["run_id"], job["run_id"])

        # When a real non-ComfyUI benchmark is live on strix1, ComfyUI is STILL surfaced concurrently!
        real_golf = [{"run_id": "v3-glm-golf", "host": "strix1", "benchmark": "godot-golf", "status": "live"}]
        syn2 = runs_view.sync_host_jobs(live_hosts, existing_runs=real_golf)
        self.assertEqual(len(syn2), 1)
        self.assertEqual(syn2[0]["kind"], "comfyui")

        # When a real comfyui-* benchmark owns ComfyUI and holds the lock, suppress duplicate synthetic ComfyUI job
        real_comfy = [{"run_id": "media-fix-2026-11-27", "host": "strix1", "benchmark": "comfyui-damage-states", "status": "live"}]
        syn3 = runs_view.sync_host_jobs(live_hosts, existing_runs=real_comfy)
        self.assertEqual(syn3, [])

        # Multiple concurrent host workloads (ComfyUI + untracked bench-sandbox + distinct GPU lock) all surface
        multi_hosts = {
            "strix1": {
                "online": True,
                "gpu_lock": {"held": True, "owner": "grokbot", "run_id": "tune-42", "started": now - 60},
                "comfyui": {"up": True, "port": 8188, "pid": 1234, "tree": "bench-video", "running": 1, "pending": 0},
                "sandboxes": [{"name": "bench-extra-run", "image": "bench-sandbox:latest", "status": "Up 2 minutes"}],
            },
        }
        syn4 = runs_view.sync_host_jobs(multi_hosts, existing_runs=real_golf)
        self.assertEqual(len(syn4), 2)
        self.assertEqual({j["kind"] for j in syn4}, {"comfyui", "sandbox"})

    def test_hostjob_transcript_and_media_route_over_remote_probe(self):
        rid = "hostjob-strix1--media-fix-2026-11-27"
        fake_log = {
            "start": 0, "next": 80, "size": 80, "reset": False, "missing": False, "behind": 0,
            "log_rel": "bench-comfy-video/comfy.log",
            "fixture_lines": ["done station.png"],
            "lines": ["[INFO] got prompt", "50%|#####| 10/20 [00:50<00:50]", "ERROR failed load"],
        }
        with mock.patch.object(runs_view, "_remote", return_value=fake_log) as rmock:
            tr = runs_view.transcript(rid, None, hosts=["strix1", "strix2"])
        rmock.assert_called_once_with("strix1", ["comfy-log"])
        self.assertEqual([e["k"] for e in tr["events"]], ["step", "step", "status", "error"])

        png = b"\x89PNG\r\n\x1a\nimg"
        with mock.patch.object(runs_view, "_remote", return_value={"path": "fixtures/a.png", "size": len(png), "b64": base64.b64encode(png).decode()}):
            data, mime = artifact_preview.read_media_any(rid, "fixtures/a.png", ["strix1", "strix2"])
        self.assertEqual((data, mime), (png, "image/png"))

        with self.assertRaises(ValueError):
            runs_view.transcript(rid, 0, hosts=["strix2"])


class TelemetryProbeHelpersTests(unittest.TestCase):
    def test_gpu_lock_and_tqdm_progress_parser(self):
        line, step = probe_telemetry._last_progress_line("\r  0%| | 0/20\r 45%|████▌ | 9/20 [00:49<01:00, 5.50s/it]")
        self.assertIn("9/20", line)
        self.assertEqual((step["pct"], step["cur"], step["tot"]), (45, 9, 20))

        with tempfile.TemporaryDirectory() as tmp:
            fake_proc = Path(tmp) / "proc"
            (fake_proc / "4242").mkdir(parents=True)
            lock_file = Path(tmp) / "bench-gpu.lock"
            lock_file.write_text(json.dumps({"owner": "runner", "run_id": "media-fix", "host_pid": 4242, "started": 1700000000.0}))
            with mock.patch.object(probe_telemetry, "PROC", str(fake_proc)), mock.patch.object(probe_telemetry, "LOCK_PATH", str(lock_file)):
                held = probe_telemetry._gpu_lock(time.time())
                self.assertTrue(held["held"])
                self.assertEqual(held["run_id"], "media-fix")
                # Dead PID reports held=False
                lock_file.write_text(json.dumps({"owner": "runner", "run_id": "dead", "host_pid": 99999}))
                self.assertFalse(probe_telemetry._gpu_lock(time.time())["held"])


class HostDesktopTests(unittest.TestCase):
    def test_screen_capture_validation_and_caching(self):
        host_desktop._screen_cache.clear()
        jpg = b"\xff\xd8\xff\xe0fakejpeg"
        reply = json.dumps({"ok": True, "bytes": len(jpg), "b64": base64.b64encode(jpg).decode()})
        with mock.patch.object(host_desktop.fleet, "ssh", return_value=reply) as ssh_mock:
            out1 = host_desktop.capture_screen("strix1", ["strix1", "strix2"])
            out2 = host_desktop.capture_screen("strix1", ["strix1", "strix2"])
        self.assertEqual(out1, jpg)
        self.assertEqual(out2, jpg)
        self.assertEqual(ssh_mock.call_count, 1)  # served from 1 s cache
        with self.assertRaises(ValueError):
            host_desktop.capture_screen("evilhost", ["strix1", "strix2"])

    def test_open_screen_sharing_validates_and_never_exposes_ip(self):
        fake_ssh_g = subprocess.CompletedProcess(["ssh", "-G", "strix1"], 0, stdout="user ian\nhostname 192.0.2.10\nport 22\n", stderr="")
        with mock.patch.object(host_desktop.subprocess, "run", return_value=fake_ssh_g), \
             mock.patch.object(host_desktop.subprocess, "Popen") as popen_mock, \
             mock.patch.object(host_desktop.sys, "platform", "darwin"):
            res = host_desktop.open_screen_sharing("strix1", ["strix1", "strix2"])
        self.assertTrue(res["ok"])
        self.assertNotIn("192.0.2.10", json.dumps(res))
        popen_mock.assert_called_once()
        self.assertEqual(popen_mock.call_args[0][0], ["open", "vnc://192.0.2.10"])

        # Reject invalid/injected hostname
        bad_ssh_g = subprocess.CompletedProcess(["ssh", "-G", "strix1"], 0, stdout="hostname evil;rm -rf /\n", stderr="")
        with mock.patch.object(host_desktop.subprocess, "run", return_value=bad_ssh_g):
            with self.assertRaises(ValueError):
                host_desktop.resolve_vnc_target("strix1", ["strix1", "strix2"])

    def test_send_input_validates_payload_and_invalidates_screen_cache(self):
        host_desktop._screen_cache["strix1"] = (time.monotonic(), b"cached")
        fake_worker = mock.MagicMock()
        fake_worker.send.return_value = {"ok": True, "action": "click"}
        with mock.patch.object(host_desktop, "_worker_for", return_value=fake_worker):
            res = host_desktop.send_input("strix1", ["strix1", "strix2"], {"action": "click", "x": 0.5, "y": 0.25, "button": "right"})
        self.assertTrue(res["ok"])
        self.assertNotIn("strix1", host_desktop._screen_cache)
        sent = fake_worker.send.call_args[0][0]
        self.assertEqual((sent["action"], sent["button_code"], sent["x"], sent["y"]), ("click", 273, 0.5, 0.25))

        # Validation rejects bad actions, out-of-range coords, bad keys, NUL text, unknown hosts
        self.assertEqual(host_desktop.validate_input_payload({"action": "omarchy", "cmd": "dismiss_notifs"}),
                         {"action": "omarchy", "cmd": "dismiss_notifs"})
        self.assertEqual(host_desktop.validate_input_payload({"action": "omarchy", "cmd": "win_maximize"}),
                         {"action": "omarchy", "cmd": "win_maximize"})
        self.assertEqual(host_desktop.validate_input_payload({"action": "open_url", "port": 8188}),
                         {"action": "open_url", "port": 8188})
        for bad in (
            {"action": "exec"},
            {"action": "omarchy", "cmd": "rm -rf /"},
            {"action": "open_url", "port": 22},
            {"action": "open_url", "port": "8188"},
            {"action": "click", "x": 2.5, "y": 0.5},
            {"action": "click", "x": 0.5, "y": 0.5, "button": "extra"},
            {"action": "key", "key": "Return;rm -rf /", "mods": []},
            {"action": "key", "key": "Return", "mods": ["super_evil"]},
            {"action": "type", "text": ""},
            {"action": "type", "text": "a\x00b"},
            {"action": "type", "text": "x" * 501},
        ):
            with self.assertRaises(ValueError, msg=repr(bad)):
                host_desktop.validate_input_payload(bad)
        with self.assertRaises(ValueError):
            host_desktop.send_input("otherhost", ["strix1"], {"action": "wake"})


if __name__ == "__main__":
    unittest.main()
