"""Tests for live HD disk counter, safe artifact media/extraction, and postmortem diagnosis."""
import io
import json
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import artifact_preview  # noqa: E402
import live  # noqa: E402
import postmortem  # noqa: E402
import probe_telemetry  # noqa: E402
import telemetry  # noqa: E402


class DiskArtifactsPostmortemTests(unittest.TestCase):
    def test_disk_telemetry_pipeline(self):
        d = probe_telemetry._disk_root()
        self.assertIsNotNone(d)
        self.assertGreater(d["total"], 0)
        derived = telemetry.derive(None, {"t": 100.0, "disk": d})
        pt = live._point(derived)
        self.assertIsInstance(pt["disk_free"], float)
        self.assertIsInstance(pt["disk_total"], float)
        self.assertIsInstance(pt["disk_pct"], float)

    def test_media_rejects_html_and_svg(self):
        with self.assertRaises(ValueError):
            artifact_preview.read_media("fake-run", "index.html")
        with self.assertRaises(ValueError):
            artifact_preview.read_media("fake-run", "icon.svg")
        with self.assertRaises(ValueError):
            artifact_preview.read_media("fake-run", "../etc/passwd")

    def test_extract_skips_symlinks_and_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            tar_path = tdp / "workspace.tar.gz"
            with tarfile.open(tar_path, "w:gz") as tf:
                good = tarfile.TarInfo("project.godot")
                body = b"[application]\n"
                good.size = len(body)
                tf.addfile(good, io.BytesIO(body))

                bad = tarfile.TarInfo("../escape.txt")
                bad.size = 3
                tf.addfile(bad, io.BytesIO(b"bad"))

                sym = tarfile.TarInfo("link")
                sym.type = tarfile.SYMTYPE
                sym.linkname = "/etc/passwd"
                tf.addfile(sym)

            orig_play = artifact_preview.PLAY_ROOT
            orig_tar = artifact_preview._tar_for_run
            try:
                artifact_preview.PLAY_ROOT = tdp / "play"
                artifact_preview._tar_for_run = lambda rid: tar_path
                out = artifact_preview.extract_workspace("unit-test-run", force=True)
                self.assertTrue((out / "project.godot").is_file())
                self.assertFalse((out / "link").exists())
                self.assertFalse((tdp / "escape.txt").exists())
            finally:
                artifact_preview.PLAY_ROOT = orig_play
                artifact_preview._tar_for_run = orig_tar

    def test_postmortem_auto_classification_and_persistence(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td) / "demo-run-1"
            run_dir.mkdir()
            (run_dir / "transcript.jsonl").write_text("OSError: AF_UNIX path too long\n")
            pm1 = postmortem.diagnose_run(run_dir, "failed", state={"error": "RuntimeError: egress gate did not start"})
            self.assertEqual(pm1["category"], "runner_infra")

            (run_dir / "transcript.jsonl").write_text("Context size has been exceeded.\n")
            pm2 = postmortem.diagnose_run(run_dir, "done", state={"last_line": "Context size has been exceeded."}, receipt={"podman_exit": 137})
            self.assertEqual(pm2["category"], "inference_engine")

            (run_dir / "transcript.jsonl").write_text("Error: EPERM: operation not permitted, chmod '/home/bench/.dsh'\n")
            pm3 = postmortem.diagnose_run(run_dir, "stale", state={})
            self.assertEqual(pm3["category"], "harness_sandbox")

            pm4 = postmortem.diagnose_run(run_dir, "done", receipt={"score_summary": {"scripted": 61.4, "of": 70}},
                                          score={"checks": {"inputs": {"cross90": {"rule_errors": ["penalty_strokes: got 0, want 1"]}}}})
            self.assertEqual(pm4["category"], "partial")
            self.assertTrue(any("cross90" in x for x in pm4["failed_checks"]))

            orig_dir = postmortem.POSTMORTEM_DIR
            try:
                postmortem.POSTMORTEM_DIR = Path(td) / "notes"
                postmortem.save_note("demo-run-1", "prompt_spec", "Clarified penalty rule", "Add explicit water drop rule", "Update prompt 01")
                pm5 = postmortem.diagnose_run(run_dir, "done", receipt={"score_summary": {"scripted": 61.4, "of": 70}})
                self.assertEqual(pm5["source"], "documented")
                self.assertEqual(pm5["category"], "prompt_spec")
                self.assertEqual(pm5["lesson"], "Add explicit water drop rule")
            finally:
                postmortem.POSTMORTEM_DIR = orig_dir


if __name__ == "__main__":
    unittest.main()
