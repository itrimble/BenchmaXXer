"""Prompt v4 (one benchmark id, two prompt versions): v3 bytes never change, v4 adds only the benchmark's task.v4.md,
the v4 fixture is never staged for a v3 run, v4 run ids carry -p4, and every mismatch fails closed. No SSH, no GPU."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from runner import continuation, fixtures, prompt  # noqa: E402
from runner import run as runmod  # noqa: E402
from runner.session import Run  # noqa: E402

BENCHES = sorted(d.name for d in (ROOT / "benchmarks").iterdir() if (d / "task.md").is_file())


def fake_golf(tmp):
    """A temporary repo root with godot-golf (plus a task.v4.md), the environment profiles and the contract.
    Returns (golf folder, root); tests point runner.prompt.ROOT at the root."""
    root = Path(tmp) / "repo"
    folder = root / "benchmarks" / "godot-golf"
    shutil.copytree(ROOT / "benchmarks" / "godot-golf", folder)
    shutil.copytree(ROOT / "environments", root / "environments")
    shutil.copytree(ROOT / "contract", root / "contract")
    (folder / "task.v4.md").write_text("## Supplied assets\n\nA CC0 kit is in fixture/.\n")
    return folder, root


class PromptVersionTest(unittest.TestCase):
    def test_v3_bytes_are_unchanged_for_every_benchmark(self):
        for bench in BENCHES:
            if bench == "last-train-below-trailer":
                continue
            default = prompt.assemble(bench)
            self.assertEqual(default, prompt.assemble(bench, version=3), bench)
            self.assertNotIn("task.v4.md", " ".join(default[2]), bench)

    def test_unknown_versions_and_missing_addenda_fail_closed(self):
        for bad in (2, 5, "4", True, 4.0):
            with self.assertRaises(ValueError):
                prompt.check_version("godot-golf", bad)
        no_v4 = [b for b in BENCHES if not (ROOT / "benchmarks" / b / "task.v4.md").exists()]
        self.assertIn("kanban-board", no_v4)
        with self.assertRaises(ValueError):
            prompt.assemble("kanban-board", version=4)

    def test_v4_is_v3_plus_the_addendum_right_after_the_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder, root = fake_golf(tmp)
            with mock.patch.object(prompt, "ROOT", root):
                v3, _, p3 = prompt.assemble("godot-golf", version=3)
                v4, sha4, p4 = prompt.assemble("godot-golf", version=4)
            task = (folder / "task.md").read_bytes()
            add = (folder / "task.v4.md").read_bytes()
            self.assertTrue(v4.startswith(task + add))
            self.assertEqual(v4, task + add + v3[len(task):])
            self.assertEqual(len(p4), len(p3) + 1)
            self.assertNotEqual(sha4, prompt.assemble("godot-golf")[1])


class FixtureVersionTest(unittest.TestCase):
    def test_a_v3_golf_run_stages_nothing(self):
        self.assertIsNone(fixtures.resolve("godot-golf"))
        self.assertIsNone(fixtures.resolve("godot-golf", prompt_version=3))

    def test_v4_verifies_the_lock_and_refuses_a_changed_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "data" / "fixtures" / "godot-golf-v4"
            (data / "kenney").mkdir(parents=True)
            (data / "kenney" / "flag.glb").write_bytes(b"glb")
            (data / "LICENSE.txt").write_text("CC0")
            tree, entries = fixtures.tree_sha256(data)
            root = Path(tmp) / "repo"
            (root / "benchmarks" / "godot-golf").mkdir(parents=True)
            lock = {"tree_sha256": tree, "files": {e["path"]: {"sha256": e["sha256"], "bytes": e["bytes"]} for e in entries}}
            (root / "benchmarks" / "godot-golf" / "fixture.v4.lock.json").write_text(json.dumps(lock))
            with mock.patch.dict("os.environ", {"BENCH_DATA_DIR": str(Path(tmp) / "data")}):
                got = fixtures.resolve("godot-golf", root=root, prompt_version=4)
                self.assertEqual((got["dest"], got["file_count"], got["verified"]), ("fixture", 2, True))
                self.assertIsNone(fixtures.resolve("godot-golf", root=root, prompt_version=3))
                (data / "kenney" / "flag.glb").write_bytes(b"changed")
                with self.assertRaises(RuntimeError):
                    fixtures.resolve("godot-golf", root=root, prompt_version=4)

    def test_v4_without_a_lock_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            (root / "benchmarks" / "godot-golf").mkdir(parents=True)
            with mock.patch.dict("os.environ", {"BENCH_DATA_DIR": tmp}):
                (Path(tmp) / "fixtures" / "godot-golf-v4").mkdir(parents=True)
                with self.assertRaises(RuntimeError):
                    fixtures.resolve("godot-golf", root=root, prompt_version=4)


class RunIdAndRefusalTest(unittest.TestCase):
    def spec(self, pv=None):
        s = {"id": "pv", "benchmarks": ["godot-golf"], "harnesses": ["mock"], "models": {"mock": ["mock/good"]},
             "host": "strix2"}
        if pv is not None:
            s["prompt_version"] = pv
        return s

    def test_v4_cells_get_their_own_ids_and_v3_ids_stay(self):
        v3 = runmod.matrix_cells(self.spec())
        self.assertEqual(v3[0]["run_id"], "pv-godot-golf-mock-mock-good-r1")
        with self.assertRaises(ValueError):   # kanban has no task.v4.md
            runmod.matrix_cells(dict(self.spec(4), benchmarks=["kanban-board"]))
        with tempfile.TemporaryDirectory() as tmp:
            _, root = fake_golf(tmp)
            with mock.patch.object(prompt, "ROOT", root):
                v4 = runmod.matrix_cells(self.spec(4))
        self.assertEqual(v4[0]["run_id"], "pv-godot-golf-mock-mock-good-p4-r1")
        self.assertEqual(v4[0]["prompt_version"], 4)
        self.assertNotEqual(v3[0]["run_id"], v4[0]["run_id"])

    def test_scheduled_cells_refuse_v4(self):
        with self.assertRaises(ValueError):
            runmod.matrix_cells({"cells": [], "prompt_version": 4})

    def test_run_refuses_v4_without_addendum_before_writing_a_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                Run("kanban-board", "mock", "mock/good", "strix2", 600, "t-pv4", tmp, prompt_version=4)
            self.assertFalse((Path(tmp) / "t-pv4").exists())
            run = Run("godot-golf", "mock", "mock/good", "strix2", 600, "t-pv3", tmp)
            self.assertEqual(run.prompt_version, 3)
            self.assertEqual(json.loads((Path(tmp) / "t-pv3" / "state.json").read_text())["prompt_version"], 3)

    def test_continuation_across_versions_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            prior = Path(tmp) / "old-run"
            prior.mkdir()
            (prior / "state.json").write_text(json.dumps({"run_id": "old-run", "benchmark": "godot-golf",
                                                          "host": "strix2", "prompt_version": 4,
                                                          "budget_s": 3600, "elapsed_s": 100}))
            with self.assertRaises(ValueError):
                continuation.plan("old-run", "new-run", "godot-golf", "strix2", [tmp], None, "3600", prompt_version=3)
            ok = continuation.plan("old-run", "new-run", "godot-golf", "strix2", [tmp], None, "3600", prompt_version=4)
            self.assertEqual(ok["run_id"], "old-run")
            (prior / "state.json").write_text(json.dumps({"run_id": "old-run", "benchmark": "godot-golf",
                                                          "host": "strix2", "budget_s": 3600, "elapsed_s": 100}))
            continuation.plan("old-run", "new-run", "godot-golf", "strix2", [tmp], None, "3600", prompt_version=3)


class GolfV4Test(unittest.TestCase):
    """The real golf v4: its addendum, and its CC0 kit when this machine has the frozen copy."""

    def test_golf_v4_prompt_is_v3_plus_its_addendum(self):
        v3, _, _ = prompt.assemble("godot-golf")
        v4, _, parts = prompt.assemble("godot-golf", version=4)
        add = (ROOT / "benchmarks" / "godot-golf" / "task.v4.md").read_bytes()
        self.assertIn("benchmarks/godot-golf/task.v4.md", parts)
        self.assertEqual(v4.replace(add, b"", 1), v3)
        self.assertIn(b"fixture/README.md", add)

    @unittest.skipUnless((fixtures.fixtures_root() / "godot-golf-v4").is_dir(), "golf v4 kit not on this machine")
    def test_golf_v4_kit_verifies_against_its_lock(self):
        got = fixtures.resolve("godot-golf", prompt_version=4)
        lock = json.loads((ROOT / "benchmarks" / "godot-golf" / "fixture.v4.lock.json").read_text())
        self.assertEqual((got["sha256"], got["file_count"]), (lock["tree_sha256"], lock["file_count"]))
        self.assertIn("README.md", lock["files"])
        self.assertIn("sky/kloofendal_43d_clear_1k.hdr", lock["files"])
        self.assertIn("plants/shrub_02/textures/shrub_02_diff_alpha_1k.png", lock["files"])


if __name__ == "__main__":
    unittest.main()
