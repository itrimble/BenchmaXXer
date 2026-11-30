#!/usr/bin/env python3
"""Scheduler tests. No podman, no SSH, no GPU."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from runner import run as runmod  # noqa: E402
from runner import schedule  # noqa: E402


def place_llm(*hosts):
    return [(host, "llm") for host in hosts]


class CatalogTest(unittest.TestCase):
    def test_class_table_matches_suite(self):
        ids = schedule.catalog_ids()
        self.assertEqual(set(schedule.CLASSES), set(ids))
        self.assertEqual(len(ids), 25)
        self.assertEqual(schedule.CLASSES["comfy-golf"], "text")
        self.assertEqual(schedule.CLASSES["two-box-finale"], "text")
        self.assertEqual(schedule.CLASSES["comfyui-game-trailer"], "comfy")
        self.assertEqual(schedule.CLASSES["noisy-subtitles"], "text")   # Kokoro fixture frozen 28 Nov
        self.assertEqual(schedule.CLASSES["last-train-below-trailer"], "blocked")


class PlanTest(unittest.TestCase):
    def test_fair_is_catalog_order_and_reverses_the_second_repeat(self):
        spec = schedule.schedule("fair", "fair1", "pi", "local/q", place_llm("strix2"), repeats=2)
        cells = runmod.matrix_cells(spec)
        catalog = [bench for bench in schedule.catalog_ids() if schedule.CLASSES[bench] == "text"]
        first = [cell["benchmark"] for cell in cells if cell["repeat"] == 1]
        second = [cell["benchmark"] for cell in cells if cell["repeat"] == 2]
        self.assertEqual(first, catalog)
        self.assertEqual(second, list(reversed(catalog)))
        self.assertNotIn("last-train-below-trailer", first)
        self.assertTrue(all(cell["host"] == "strix2" for cell in cells))
        self.assertTrue(all("model_host" not in cell for cell in cells))
        with self.assertRaises(ValueError):
            schedule.schedule("fair", "fair1", "pi", "local/q", place_llm("strix2", "strix1"))

    def test_sweep_splits_text_and_keeps_comfy_on_its_own_host(self):
        spec = schedule.schedule("sweep", "night", "pi", "local/q",
                                 [("strix2", "llm"), ("strix1", "comfy")])
        cells = runmod.matrix_cells(spec)
        text = [cell for cell in cells if schedule.CLASSES[cell["benchmark"]] == "text"]
        comfy = [cell for cell in cells if schedule.CLASSES[cell["benchmark"]] == "comfy"]
        self.assertEqual([cell["host"] for cell in text], ["strix2"] * len(text))
        self.assertEqual([cell["benchmark"] for cell in text], list(schedule.SWEEP_TEXT))
        self.assertEqual([cell["benchmark"] for cell in comfy], list(schedule.COMFY))
        self.assertEqual({cell["host"] for cell in comfy}, {"strix1"})
        self.assertEqual({cell.get("model_host") for cell in comfy}, {"strix2"})
        self.assertTrue(all("model_host" not in cell for cell in text))
        self.assertNotIn("last-train-below-trailer", [cell["benchmark"] for cell in cells])
        with self.assertRaises(ValueError):
            schedule.schedule("sweep", "night", "pi", "local/q", place_llm("strix2"))

    def test_two_llm_hosts_deal_specs_first(self):
        spec = schedule.schedule("sweep", "night", "pi", "local/q", place_llm("strix2", "strix1"),
                                 only=list(schedule.SWEEP_TEXT))
        text = [cell for cell in spec["cells"] if schedule.CLASSES[cell["benchmark"]] == "text"]
        for left, right in zip(text, text[1:]):
            self.assertNotEqual(left["host"], right["host"])
        first = {}
        for cell in text:
            first.setdefault(cell["host"], cell["benchmark"])
        self.assertEqual(set(first), {"strix2", "strix1"})
        for bench in first.values():
            self.assertIn(bench, schedule.SPEC)

    def test_pair_is_one_queue_and_refuses_comfy(self):
        with self.assertRaises(ValueError) as caught:
            schedule.schedule("sweep", "pair1", "pi", "local/q",
                              [("strix2", "llm"), ("strix1", "comfy")], pair=True, serve="strix2")
        self.assertIn("comfy", str(caught.exception).lower())
        spec = schedule.schedule("sweep", "pair1", "pi", "local/q", place_llm("strix2", "strix1"),
                                 pair=True, serve="strix2", only=["kanban-board", "godot-golf"])
        self.assertTrue(spec["cells"])
        self.assertTrue(all(cell["host"] == "strix2" for cell in spec["cells"]))

    def test_only_rejects_unknown_and_blocked(self):
        with self.assertRaises(ValueError):
            schedule.schedule("sweep", "o", "pi", "local/q", place_llm("strix2"), only=["not-a-benchmark"])
        with self.assertRaises(ValueError):
            schedule.schedule("sweep", "o", "pi", "local/q", [("strix1", "comfy")],
                              only=["last-train-below-trailer"])
        spec_ns = schedule.schedule("sweep", "o", "pi", "local/q", place_llm("strix2"), only=["noisy-subtitles"])
        self.assertEqual([cell["benchmark"] for cell in spec_ns["cells"]], ["noisy-subtitles"])
        with self.assertRaises(ValueError):
            schedule.schedule("sweep", "o", "pi", "local/q", [("strix1", "comfy")],
                              only=["last-train-below-trailer"], allow_blocked=True)
        spec = schedule.schedule("sweep", "o", "pi", "local/q",
                                 [("strix2", "llm"), ("strix1", "comfy")],
                                 only=["last-train-below-trailer"], allow_blocked=True)
        self.assertEqual([cell["benchmark"] for cell in spec["cells"]], ["last-train-below-trailer"])
        self.assertEqual(spec["cells"][0]["host"], "strix1")
        self.assertEqual(spec["cells"][0]["model_host"], "strix2")
        self.assertIn("last-train-below-trailer", schedule.BLOCKED)


class SplitDialTest(unittest.TestCase):
    def test_comfy_cell_dials_the_one_llm_host(self):
        places = [("strix2", "llm"), ("strix1", "comfy")]
        spec = schedule.schedule("sweep", "split", "pi", "local/q", places,
                                 only=["kanban-board", "comfyui-game-trailer"])
        job = schedule.make_job(spec, "comfyui-game-trailer", "pi", "local/q", "strix1", "comfy")
        self.assertEqual(job["model_host"], "strix2")
        text = schedule.make_job(spec, "kanban-board", "pi", "local/q", "strix2", "llm")
        self.assertNotIn("model_host", text)
        cells = runmod.matrix_cells(spec)
        trailer = next(cell for cell in cells if cell["benchmark"] == "comfyui-game-trailer")
        board = next(cell for cell in cells if cell["benchmark"] == "kanban-board")
        self.assertEqual((trailer["host"], trailer["model_host"]), ("strix1", "strix2"))
        self.assertNotIn("model_host", board)
        for cell in spec["cells"]:
            if cell["benchmark"] == "comfyui-game-trailer":
                cell["model_host"] = "box3"
        with self.assertRaises(ValueError):
            runmod.matrix_cells(spec)
        with self.assertRaises(ValueError) as caught:
            schedule.schedule("sweep", "split", "pi", "local/q",
                              [("strix2", "llm"), ("box3", "llm"), ("strix1", "comfy")],
                              only=["comfyui-game-trailer"])
        self.assertIn("exactly one", str(caught.exception))
        with self.assertRaises(ValueError) as caught:
            schedule.schedule("sweep", "split", "pi", "local/q", [("strix1", "comfy")],
                              only=["comfyui-damage-states"])
        self.assertIn("exactly one", str(caught.exception))


class ExplicitCellTest(unittest.TestCase):
    def test_explicit_cells_keep_their_order(self):
        spec = {"id": "ex", "cells": [
            {"benchmark": "godot-golf", "harness": "pi", "model": "local/q", "host": "strix2", "repeat": 1},
            {"benchmark": "kanban-board", "harness": "pi", "model": "local/q", "host": "strix2", "repeat": 2},
        ]}
        cells = runmod.matrix_cells(spec)
        self.assertEqual([cell["benchmark"] for cell in cells], ["godot-golf", "kanban-board"])
        self.assertEqual(cells[1]["run_id"], "ex-kanban-board-pi-local-q-r2")
        spec["benchmarks"] = ["godot-golf"]
        spec["harnesses"] = ["pi"]
        spec["models"] = ["local/q"]
        with self.assertRaises(ValueError):
            runmod.matrix_cells(spec)


class QueueTest(unittest.TestCase):
    def _spec(self):
        return schedule.schedule("sweep", "q1", "pi", "local/q", place_llm("strix2", "strix1"),
                                 only=["kanban-board", "gameplay-qa"])

    def _job(self, spec, bench, host):
        return schedule.make_job(spec, bench, "pi", "local/q", host, "llm")

    def test_claim_filters_host_rejects_bad_and_duplicate_and_recovers(self):
        spec = self._spec()
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp)
            schedule.write_spec(spec, runs)
            queue = schedule.resolve_queue(runs, spec)
            mine = self._job(spec, "noir-dead-air", "strix2")
            other = self._job(spec, "character-voice", "strix1")
            # These two are not already in the two-cell plan.
            (queue / "pending" / f"{mine['run_id']}.json").write_text(json.dumps(mine))
            (queue / "pending" / f"{other['run_id']}.json").write_text(json.dumps(other))
            (queue / "pending" / "broken.json").write_text("{not json")
            known = {cell["run_id"] for cell in spec["cells"]}
            dup = self._job(spec, "strategy-crisis", "strix2")
            (queue / "pending" / f"{dup['run_id']}.json").write_text(json.dumps(dup))
            known.add(dup["run_id"])
            got = schedule.claim_next(queue, "strix2", runs, known, schedule_id=spec["id"])
            self.assertEqual(got["benchmark"], "noir-dead-air")
            self.assertTrue((queue / "pending" / f"{other['run_id']}.json").is_file())
            self.assertTrue((queue / "rejected" / "broken.json").is_file())
            self.assertIn("malformed", json.loads((queue / "rejected" / "broken.json").read_text())["reason"])
            again = schedule.claim_next(queue, "strix2", runs, known, schedule_id=spec["id"])
            self.assertIsNone(again)
            self.assertIn("duplicate", json.loads((queue / "rejected" / f"{dup['run_id']}.json").read_text())["reason"])

            crashed = self._job(spec, "cpp-typing-tutor", "strix2")
            (queue / "claimed" / f"{crashed['run_id']}.json").write_text(json.dumps(crashed))
            schedule.recover_interrupted(queue, runs)
            self.assertTrue((queue / "pending" / f"{crashed['run_id']}.json").is_file())
            recovered = schedule.claim_next(queue, "strix2", runs, known, schedule_id=spec["id"])
            self.assertEqual(recovered["run_id"], crashed["run_id"])

            done = self._job(spec, "cpp-synth", "strix2")
            (queue / "claimed" / f"{done['run_id']}.json").write_text(json.dumps(done))
            receipt = runs / done["run_id"] / "receipt.json"
            receipt.parent.mkdir(parents=True)
            receipt.write_text("{}")
            schedule.recover_interrupted(queue, runs)
            self.assertTrue((queue / "claimed" / f"{done['run_id']}.json").is_file())
            self.assertFalse((queue / "pending" / f"{done['run_id']}.json").exists())

    def test_submit_writes_a_file_and_refuses_a_bad_host(self):
        spec = self._spec()
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp)
            schedule.write_spec(spec, runs)
            path = schedule.submit(runs, "q1", "noir-dead-air", "pi", "local/q", "strix2", "llm")
            self.assertTrue(path.is_file())
            with self.assertRaises(ValueError):
                schedule.submit(runs, "q1", "noir-dead-air", "pi", "local/q", "strix2", "llm")
            with self.assertRaises(ValueError):
                schedule.submit(runs, "q1", "comfyui-damage-states", "pi", "local/q", "strix2", "llm")


if __name__ == "__main__":
    unittest.main()
