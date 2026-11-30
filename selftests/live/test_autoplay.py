"""autoplay.py: which finished runs open on this Mac by themselves, and that each opens only once."""
import sys
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import autoplay  # noqa: E402

GODOT = {"has_tar": True, "launch_kinds": ["godot", "finder"], "godot_available": True}
WEB = {"has_tar": True, "launch_kinds": ["web", "build", "finder"]}
BUILD = {"has_tar": True, "launch_kinds": ["build", "finder"]}


def run(rid, status, updated, meta):
    return {"run_id": rid, "status": status, "updated": updated, "artifacts_meta": meta}


class DueTests(unittest.TestCase):
    NOW = 10_000.0

    def due(self, runs, seen_live=(), done=()):
        return autoplay.due(runs, set(seen_live), self.NOW, set(done), self.NOW)

    def test_seen_live_then_done_launches_godot(self):
        self.assertEqual(self.due([run("a", "done", 1.0, GODOT)], seen_live={"a"}), [("a", "godot")])

    def test_recent_finish_counts_after_restart_old_one_does_not(self):
        runs = [run("new", "failed", self.NOW - 60, WEB), run("old", "done", self.NOW - 5000, GODOT)]
        self.assertEqual(self.due(runs), [("new", "web")])

    def test_skips_aborted_live_claimed_and_unarchived(self):
        runs = [run("ab", "aborted", self.NOW, GODOT), run("lv", "live", self.NOW, GODOT),
                run("cl", "done", self.NOW, GODOT), run("nt", "done", self.NOW, {"has_tar": False})]
        self.assertEqual(self.due(runs, done={"cl"}), [])

    def test_build_only_projects_are_built_and_played(self):
        self.assertEqual(self.due([run("bd", "done", self.NOW, BUILD)]), [("bd", "build")])

    def test_godot_missing_on_mac_falls_back_to_web_or_nothing(self):
        meta = {"has_tar": True, "launch_kinds": ["godot", "finder"], "godot_available": False}
        self.assertIsNone(autoplay.pick_mode(meta))


class ClaimTests(unittest.TestCase):
    def test_claim_is_once_only(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.object(autoplay, "STATE", Path(td) / ".autoplayed.json"):
            self.assertTrue(autoplay._claim("r1"))
            self.assertFalse(autoplay._claim("r1"))
            self.assertEqual(autoplay.claimed(), {"r1"})


class SandboxTests(unittest.TestCase):
    def test_godot_launch_is_wrapped_in_sandbox_exec(self):
        import artifact_preview
        with tempfile.TemporaryDirectory() as td:
            play = Path(td)
            (play / "project.godot").write_text("[application]\n")
            with mock.patch.object(artifact_preview, "extract_workspace", lambda rid, dest=None: play), \
                    mock.patch.object(artifact_preview, "find_godot_binary", lambda: "/Apps/Godot"), \
                    mock.patch.object(artifact_preview.subprocess, "Popen") as popen:
                artifact_preview.launch_on_mbp("r1", "godot")
        argv = popen.call_args[0][0]
        self.assertTrue(argv[0].endswith("sandbox-exec"))
        self.assertEqual(argv[1], "-p")
        self.assertIn("(deny network*)", argv[2])
        self.assertIn("(deny lsopen)", argv[2])
        allow_read = next(line for line in argv[2].splitlines() if line.startswith("(allow file-read* "))
        self.assertIn(f'(subpath "{play}")', allow_read)
        self.assertIn("(deny process-exec)", argv[2])
        self.assertIn('(allow process-exec (literal "/Apps/Godot"))', argv[2])
        self.assertEqual(argv[3:], ["/Apps/Godot", "--path", str(play), "--print-fps"])   # frame times, unscored

    def test_refuses_without_sandbox_exec(self):
        import artifact_preview
        with mock.patch.object(artifact_preview.shutil, "which", lambda name: None), \
                mock.patch.object(artifact_preview, "Path", lambda p: mock.Mock(exists=lambda: False)):
            with self.assertRaises(ValueError):
                artifact_preview.sandboxed(["/Apps/Godot"], "/tmp/x")


class BuildTests(unittest.TestCase):
    """The Build button and autoplay of build-type projects (26 Nov: a Halogen C++ typing tutor failed to build here)."""

    def setUp(self):
        import artifact_preview
        self.ap = artifact_preview
        self.td = tempfile.TemporaryDirectory()
        self.play = Path(self.td.name).resolve() / "play"
        (self.play / "bench").mkdir(parents=True)
        (self.play / "bench" / "run.sh").write_text("#!/bin/bash\n")
        (self.play / "CMakeLists.txt").write_text("project(x)\n")

    def tearDown(self):
        self.td.cleanup()

    def launch(self, popen_wait=None):
        calls = []
        run_result = mock.Mock(returncode=0, stdout="built\n", stderr="")

        def popen(argv, **kw):
            calls.append((argv, kw))
            proc = mock.Mock()
            if popen_wait is None:
                proc.wait.side_effect = subprocess.TimeoutExpired(argv, 4)
            else:
                proc.wait.return_value = popen_wait
            return proc
        with mock.patch.object(self.ap, "extract_workspace", lambda rid, dest=None: self.play), \
                mock.patch.object(self.ap, "LOG_ROOT", Path(self.td.name) / "logs"), \
                mock.patch.object(self.ap.subprocess, "run", return_value=run_result) as run_, \
                mock.patch.object(self.ap.subprocess, "Popen", side_effect=popen):
            res = self.ap.launch_on_mbp("r1", "build")
        return res, run_, calls

    def test_build_and_play_run_inside_the_sandbox_with_the_toolchain(self):
        res, run_, calls = self.launch()
        self.assertTrue(res["ok"] and res["launched"])
        argv = run_.call_args[0][0]
        self.assertTrue(argv[0].endswith("sandbox-exec"))
        self.assertEqual(argv[3:], ["/bin/bash", "bench/run.sh", "build"])
        self.assertIn("(deny network*)", argv[2])
        self.assertIn('(subpath "/opt/homebrew")', argv[2])
        play_argv = calls[0][0]
        self.assertTrue(play_argv[0].endswith("sandbox-exec"))
        self.assertEqual(play_argv[3:], ["/bin/bash", "bench/run.sh", "play"])
        env = run_.call_args[1]["env"]
        self.assertTrue(env["XDG_STATE_HOME"].startswith(str(self.play)))
        self.assertTrue(env["XDG_RUNTIME_DIR"].startswith(str(self.play)))

    def test_a_play_that_quits_at_once_is_reported(self):
        res, _, _ = self.launch(popen_wait=1)
        self.assertFalse(res["ok"])
        self.assertIn("quit straight away", res["message"])

    def test_cmake_cache_from_the_run_box_is_removed_but_a_local_one_kept(self):
        foreign = self.play / "build"
        foreign.mkdir()
        (foreign / "CMakeCache.txt").write_text("CMAKE_HOME_DIRECTORY:INTERNAL=/work\n")
        local = self.play / "build-mac"
        local.mkdir()
        (local / "CMakeCache.txt").write_text(f"CMAKE_HOME_DIRECTORY:INTERNAL={self.play}\n")
        self.assertEqual(self.ap.drop_foreign_cmake_caches(self.play), ["build"])
        self.assertFalse(foreign.exists())
        self.assertTrue(local.exists())

    def test_font_variables_read_by_the_source_get_a_mac_font(self):
        (self.play / "src").mkdir()
        (self.play / "src" / "app.cpp").write_text('const char* f = getenv("TT_FONT"); getenv("HOME");\n')
        with mock.patch.object(self.ap, "MAC_FONTS", (str(self.play / "CMakeLists.txt"),)):
            self.assertEqual(self.ap.font_env(self.play), {"TT_FONT": str(self.play / "CMakeLists.txt")})


class BuildHardeningTests(unittest.TestCase):
    """26 Nov security review of d62f828: env secrets, planted symlinks, the exec and service allowlist, the preview."""

    def setUp(self):
        import artifact_preview
        self.ap = artifact_preview
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name).resolve()

    def tearDown(self):
        self.td.cleanup()

    def test_model_code_gets_no_secrets_from_the_lab_environment(self):
        with mock.patch.dict(self.ap.os.environ, {"GEMINI_API_KEY": "x", "GITHUB_MCP_TOKEN": "y", "HOME": "/Users/t"}):
            for env in (self.ap.minimal_env(), self.ap.build_env()):
                self.assertNotIn("GEMINI_API_KEY", env)
                self.assertNotIn("GITHUB_MCP_TOKEN", env)
                self.assertEqual(env["HOME"], "/Users/t")

    def test_build_profile_denies_jobs_keychain_and_escape_tools(self):
        prof = self.ap.sandbox_profile("/bin/bash", self.root, self.ap.TOOLCHAIN_DIRS)
        self.assertIn("(deny job-creation)", prof)
        self.assertIn('(global-name "com.apple.secd")', prof)
        for tool in ("/bin/launchctl", "/usr/bin/osascript", "/usr/bin/open", "/usr/bin/security"):
            self.assertIn(f'(literal "{tool}")', prof)
        # the named denials come after the folder allowances, so they win
        self.assertGreater(prof.rindex('(literal "/bin/launchctl")'), prof.index('(subpath "/bin")'))

    def test_host_log_does_not_follow_a_planted_symlink(self):
        target = self.root / "victim.txt"
        target.write_text("keep me")
        with mock.patch.object(self.ap, "LOG_ROOT", self.root / "logs"):
            (self.root / "logs").mkdir()
            (self.root / "logs" / "run-play.log").symlink_to(target)
            path, fh = self.ap.open_host_log("run-play")
            with fh:
                fh.write("game output")
        self.assertEqual(target.read_text(), "keep me")
        self.assertFalse(path.is_symlink())

    def test_safe_dir_replaces_a_planted_symlink(self):
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        (self.root / ".lab-runtime").symlink_to(elsewhere)
        made = self.ap.safe_dir(self.root / ".lab-runtime")
        self.assertTrue(made.is_dir() and not made.is_symlink())
        self.ap.safe_dir(made / "state")
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_preview_refuses_symlinks_and_sends_a_no_network_policy(self):
        import http.client
        site = self.root / "site"
        site.mkdir()
        (site / "index.html").write_text("ok")
        (self.root / "secret.txt").write_text("SECRET")
        (site / "leak.txt").symlink_to(self.root / "secret.txt")
        port = self.ap._start_web_preview("selftest-preview", site)
        try:
            for path, want in (("/index.html", 200), ("/leak.txt", 404), ("/../secret.txt", 404)):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", path)
                resp = conn.getresponse()
                body = resp.read()
                self.assertEqual(resp.status, want, path)
                self.assertNotIn(b"SECRET", body)
                self.assertIn("connect-src 'self'", resp.getheader("Content-Security-Policy") or "")
        finally:
            srv = self.ap._preview_servers.pop("selftest-preview")["server"]
            srv.shutdown()
            srv.server_close()

    def test_preview_index_fallback_and_nested_links_are_refused(self):
        """Second review (26 Nov): '/' served index.html without checking it; a linked folder mid-path."""
        import http.client
        site = self.root / "site2"
        (site / "real").mkdir(parents=True)
        (site / "real" / "page.html").write_text("fine")
        (self.root / "secret.txt").write_text("SECRET")
        (site / "index.html").symlink_to(self.root / "secret.txt")
        (site / "linked").symlink_to(self.root)
        port = self.ap._start_web_preview("selftest-preview2", site)
        try:
            for path, want in (("/", 404), ("/index.html", 404), ("/linked/secret.txt", 404),
                               ("/real/page.html", 200), ("/real", 301), ("/real/", 404)):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", path)
                resp = conn.getresponse()
                body = resp.read()
                self.assertEqual(resp.status, want, path)
                self.assertNotIn(b"SECRET", body)
        finally:
            srv = self.ap._preview_servers.pop("selftest-preview2")["server"]
            srv.shutdown()
            srv.server_close()

    def test_preview_refuses_a_dist_folder_that_is_a_link_and_ignores_later_swaps(self):
        """Third review (26 Nov): the served folder itself was realpath'd, so dist -> $HOME would be served."""
        import http.client
        play = self.root / "play3"
        (play / "dist").mkdir(parents=True)
        (play / "dist" / "index.html").write_text("built page")
        (self.root / "home").mkdir()
        (self.root / "home" / "index.html").write_text("SECRET")
        (play / "linked-dist").symlink_to(self.root / "home")
        with self.assertRaises(ValueError):
            self.ap._start_web_preview("selftest-preview3", play / "linked-dist", anchor=play)
        port = self.ap._start_web_preview("selftest-preview3", play / "dist", anchor=play)
        try:
            # a running build swaps dist for a link after the server started: still the original folder
            (play / "dist").rename(play / "dist-old")
            (play / "dist").symlink_to(self.root / "home")
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/")
            resp = conn.getresponse()
            body = resp.read()
            self.assertEqual(resp.status, 200)
            self.assertEqual(body, b"built page")
        finally:
            self.ap._close_preview(self.ap._preview_servers.pop("selftest-preview3"))

    def test_folder_fd_outlives_a_stop_until_the_last_request_lets_go(self):
        """Fourth review (26 Nov): stopping a preview closed the fd under requests still in flight."""
        fd = self.ap.os.open(self.root, self.ap.os.O_RDONLY | self.ap.os.O_DIRECTORY)
        holder = self.ap._RootFd(fd)
        self.assertEqual(holder.acquire(), fd)      # a request is using it
        holder.close()                               # the preview is stopped meanwhile
        self.ap.os.fstat(fd)                         # still open: no reuse possible
        self.assertIsNone(holder.acquire())          # new requests are refused
        holder.release()                             # the last request finishes
        with self.assertRaises(OSError):
            self.ap.os.fstat(fd)                     # now closed

    def test_sandbox_profile_blocks_home_reads_and_the_preference_service(self):
        prof = self.ap.sandbox_profile("/bin/bash", self.root / "play", self.ap.TOOLCHAIN_DIRS)
        home = str(Path.home())
        self.assertIn(f'(deny file-read* (subpath "{home}"))', prof)
        self.assertLess(prof.index(f'(deny file-read* (subpath "{home}"))'), prof.index(f'(allow file-read* (subpath "{self.root / "play"}")'))
        self.assertIn('(global-name "com.apple.cfprefsd.agent")', prof)


if __name__ == "__main__":
    unittest.main()
