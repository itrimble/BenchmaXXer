"""Offline tests for the session file preview: probe `media` mode, live/tar media fallback, and open-on-Mac.

No host, SSH or macOS app is touched: probe_workspace.py runs against a fake HOME, runs_view lookups and
subprocess.Popen are replaced for the duration of each test.
"""
import base64
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import artifact_preview  # noqa: E402
import runs_view  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


class ProbeMediaModeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        home = Path(self.tmp.name)
        (home / "secret").mkdir()
        (home / "secret" / "key.png").write_bytes(b"PRIVATE")
        work = home / ".cache" / "bench-runs" / "r1" / "work"
        (work / "art").mkdir(parents=True)
        (work / "art" / "shot.png").write_bytes(PNG)
        (work / "run.command").write_text("#!/bin/sh\necho hi\n")
        with open(work / "huge.png", "wb") as fh:
            fh.truncate(9 * 1024 * 1024)
        os.symlink(home / "secret" / "key.png", work / "link.png")
        os.symlink(home / "secret", work / "dirlink")
        os.mkfifo(work / "pipe.png")
        self.home = home

    def tearDown(self):
        self.tmp.cleanup()

    def probe(self, *args):
        out = subprocess.run([sys.executable, str(ROOT / "probe_workspace.py"), *args], capture_output=True, text=True,
                             timeout=10, env={**os.environ, "HOME": str(self.home)})
        return json.loads(out.stdout)

    def media(self, rel):
        return self.probe("media", "r1", rel.encode().hex())

    def test_reads_allowlisted_media_as_base64(self):
        found = self.media("art/shot.png")
        self.assertEqual(base64.b64decode(found["b64"]), PNG)
        self.assertEqual(found["size"], len(PNG))

    def test_refuses_links_fifos_scripts_traversal_and_oversize(self):
        for rel in ("link.png", "dirlink/key.png", "pipe.png", "run.command", "../x.png", "huge.png"):
            with self.subTest(rel=rel):
                self.assertIn("error", self.media(rel))
                self.assertNotIn("b64", self.media(rel))


def make_tar(path, members):
    with tarfile.open(path, "w:gz") as tf:
        for name, body in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(body)
            tf.addfile(info, io.BytesIO(body))


class OpenNativeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.tar = base / "workspace.tar.gz"
        make_tar(self.tar, {
            "icon.svg": b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
            "notes/README.md": b"# hi\n",
            "art/shot.png": PNG,
            "run.command": b"#!/bin/sh\n",
        })
        self.play = base / "play"
        self.patches = [
            mock.patch.object(artifact_preview, "PLAY_ROOT", self.play),
            mock.patch.object(artifact_preview, "_tar_for_run", lambda run_id: self.tar),
            mock.patch.object(runs_view, "workspace", lambda run_id, hosts: {"source": "tar", "entries": []}),
        ]
        for p in self.patches:
            p.start()
        self.popen = mock.patch.object(artifact_preview.subprocess, "Popen").start()

    def tearDown(self):
        mock.patch.stopall()
        self.tmp.cleanup()

    def test_rejects_executable_and_script_types(self):
        for rel in ("run.command", "App.app", "index.html", "main.js", "x.webloc", "Makefile", "a.terminal"):
            with self.subTest(rel=rel), self.assertRaises(ValueError):
                artifact_preview.open_native("r1", rel, [])
        self.popen.assert_not_called()

    def test_rejects_traversal_and_bad_run_id(self):
        with self.assertRaises(ValueError):
            artifact_preview.open_native("r1", "../escape.png", [])
        with self.assertRaises(ValueError):
            artifact_preview.open_native("../r1", "art/shot.png", [])
        self.popen.assert_not_called()

    def test_svg_goes_to_quick_look_never_a_browser(self):
        res = artifact_preview.open_native("r1", "icon.svg", [])
        argv = self.popen.call_args[0][0]
        self.assertEqual(argv[:2], ["qlmanage", "-p"])
        self.assertTrue(res["path"].endswith("r1/.open/icon.svg"))
        self.assertIn(b"<svg", Path(res["path"]).read_bytes())

    def test_text_uses_text_editor_and_media_uses_default_app(self):
        artifact_preview.open_native("r1", "notes/README.md", [])
        self.assertEqual(self.popen.call_args[0][0][:2], ["open", "-t"])
        res = artifact_preview.open_native("r1", "art/shot.png", [])
        self.assertEqual(self.popen.call_args[0][0], ["open", res["path"]])
        self.assertEqual(Path(res["path"]).read_bytes(), PNG)

    def test_refuses_to_write_through_symlinked_folder(self):
        (self.play / "r1" / ".open").mkdir(parents=True)
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        os.symlink(outside, self.play / "r1" / ".open" / "notes")
        with self.assertRaises(ValueError):
            artifact_preview.open_native("r1", "notes/README.md", [])
        self.assertEqual(list(outside.iterdir()), [])

    def test_live_run_reads_bytes_from_host(self):
        with mock.patch.object(runs_view, "workspace", lambda run_id, hosts: {"source": "host", "host": "strix1"}), \
                mock.patch.object(runs_view, "workspace_media", lambda run_id, rel, hosts: b"LIVEPNG"):
            res = artifact_preview.open_native("r1", "art/shot.png", ["strix1"])
        self.assertEqual(Path(res["path"]).read_bytes(), b"LIVEPNG")


class MediaAnyTests(unittest.TestCase):
    def test_live_bytes_win_then_tar_fallback(self):
        with mock.patch.object(runs_view, "workspace_media", lambda run_id, rel, hosts: b"LIVE"):
            self.assertEqual(artifact_preview.read_media_any("r1", "a.png", []), (b"LIVE", "image/png"))
        with mock.patch.object(runs_view, "workspace_media", lambda run_id, rel, hosts: None), \
                mock.patch.object(artifact_preview, "read_media", lambda run_id, rel: (b"TAR", "image/png")):
            self.assertEqual(artifact_preview.read_media_any("r1", "a.png", []), (b"TAR", "image/png"))

    def test_svg_and_html_never_served_on_lab_origin(self):
        for rel in ("icon.svg", "index.html", "../a.png"):
            with self.subTest(rel=rel), self.assertRaises(ValueError):
                artifact_preview.read_media_any("r1", rel, [])


if __name__ == "__main__":
    unittest.main()
