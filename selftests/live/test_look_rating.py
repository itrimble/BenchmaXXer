"""godot-golf's unscored blind "course look" rating and Rankings' prompt version.

The look rating (score.json `look`, 0-10) is judged blind like a manual item but is never points: it stays out of
`manual`, the scripted 70, every human and AI total, and is reported beside them. Benchmarks without `look` see no
change. runs_view exposes the prompt version a run recorded, and nothing when it recorded none. No network or SSH.
"""
import ast
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import judging  # noqa: E402
import judging_ai as ja  # noqa: E402
import judging_calibrate as jc  # noqa: E402
import runs_view  # noqa: E402

GOLF = ROOT / "benchmarks" / "godot-golf" / "evaluator"
RID = "20261127-220000-godot-golf-opencode-local-secret-model-p4"
MANUAL = {"swing_feedback_readability": 20, "evidence": 10}


def score_py_dicts(path):
    """(LOOK constant, the report dict literal's 'manual' and 'look' values) from a scorer, by AST."""
    tree = ast.parse(path.read_text())
    look_const = manual = look = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "LOOK" for t in node.targets):
            look_const = ast.literal_eval(node.value)
        elif isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value == "manual" and isinstance(v, ast.Dict):
                    manual = ast.literal_eval(v)
                if isinstance(k, ast.Constant) and k.value == "look":
                    look = ast.unparse(v)
    return look_const, manual, look


class GolfScorerLook(unittest.TestCase):
    def test_look_is_its_own_dict_and_manual_is_unchanged(self):
        look_const, manual, look = score_py_dicts(GOLF / "score.py")
        self.assertEqual(look_const, {"course_look": 10})
        self.assertEqual(manual, MANUAL)
        self.assertEqual(look, "dict(LOOK)")

    def test_scripted_point_maxima_still_total_70(self):
        labels = re.findall(r'"[a-z_]+ \((\d+)\)":', (GOLF / "score.py").read_text())
        self.assertEqual(sum(int(x) for x in labels), 70)

    def test_readme_points_still_total_100_and_look_row_is_vision_routed(self):
        rows = []
        for line in (GOLF / "README.md").read_text().splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 3 and cells[1].isdigit():
                rows.append((cells[0].lower(), int(cells[1])))
        self.assertEqual(sum(p for name, p in rows if "unscored" not in name), 100)
        self.assertIn(("course look (unscored)", 10), rows)
        descs = judging.rubric_descriptions("godot-golf")
        name, how = judging._describe("course_look", descs)
        self.assertEqual(name, "course look (unscored)")
        self.assertIn("never part of the 100", how)
        self.assertTrue(ja.needs_vision({"key": "course_look", "name": name, "how": how}))
        # the existing items still match their own rows
        self.assertEqual(judging._describe("swing_feedback_readability", descs)[0], "swing feedback and readability")
        self.assertEqual(judging._describe("evidence", descs)[0], "evidence")

    def test_mock_candidate_score_json_has_look_and_unchanged_total(self):
        # The repo's Python stand-in candidate (selftests/golf/good), run locally as selftests/golf/selftest.sh does.
        out = subprocess.run([sys.executable, "-B", "score.py", str(ROOT / "selftests" / "golf" / "good"),
                              "--unsafe-local", "--skip-engine-check"], cwd=GOLF, capture_output=True, text=True,
                             timeout=600)
        self.assertEqual(out.returncode, 0, out.stderr[-800:])
        report = json.loads(out.stdout)
        self.assertEqual(report["look"], {"course_look": 10})
        self.assertEqual(report["manual"], MANUAL)
        self.assertEqual(report["scripted_total_of_70"], 70.0)
        self.assertNotIn("course_look", json.dumps(report["points"]))

    def test_no_other_scorer_lists_look(self):
        for sp in (ROOT / "benchmarks").glob("*/evaluator/score.py"):
            if sp.parent.parent.name != "godot-golf":
                self.assertIsNone(score_py_dicts(sp)[2], sp)


class LookJudging(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.run = run = base / "runs" / RID
        run.mkdir(parents=True)
        (run / "state.json").write_text(json.dumps({
            "run_id": RID, "benchmark": "godot-golf", "phase": "done", "model": "local/secret-model",
            "host": "strix2", "harness": "opencode", "score": {"scripted": 70.0, "of": 70}, "prompt_version": 4}))
        (run / "receipt.json").write_text(json.dumps({"prompt": {"version": 4, "sha256": "x"}}))
        (run / "score.json").write_text(json.dumps({
            "benchmark": "godot-golf", "checks": {}, "points": {"rules (15)": 15}, "manual": MANUAL,
            "look": {"course_look": 10}, "scripted_total_of_70": 70.0}))
        with tarfile.open(run / "workspace.tar.gz", "w:gz") as tf:
            body = b"[application]\n"
            info = tarfile.TarInfo("project.godot")
            info.size = len(body)
            tf.addfile(info, io.BytesIO(body))
        data = base / "judging"
        for p in (mock.patch.object(judging, "DATA", data), mock.patch.object(judging, "ENTRIES", data / "entries.json"),
                  mock.patch.object(judging, "JUDGMENTS", data / "judgments.jsonl"),
                  mock.patch.object(jc, "FILE", data / "calibration.json"),
                  mock.patch.object(runs_view, "_candidates", lambda: [(None, run)]),
                  mock.patch.object(runs_view, "find_run", lambda rid: run)):
            p.start()

    def tearDown(self):
        mock.patch.stopall()
        self.tmp.cleanup()

    def test_queue_offers_look_as_an_extra_unscored_item(self):
        entry = judging.queue("ann")["entries"][0]
        self.assertEqual([(i["key"], i["max"], i.get("unscored", False)) for i in entry["items"]],
                         [("swing_feedback_readability", 20, False), ("evidence", 10, False), ("course_look", 10, True)])
        self.assertEqual(entry["ai_summary"]["total_items"], 2)  # AI progress still counts the scored items only

    def test_human_look_rating_is_averaged_but_never_in_total(self):
        code = judging.queue("ann")["entries"][0]["code"]
        with self.assertRaises(ValueError):
            judging.submit(code, "ann", {"swing_feedback_readability": 10, "evidence": 5, "course_look": 11})
        with self.assertRaises(ValueError):
            judging.submit(code, "ann", {"swing_feedback_readability": 10, "evidence": 5, "course_look": True})
        res = judging.submit(code, "ann", {"swing_feedback_readability": 16, "evidence": 8, "course_look": 7})
        self.assertEqual(res["recorded"], {"swing_feedback_readability": 16.0, "evidence": 8.0})
        self.assertEqual(res["recorded_look"], {"course_look": 7.0})
        judging.submit(code, "bo", {"swing_feedback_readability": 12, "evidence": 6, "course_look": 8})
        judging.submit(code, "cy", {"swing_feedback_readability": 14, "evidence": 7})  # look is optional
        self.assertEqual(judging.run_result(RID), {
            "items": {"evidence": 7.0, "swing_feedback_readability": 14.0}, "total": 21.0, "judges": 3,
            "look": {"course_look": 7.5}})
        rows = [json.loads(x) for x in judging.JUDGMENTS.read_text().splitlines()]
        self.assertTrue(all("course_look" not in r["items"] for r in rows))

    def test_ai_look_scores_go_through_the_item_path_and_stay_out_of_total(self):
        judge = {"host": "strix1", "preset": "vision-judge", "port": 18090, "family": "other", "vision": True,
                 "effort": None, "engine": "llama.cpp"}
        frame = ("shots/1.png", b"\x89PNG" + b"\0" * 2048, "image/png")
        asked = []

        def fake_ask(j, item, task, sections, frames, seed):
            asked.append(item["key"])
            return {"score": 6.0 if item["key"] == "course_look" else 9.0, "reason": "ok", "injection": False}
        with mock.patch.object(ja.fleet, "probe", lambda host: {}), \
                mock.patch.object(ja, "judges", lambda hosts: [judge]), \
                mock.patch.object(ja, "material", lambda rid, st: ([("bench/REPORT.md", "# r")], [frame], [])), \
                mock.patch.object(ja, "task_text", lambda b: "task"), \
                mock.patch.object(jc, "qualified", lambda preset, key: True), \
                mock.patch.object(ja, "ask", fake_ask):
            judging.queue("")
            written = ja.judge_run(RID, ["strix1"], log=lambda m: None)
        self.assertEqual(written, 3 * ja.SAMPLES)
        self.assertEqual(sorted(set(asked)), ["course_look", "evidence", "swing_feedback_readability"])
        recs = ja.ai_records()
        self.assertTrue(all(r.get("unscored") is True for r in recs if r["item"] == "course_look"))
        self.assertTrue(all("unscored" not in r for r in recs if r["item"] != "course_look"))
        res = ja.run_result(RID, judging._judged_items(self.run, "godot-golf"))
        self.assertEqual(res["total"], 18.0)
        self.assertEqual(set(res["items"]), {"swing_feedback_readability", "evidence"})
        self.assertEqual(res["look"]["course_look"]["median"], 6.0)
        # the judge instructions did not change, so calibration stays valid
        self.assertEqual(ja.PROMPT_SHA, "2601b736bad3")

    def test_ai_look_pending_is_reported_separately(self):
        with mock.patch.object(ja, "ai_records", return_value=[]):
            res = ja.run_result(RID, judging._judged_items(self.run, "godot-golf"))
        self.assertNotIn("course_look", res["items"])
        self.assertIn("screenshots", res["look"]["course_look"]["pending"])
        self.assertIsNone(res["total"])

    def test_calibration_includes_the_look_item(self):
        self.assertIn("course_look", [i["key"] for i in judging._judged_items(self.run, "godot-golf")])
        self.assertIn("_judged_items(runs_view.find_run(rid)", (ROOT / "judging_calibrate.py").read_text())

    def test_without_look_items_are_unchanged(self):
        score = json.loads((self.run / "score.json").read_text())
        del score["look"]
        (self.run / "score.json").write_text(json.dumps(score))
        self.assertEqual(judging._judged_items(self.run, "godot-golf"), judging._manual_items(self.run, "godot-golf"))
        self.assertEqual(judging._look_items(self.run, "godot-golf"), [])
        res = ja.run_result(RID, judging._judged_items(self.run, "godot-golf"))
        self.assertEqual(set(res), {"items", "total", "flagged"})
        self.assertNotIn("look", runs_view.score_checks_summary(self.run))

    def test_runs_view_summary_carries_look_and_prompt_version(self):
        with mock.patch.object(runs_view, "_verify_seal", lambda p: None):
            s = runs_view.summary(self.run)
        self.assertEqual(s["prompt_version"], 4)
        self.assertEqual(s["score_checks"]["look"], [{"key": "course_look", "name": "course look", "max": 10}])
        self.assertEqual([m["name"] for m in s["score_checks"]["manual"]], ["swing feedback readability", "evidence"])
        self.assertIn("course_look", s["blind"]["ai"]["look"])
        self.assertNotIn("course_look", s["blind"]["ai"]["items"])


class PromptVersionField(unittest.TestCase):
    def check(self, state, receipt):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            if receipt is not None:
                (path / "receipt.json").write_text(json.dumps(receipt))
            return runs_view.recorded_prompt_version(state, path)

    def test_recorded_version_or_none(self):
        self.assertEqual(self.check({}, {"prompt": {"version": 4}}), 4)
        self.assertEqual(self.check({"prompt_version": 3}, None), 3)          # live run: no receipt yet
        self.assertEqual(self.check({"prompt_version": 3}, {"prompt": {"version": 4}}), 4)  # the receipt wins
        self.assertIsNone(self.check({}, {"prompt": {"sha256": "abc"}}))      # older receipt: no guess
        self.assertIsNone(self.check({}, None))
        self.assertIsNone(self.check({"prompt_version": True}, {"prompt": {"version": "4"}}))
        # receipt_summary keeps its own (older) rule; it is not what the badge uses
        self.assertEqual(runs_view.receipt_summary({"prompt": {"sha256": "abc"}})["prompt_version"], 1)


if __name__ == "__main__":
    unittest.main()
