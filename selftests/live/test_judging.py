"""Blind judging: the queue hides the model, scores are validated, judgments are append-only, results average."""
import io
import json
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import judging  # noqa: E402
import runs_view  # noqa: E402

RID = "20261126-122657-godot-golf-opencode-local-secret-model-a8fa"


class JudgingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        run = base / "runs" / RID
        run.mkdir(parents=True)
        (run / "state.json").write_text(json.dumps({
            "run_id": RID, "benchmark": "godot-golf", "phase": "done", "model": "local/secret-model",
            "host": "strix2", "harness": "opencode", "score": {"scripted": 70.0, "of": 70}}))
        (run / "score.json").write_text(json.dumps({
            "benchmark": "godot-golf", "checks": {}, "points": {"rules (15)": 15},
            "manual": {"swing_feedback_readability": 20, "evidence": 10}}))
        with tarfile.open(run / "workspace.tar.gz", "w:gz") as tf:
            body = b"[application]\n"
            info = tarfile.TarInfo("project.godot")
            info.size = len(body)
            tf.addfile(info, io.BytesIO(body))
        self.run = run
        data = base / "judging"
        for p in (mock.patch.object(judging, "DATA", data), mock.patch.object(judging, "ENTRIES", data / "entries.json"),
                  mock.patch.object(judging, "JUDGMENTS", data / "judgments.jsonl"),
                  mock.patch.object(runs_view, "_candidates", lambda: [(None, run)]),
                  mock.patch.object(runs_view, "find_run", lambda rid: run)):
            p.start()

    def tearDown(self):
        mock.patch.stopall()
        self.tmp.cleanup()

    def test_queue_hides_model_host_harness_and_score(self):
        q = judging.queue("ann")
        self.assertEqual(len(q["entries"]), 1)
        blob = json.dumps(q)
        for secret in ("secret-model", "strix2", "opencode", RID, "70.0"):
            self.assertNotIn(secret, blob)
        entry = q["entries"][0]
        self.assertRegex(entry["code"], r"^[A-Z2-9]{4}$")
        self.assertEqual({i["key"]: i["max"] for i in entry["items"]}, {"swing_feedback_readability": 20, "evidence": 10})
        self.assertIn("three-click swing", entry["items"][0]["how"])  # from the evaluator README table

    def test_submit_validates_reveals_and_is_once_only(self):
        code = judging.queue("ann")["entries"][0]["code"]
        for bad in ({"swing_feedback_readability": 21, "evidence": 5}, {"evidence": 5}, {"swing_feedback_readability": True, "evidence": 1}):
            with self.assertRaises(ValueError):
                judging.submit(code, "ann", bad)
        with self.assertRaises(ValueError):
            judging.submit(code, "", {"swing_feedback_readability": 10, "evidence": 5})
        res = judging.submit(code, "ann", {"swing_feedback_readability": 16, "evidence": 8})
        self.assertEqual(res["reveal"]["model"], "local/secret-model")
        with self.assertRaises(ValueError):
            judging.submit(code, "ann", {"swing_feedback_readability": 20, "evidence": 10})
        judging.submit(code, "bo", {"swing_feedback_readability": 12, "evidence": 6})
        self.assertEqual(judging.run_result(RID), {"items": {"evidence": 7.0, "swing_feedback_readability": 14.0},
                                                   "total": 21.0, "judges": 2})
        self.assertTrue(judging.queue("ann")["entries"][0]["judged_by_you"])

    def test_bad_codes_and_paths_refused(self):
        for code in ("abcd", "../x", "", "TOOLONG"):
            with self.assertRaises(ValueError):
                judging.files(code)
        code = judging.queue("ann")["entries"][0]["code"]
        with self.assertRaises(ValueError):
            judging.file_text(code, "../../state.json")


if __name__ == "__main__":
    unittest.main()
