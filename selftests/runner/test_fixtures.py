#!/usr/bin/env python3
"""Fixture staging, hashing, lock verification, and blocked-task checks. No podman, no SSH, no GPU."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from runner import fixtures  # noqa: E402
from runner.session import Run  # noqa: E402


class FakeHost:
    def __init__(self):
        self.commands = []
        self.pushed = []

    def run(self, script, input=None, timeout=120, check=True, retries=4):
        self.commands.append(script)
        return subprocess.CompletedProcess([], 0, b"", b"")

    def text(self, script, **kw):
        self.commands.append(script)
        if "podman image inspect" in script:
            return "sha256:fakeimage\n"
        return ""

    def push(self, files, remote_dir, timeout=300):
        self.pushed.append((remote_dir, dict(files)))


def make_fake_frozen(root_dir, bench):
    fdir = root_dir / bench
    fdir.mkdir(parents=True, exist_ok=True)
    (fdir / "clip.mp4").write_bytes(b"fake-video-bytes")
    (fdir / "plan.json").write_text('{"ok": true}\n')
    tree_hash, entries = fixtures.tree_sha256(fdir)
    lock = {
        "schema": 1, "benchmark": bench, "dest": "fixture", "hash_order": "posix-path",
        "tree_sha256": tree_hash, "file_count": len(entries),
        "total_bytes": sum(e["bytes"] for e in entries),
        "files": {e["path"]: {"sha256": e["sha256"], "bytes": e["bytes"]} for e in entries},
    }
    return fdir, lock


class FixtureRegistryTests(unittest.TestCase):
    def test_repo_fixtures_resolve_and_hash_deterministically(self):
        qa = fixtures.resolve("gameplay-qa")
        self.assertEqual(qa["kind"], "repo")
        self.assertEqual(qa["dest"], "")
        self.assertFalse(qa["scorer_flag"])
        self.assertEqual(qa["sha256"], "e383ca43217557bfc8b11b05ec3baacf59a229813e1af9a2914dc15ba5d56e51")
        self.assertGreaterEqual(qa["file_count"], 9)

        cg = fixtures.resolve("comfy-golf")
        self.assertEqual(cg["kind"], "repo")
        self.assertEqual(cg["dest"], "")
        self.assertFalse(cg["scorer_flag"])
        self.assertEqual(len(cg["sha256"]), 64)
        self.assertGreaterEqual(cg["file_count"], 10)

    def test_self_contained_benchmarks_start_empty(self):
        for bench in ("godot-golf", "last-shift-fps", "cpp-typing-tutor", "kanban-board", "godot-blackout"):
            self.assertIsNone(fixtures.resolve(bench))

    def test_blocked_benchmarks_refuse_fail_closed(self):
        # nothing is blocked since the image fixtures were frozen on 28 Nov; the mechanism still has to hold
        with mock.patch.dict(fixtures.BLOCKED, {"comfyui-game-trailer": "fixture blocked: test"}):
            with self.assertRaises(RuntimeError) as ctx:
                fixtures.resolve("comfyui-game-trailer")
            self.assertIn("blocked", str(ctx.exception).lower())

    def test_frozen_lock_verifies_and_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fake_repo = base / "repo"
            fake_store = base / "store"
            (fake_repo / "benchmarks" / "ad-in-a-minute").mkdir(parents=True)
            fdir, lock = make_fake_frozen(fake_store, "ad-in-a-minute")
            (fake_repo / "benchmarks" / "ad-in-a-minute" / "fixture.lock.json").write_text(json.dumps(lock))

            with mock.patch.dict(os.environ, {"BENCH_FIXTURES_DIR": str(fake_store)}):
                res = fixtures.resolve("ad-in-a-minute", root=fake_repo)
                self.assertEqual(res["kind"], "frozen")
                self.assertEqual(res["dest"], "fixture")
                self.assertTrue(res["scorer_flag"])
                self.assertEqual(res["sha256"], lock["tree_sha256"])

                # Tamper with one byte -> verification must refuse
                (fdir / "clip.mp4").write_bytes(b"TAMPERED-bytes!!")
                with self.assertRaises(RuntimeError) as ctx:
                    fixtures.resolve("ad-in-a-minute", root=fake_repo)
                self.assertIn("verification failed", str(ctx.exception).lower())

            # Missing store dir -> must refuse with actionable message
            with mock.patch.dict(os.environ, {"BENCH_FIXTURES_DIR": str(base / "nonexistent")}):
                with self.assertRaises(RuntimeError) as ctx:
                    fixtures.resolve("ad-in-a-minute", root=fake_repo)
                self.assertIn("not found", str(ctx.exception).lower())

    def test_partial_repo_folder_does_not_hide_the_full_bench_data_copy(self):
        # 28 Nov: ad-in-a-minute and two-box-finale keep logo/JSON in benchmarks/<id>/fixture/ and the videos in
        # ~/bench-data/fixtures/<id>/. The runner used the repo folder because it existed and refused every run.
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fake_repo, fake_store = base / "repo", base / "store"
            full, lock = make_fake_frozen(fake_store, "two-box-finale")
            partial = fake_repo / "benchmarks" / "two-box-finale" / "fixture"
            partial.mkdir(parents=True)
            (partial / "plan.json").write_text('{"ok": true}\n')
            (fake_repo / "benchmarks" / "two-box-finale" / "fixture.lock.json").write_text(json.dumps(lock))
            with mock.patch.dict(os.environ, {"BENCH_FIXTURES_DIR": str(fake_store)}):
                res = fixtures.resolve("two-box-finale", root=fake_repo)
                self.assertEqual(res["dir"], full)
                self.assertEqual(res["sha256"], lock["tree_sha256"])
                # Neither copy verifies -> refuse, naming both
                (full / "clip.mp4").write_bytes(b"TAMPERED-bytes!!")
                with self.assertRaises(RuntimeError) as ctx:
                    fixtures.resolve("two-box-finale", root=fake_repo)
                self.assertIn(str(full), str(ctx.exception))
                self.assertIn(str(partial), str(ctx.exception))
            # A complete repo copy still works when bench-data has none
            with mock.patch.dict(os.environ, {"BENCH_FIXTURES_DIR": str(base / "nonexistent")}):
                (partial / "clip.mp4").write_bytes(b"fake-video-bytes")
                self.assertEqual(fixtures.resolve("two-box-finale", root=fake_repo)["dir"], partial)

    def test_real_frozen_fixtures_verify_when_present(self):
        for bench in ("ad-in-a-minute", "two-box-finale", "noisy-subtitles"):
            if not (fixtures.fixtures_root() / bench).is_dir():
                self.skipTest(f"no ~/bench-data/fixtures/{bench} on this machine")
            self.assertTrue(fixtures.resolve(bench)["verified"])

    def test_stage_subdir_gives_the_candidate_only_the_public_part(self):
        # noisy-subtitles: the frozen tree holds public/ and hidden/ clips plus truth.json; only public/candidate may
        # reach work/fixture. The scorer still gets the whole tree (eval/, never mounted into the container).
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fake_repo, store = base / "repo", base / "store"
            tree = store / "noisy-subtitles"
            for rel, data in {"public/candidate/clip.mp4": b"pub", "public/candidate/draft.json": b"{}",
                              "public/truth.json": b"PUBLIC-TRUTH", "hidden/candidate/clip.mp4": b"hid",
                              "hidden/truth.json": b"HIDDEN-TRUTH", "speech.json": b"{}"}.items():
                (tree / rel).parent.mkdir(parents=True, exist_ok=True)
                (tree / rel).write_bytes(data)
            tree_hash, entries = fixtures.tree_sha256(tree)
            lock = {"tree_sha256": tree_hash, "files": {e["path"]: {"sha256": e["sha256"]} for e in entries}}
            (fake_repo / "benchmarks" / "noisy-subtitles").mkdir(parents=True)
            (fake_repo / "benchmarks" / "noisy-subtitles" / "fixture.lock.json").write_text(json.dumps(lock))
            with mock.patch.dict(os.environ, {"BENCH_FIXTURES_DIR": str(store)}):
                res = fixtures.resolve("noisy-subtitles", root=fake_repo)
            self.assertEqual(res["stage_subdir"], "public/candidate")
            self.assertTrue(res["scorer_flag"])
            # scorer copy: the whole tree
            self.assertIn("eval/benchmarks/noisy-subtitles/fixture/hidden/truth.json", fixtures.eval_files(res))
            # candidate copy: public/candidate only
            work = base / "work"
            fixtures.stage_local(res, work)
            got = sorted(p.relative_to(work).as_posix() for p in work.rglob("*") if p.is_file())
            self.assertEqual(got, ["fixture/clip.mp4", "fixture/draft.json"])
            cmd = fixtures.remote_copy_cmd(res, "/r")
            self.assertIn("/r/eval/benchmarks/noisy-subtitles/fixture/public/candidate/.", cmd)
            self.assertNotIn("hidden", cmd)
            self.assertEqual(fixtures.receipt_entry(res)["staged_subdir"], "public/candidate")
            with self.assertRaises(ValueError):
                fixtures.remote_copy_cmd(dict(res, stage_subdir="../hidden"), "/r")

    def test_stage_local_preserves_layout_and_exec_bits(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            work.mkdir()
            cg = fixtures.resolve("comfy-golf")
            fixtures.stage_local(cg, work)
            self.assertTrue((work / "package.json").is_file())
            self.assertTrue((work / "bench" / "run.sh").is_file())
            self.assertTrue(os.access(work / "bench" / "run.sh", os.X_OK))

            # dest="fixture" puts files inside work/fixture/
            fake_store = Path(tmp) / "store"
            fake_repo = Path(tmp) / "repo"
            (fake_repo / "benchmarks" / "two-box-finale").mkdir(parents=True)
            _, lock = make_fake_frozen(fake_store, "two-box-finale")
            (fake_repo / "benchmarks" / "two-box-finale" / "fixture.lock.json").write_text(json.dumps(lock))
            work2 = Path(tmp) / "work2"
            work2.mkdir()
            with mock.patch.dict(os.environ, {"BENCH_FIXTURES_DIR": str(fake_store)}):
                tb = fixtures.resolve("two-box-finale", root=fake_repo)
            fixtures.stage_local(tb, work2)
            self.assertTrue((work2 / "fixture" / "clip.mp4").is_file())
            self.assertFalse((work2 / "clip.mp4").exists())


class SessionFixtureIntegrationTests(unittest.TestCase):
    def _make_run(self, bench, tmp, continue_from=None):
        probe = lambda h: {"online": True, "models": [{"preset": "m", "state": "running", "port": 18083, "ctx": 65536}]}
        r = Run(bench, "mock", "local/m", "strix1", 300, "test-fix-1", tmp, probe=probe, continue_from=continue_from)
        r.host = FakeHost()
        return r

    def test_preflight_blocks_unready_fixture_before_probe(self):
        with tempfile.TemporaryDirectory() as tmp:
            called = []
            r = Run("comfyui-damage-states", "mock", "local/m", "strix1", 300, "test-blk-1", tmp,
                    probe=lambda h: called.append(h) or {})
            with mock.patch.dict(fixtures.BLOCKED, {"comfyui-damage-states": "fixture blocked: test"}), \
                    self.assertRaises(RuntimeError) as ctx:
                r.preflight()
            self.assertIn("fixture blocked", str(ctx.exception).lower())
            self.assertEqual(called, [], "blocked fixture must fail before probing or taking a GPU lock")

    def test_stage_pushes_fixture_copies_to_work_and_records_receipt_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = self._make_run("gameplay-qa", tmp)
            r.preflight()
            r.stage()
            pushed_keys = set(r.host.pushed[0][1])
            self.assertIn("eval/benchmarks/gameplay-qa/fixture/game/sim.py", pushed_keys)
            self.assertTrue(any("cp -a " in cmd and "/eval/benchmarks/gameplay-qa/fixture/. " in cmd and "/work/" in cmd
                                for cmd in r.host.commands))
            fx = r.receipt["fixture"]
            self.assertEqual(fx["sha256"], "e383ca43217557bfc8b11b05ec3baacf59a229813e1af9a2914dc15ba5d56e51")
            self.assertEqual(fx["dest"], ".")
            self.assertTrue(fx["staged"])

    def test_frozen_fixture_stages_into_subdir_and_passes_scorer_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_store = Path(tmp) / "store"
            fake_repo = Path(tmp) / "repo"
            (fake_repo / "benchmarks" / "ad-in-a-minute").mkdir(parents=True)
            _, lock = make_fake_frozen(fake_store, "ad-in-a-minute")
            (fake_repo / "benchmarks" / "ad-in-a-minute" / "fixture.lock.json").write_text(json.dumps(lock))
            with mock.patch.dict(os.environ, {"BENCH_FIXTURES_DIR": str(fake_store)}):
                fake_res = fixtures.resolve("ad-in-a-minute", root=fake_repo)
            with mock.patch.object(fixtures, "resolve", return_value=fake_res):
                r = self._make_run("ad-in-a-minute", tmp)
                r.preflight()
                r.stage()
                self.assertTrue(any("mkdir -p " in cmd and "/work/fixture" in cmd for cmd in r.host.commands))
                self.assertEqual(r.receipt["fixture"]["dest"], "fixture")
                self.assertEqual(r.receipt["fixture"]["sha256"], lock["tree_sha256"])
                r.host.run = mock.Mock(return_value=subprocess.CompletedProcess([], 0, b"EXIT 0\n{\"ok\": true}\n", b""))
                r.score()
                score_cmd = r.host.run.call_args[0][0]
                self.assertIn("--fixture ", score_cmd)
                self.assertIn("/eval/benchmarks/ad-in-a-minute/fixture", score_cmd)

    def test_continuation_keeps_eval_fixture_without_overwriting_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            cont = {"run_id": "paused-run-1", "note": "continue", "prior_state": None,
                    "prior_harness_s": 100.0, "prior_budget_s": 600, "prior_host": "strix1",
                    "prior_harness": "mock", "prior_model": "local/m", "budget_s": 500, "budget_basis": "remaining"}
            r = self._make_run("gameplay-qa", tmp, continue_from=cont)
            r.seed_remote = mock.Mock(return_value=(5, 0))
            r.preflight()
            r.stage()
            self.assertFalse(any("cp -a " in cmd and "/work/" in cmd for cmd in r.host.commands))
            self.assertFalse(r.receipt["fixture"]["staged"])
            self.assertEqual(r.receipt["fixture"]["note"], "continued_from")
            self.assertIn("eval/benchmarks/gameplay-qa/fixture/game/sim.py", r.host.pushed[0][1])


if __name__ == "__main__":
    unittest.main()
