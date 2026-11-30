"""Unit tests for canonical ~/bench-data SQLite store (bench_store) and NAS staging orchestrator (model_stage)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bench_store  # noqa: E402
import model_stage  # noqa: E402


class StoreAndStageTests(unittest.TestCase):
    def test_history_paging_and_bounded_run_telemetry(self):
        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td) / "data"
            bench_store.init_db(data_dir)
            conn = bench_store.connect(data_dir)
            try:
                conn.executemany("INSERT INTO runs(run_id, attempt, canonical_model, benchmark, score_pct) VALUES (?, 1, 'model', 'test', ?)",
                                 [(f"run-{i}", i) for i in range(5)])
                conn.executemany("INSERT INTO run_telemetry(run_id, host, ts, ppt_w) VALUES (?, 'strix1', ?, ?)",
                                 [("run-1", i, i * 2) for i in range(10)] + [("other", 1, 999)])
                conn.commit()
            finally:
                conn.close()
            first = bench_store.query_joined(model="model", limit=2, offset=0, data_dir=data_dir)
            second = bench_store.query_joined(model="model", limit=2, offset=2, data_dir=data_dir)
            self.assertEqual([r["run_id"] for r in first], ["run-4", "run-3"])
            self.assertEqual([r["run_id"] for r in second], ["run-2", "run-1"])
            samples = bench_store.run_telemetry("run-1", data_dir=data_dir, max_points=4)
            self.assertEqual(samples["total"], 10)
            self.assertEqual([p["ts"] for p in samples["points"]], [0, 4, 8, 9])
            self.assertEqual(bench_store.run_telemetry("missing", data_dir=data_dir)["points"], [])
            with self.assertRaises(ValueError):
                bench_store.query_joined(offset=-1, data_dir=data_dir)

    def test_model_stage_validation_and_helpers(self):
        self.assertEqual(model_stage.check_rel("official/unsloth-GLM-5.3-Flash-UD-IQ2_XXS"), "official/unsloth-GLM-5.3-Flash-UD-IQ2_XXS")
        self.assertEqual(model_stage._normalize_staging("official/.Foo.staging"), "official/Foo")
        self.assertEqual(model_stage.preset_rel_dir("official/foo/UD-IQ4_XS/a.gguf"), "official/foo")
        self.assertIsNone(model_stage.preset_rel_dir("unknown/foo/a.gguf"))
        with self.assertRaises(ValueError):
            model_stage.check_rel("../etc/passwd")
        with self.assertRaises(ValueError):
            model_stage.check_rel("etc/passwd")
        with self.assertRaises(ValueError):
            model_stage.check_rel("official/foo/nested")

    def test_bench_store_sqlite_migration_telemetry_and_join(self):
        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td) / "bench-data"
            db = bench_store.init_db(data_dir)
            self.assertTrue(db.is_file())

            # Atomic JSON write
            sample_json = data_dir / "test.json"
            bench_store.atomic_write_json(sample_json, {"hello": "world"})
            self.assertEqual(json.loads(sample_json.read_text())["hello"], "world")

            # Persist telemetry sample linked to a run
            wrote = bench_store.record_telemetry_point(
                "strix1",
                {"t": 1795660000.0, "ppt": 88.5, "edge": 64.0, "gtt_used": 60.0, "gtt_total": 120.0,
                 "mem_used": 70.0, "mem_total": 124.4, "disk_free": 120.7, "disk_pct": 93.5, "cpu": 25.0,
                 "srv": [{"g": 45.2, "p": 810.0, "kv": 12.5}]},
                active_run_id="cont1-godot-golf-opencode-local-inkling2-mini-fast-cont-r1",
                data_dir=data_dir,
                min_interval_s=0.0,
            )
            self.assertTrue(wrote)

            # Migrate existing runs/receipts/sweeps into temp data_dir without touching real ~/bench-data
            res = bench_store.migrate_all(statuses=[], data_dir=data_dir, copy_files=False)
            self.assertTrue(res["ok"])
            self.assertGreaterEqual(res["counts"]["runs"], 1)
            self.assertGreaterEqual(res["counts"]["sweeps"], 1)

            joined = bench_store.query_joined(model="inkling2-mini-fast", benchmark="godot-golf", data_dir=data_dir)
            self.assertGreaterEqual(len(joined), 1)
            top = joined[0]
            self.assertAlmostEqual(top["score_got"], 61.4, places=1)
            self.assertAlmostEqual(top["avg_gen_tps"], 45.2, places=1)
            self.assertAlmostEqual(top["median_ppt_w"], 88.5, places=1)
            self.assertIsNotNone(top["prompt_file_sha256"])
            self.assertIsNotNone(top["assembled_prompt_sha256"])
            self.assertEqual(top["pm_category"], "partial")

            stats = bench_store.summary_stats(data_dir)
            self.assertTrue(stats["initialized"])
            self.assertGreaterEqual(stats["telemetry_points"], 1)

    def test_matrices_deduplicated_and_export_includes_live_stream(self):
        import runs_view
        mats = runs_view.matrices()
        ids = [m["id"] for m in mats]
        self.assertEqual(len(ids), len(set(ids)), "Duplicate matrix ids returned")

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            run_dir = tdp / "demo-export-1"
            run_dir.mkdir()
            (run_dir / "state.json").write_text(json.dumps({
                "run_id": "demo-export-1", "benchmark": "godot-golf", "model": "local/glm-flash-2box",
                "host": "strix1", "harness": "opencode", "phase": "harness", "elapsed_s": 42.0,
            }))
            (run_dir / "transcript.jsonl").write_text(json.dumps({"type": "step_start", "part": {"type": "step-start"}}) + "\n")
            (run_dir / "model_stream.jsonl").write_text(
                json.dumps({"req": 1, "k": "think", "d": "Hello from live thinking stream!"}) + "\n"
                + json.dumps({"req": 1, "k": "text", "d": "Final answer line."}) + "\n"
            )
            orig_dirs = list(runs_view._dirs)
            try:
                runs_view._dirs = [tdp]
                txt = runs_view.export_transcript_text("demo-export-1", ["strix1"])
                self.assertIn("step started", txt)
                self.assertIn("Hello from live thinking stream!", txt)
                self.assertIn("Final answer line.", txt)
            finally:
                runs_view._dirs = orig_dirs

    def test_index_run_attempts_speed_and_snapshot_backup(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            data_dir = tdp / "bench-data"
            backup_root = tdp / "nas-backup"
            run_dir = data_dir / "runs" / "demo-speed-run"
            run_dir.mkdir(parents=True)
            (run_dir / "state.json").write_text(json.dumps({
                "run_id": "demo-speed-run", "benchmark": "godot-golf", "model": "local/glm-flash-2box",
                "host": "strix1", "harness": "opencode", "phase": "done", "elapsed_s": 120.0,
            }))
            (run_dir / "receipt.json").write_text(json.dumps({
                "run_id": "demo-speed-run", "benchmark": "godot-golf", "host": "strix1",
                "score_summary": {"scripted": 70, "of": 70},
                "speed": {"gen_tps_median": 18.4, "prompt_tps_median": 210.5, "n_requests": 9},
            }))
            self.assertTrue(bench_store.index_run(run_dir, attempt=1, data_dir=data_dir))
            self.assertTrue(bench_store.index_run(run_dir, attempt=2, data_dir=data_dir))
            rows = bench_store.query_joined(model="glm-flash-2box", benchmark="godot-golf", data_dir=data_dir)
            self.assertEqual(len(rows), 2, "Both attempt 1 and attempt 2 must be preserved")
            self.assertAlmostEqual(rows[0]["avg_gen_tps"], 18.4, places=1)
            self.assertAlmostEqual(rows[0]["avg_prompt_tps"], 210.5, places=1)

            # Dated snapshot backup never deletes history
            b1 = bench_store.backup_to_nas(dry_run=False, data_dir=data_dir, backup_root=backup_root)
            self.assertTrue(b1["ok"])
            snap = Path(b1["target"])
            self.assertTrue((snap / "lab.sqlite").is_file())
            self.assertTrue((snap / "runs" / "demo-speed-run" / "receipt.json").is_file())

    def test_runs_view_handles_iso_updated_and_aborted(self):
        import runs_view
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "run-iso"
            rdir.mkdir()
            (rdir / "state.json").write_text(json.dumps({
                "phase": "aborted",
                "benchmark": "godot-golf",
                "harness": "opencode",
                "model": "local/glm-flash-fast",
                "host": "strix1",
                "updated": "2026-11-26T16:53:08Z",
            }))
            old_dirs = list(runs_view._dirs)
            try:
                runs_view.configure([tmp])
                runs = runs_view.list_runs()
                self.assertEqual(len(runs), 1)
                self.assertEqual(runs[0]["status"], "aborted")
                # Fallback workspace.tar.gz works even when aborted run has no receipt.json
                import tarfile, io
                tpath = rdir / "workspace.tar.gz"
                with tarfile.open(tpath, "w:gz") as tf:
                    data = b"print('hi')\n"
                    ti = tarfile.TarInfo("main.py")
                    ti.size = len(data)
                    tf.addfile(ti, io.BytesIO(data))
                ws = runs_view.workspace("run-iso", ["strix1"])
                self.assertEqual(ws["source"], "tar")
                self.assertEqual([e["path"] for e in ws["entries"]], ["main.py"])
            finally:
                runs_view._dirs = old_dirs


if __name__ == "__main__":
    unittest.main()
