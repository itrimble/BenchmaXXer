#!/usr/bin/env python3
"""A benchmark's own budget in suite.json (the trailer's 4 h) applies only when nothing more explicit is given."""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from runner import run  # noqa: E402


def args(**kw):
    base = dict(probe=False, budget=3600, budget_label="3600", policy=None, search_cfg=None, unsafe_local=False,
                budget_explicit=False, matrix_budget=False, image="i", keep_remote=False)
    base.update(kw)
    return types.SimpleNamespace(**base)


class BenchBudgetTest(unittest.TestCase):
    def test_suite_json_carries_the_trailer_budget_only(self):
        self.assertEqual(run.bench_budget("last-train-below-trailer"), (14400, "4h"))
        self.assertIsNone(run.bench_budget("godot-golf"))

    def capture(self, a, bench, budget=None):
        seen = {}

        class Fake:
            def __init__(self, bench, harness, model, host, seconds, run_id, runs_dir, **kw):
                seen.update(seconds=seconds, label=kw["budget_label"])
        a.runs_dir = "/tmp"
        with mock.patch.object(run, "Run", Fake):
            run.make_run(a, bench, "mock", "mock/good", "strix2", "t-1", budget=budget)
        return seen

    def test_precedence(self):
        self.assertEqual(self.capture(args(), "last-train-below-trailer"), {"seconds": 14400, "label": "4h"})
        self.assertEqual(self.capture(args(), "godot-golf"), {"seconds": 3600, "label": "3600"})
        explicit = args(budget=1800, budget_label="30m", budget_explicit=True)
        self.assertEqual(self.capture(explicit, "last-train-below-trailer"), {"seconds": 1800, "label": "30m"})
        matrix = args(budget=7200, budget_label="2h", matrix_budget=True)
        self.assertEqual(self.capture(matrix, "last-train-below-trailer"), {"seconds": 7200, "label": "2h"})


if __name__ == "__main__":
    unittest.main()
