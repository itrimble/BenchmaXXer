#!/usr/bin/env python3
"""Self-tests for continuing from a saved workspace (runner/continuation.py, --continue-from). Standard library only.

Run through selftests/runner/test_runner.py (which imports these cases) or on its own:
  python3 -m unittest selftests/runner/test_continue.py -v
No test contacts a model host: the host-side copy script runs here with bash and HOME pointed at a temp folder.
"""
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from runner import continuation, prompt  # noqa: E402
from runner import run as runmod  # noqa: E402

PAUSED = "ink-f-godot-golf-opencode-local-inkling2-mini-fast-r1"
FULL_NOTE = ("You were stopped by the operator after 19 minutes. The workspace /work already contains your earlier "
             "work. Continue from there; do not start over. Finish the task and its bench/ deliverables.")


def prior_state(folder, run_id, host="strix1", bench="godot-golf", budget_s=10800, elapsed_s=1133.5):
    (Path(folder) / run_id).mkdir(parents=True, exist_ok=True)
    (Path(folder) / run_id / "state.json").write_text(json.dumps(
        {"run_id": run_id, "benchmark": bench, "harness": "opencode", "model": "local/inkling2-mini-fast",
         "host": host, "phase": "harness", "budget_s": budget_s, "elapsed_s": elapsed_s}))


class ArgumentTest(unittest.TestCase):
    def test_run_ids(self):
        self.assertEqual(continuation.check_id(PAUSED), PAUSED)
        for bad in ("", "../x", "a/b", ".hidden", "-x", "a b", "x;rm", None, 7, "a" * 200):
            with self.assertRaises(ValueError, msg=bad):
                continuation.check_id(bad)

    def test_plan_refusals(self):
        with tempfile.TemporaryDirectory() as tmp:
            prior_state(tmp, PAUSED)
            plan = lambda **kw: continuation.plan(**{"continue_from": PAUSED, "run_id": "new-cont", "bench": "godot-golf",
                                                    "host": "strix1", "dirs": [tmp], "explicit": None,
                                                    "default": "3600", **kw})
            with self.assertRaises(ValueError):
                plan(run_id=PAUSED)                          # never the paused run's own folder
            with self.assertRaisesRegex(ValueError, "ran on strix1"):
                plan(host="strix2")
            with self.assertRaisesRegex(ValueError, "benchmark"):
                plan(bench="other-bench")
            p = plan(dirs=[Path(tmp) / "nowhere", tmp])      # found in the second runs folder
            self.assertEqual((p["prior_harness_s"], p["prior_host"], p["prior_state"]),
                             (1133.5, "strix1", str(Path(tmp) / PAUSED / "state.json")))
            warned = []
            p = plan(dirs=[Path(tmp) / "nowhere"], warn=warned.append, host="strix2")   # unknown: host unchecked
            self.assertIn("no state.json", warned[0])
            self.assertEqual((p["prior_harness_s"], p["budget_s"], p["prior_state"]), (None, 3600, None))

    def test_cli_refusals(self):
        base = [sys.executable, str(ROOT / "runner/run.py"), "--bench", "godot-golf", "--harness", "mock", "--model",
                "mock/good", "--unsafe-local"]
        with tempfile.TemporaryDirectory() as tmp:
            out = subprocess.run(base + ["--continue-from", "../etc", "--runs-dir", tmp], capture_output=True, text=True)
            self.assertNotEqual(out.returncode, 0)
            self.assertIn("--continue-from", out.stderr)
            out = subprocess.run([sys.executable, str(ROOT / "runner/run.py"), "--matrix", "m.json", "--continue-from",
                                  PAUSED], capture_output=True, text=True)
            self.assertIn("model entry", out.stderr)
            self.assertEqual(list(Path(tmp).iterdir()), [])  # nothing written

    def test_matrix_cells(self):
        spec = {"id": "c1", "benchmarks": ["godot-golf"], "harnesses": ["opencode"],
                "models": [{"model": "local/flash-next", "host": "strix2", "continue_from": PAUSED, "budget": "2h"},
                           "local/flash-next"], "host": "strix2"}
        cells = runmod.matrix_cells(spec)
        self.assertEqual(cells[0]["run_id"], "c1-godot-golf-opencode-local-flash-next-cont-r1")
        self.assertEqual((cells[0]["continued_from"], cells[0]["continue_budget"]), (PAUSED, "2h"))
        self.assertEqual((cells[1]["run_id"], cells[1]["continued_from"]), ("c1-godot-golf-opencode-local-flash-next-r1",
                                                                            None))
        for bad in ({"model": "m", "budget": "2h"}, {"model": "m", "continue_from": "../x"},
                    {"model": "m", "continue_from": PAUSED, "budget": "5s"}):
            with self.assertRaises(ValueError, msg=bad):
                runmod.matrix_cells(dict(spec, models=[bad]))
        with self.assertRaisesRegex(ValueError, "share the run id"):
            runmod.matrix_cells(dict(spec, models=[spec["models"][0], spec["models"][0]]))
        args = SimpleNamespace(budget=3600, budget_label="3600", resume_opts={}, policy=None, prior_runs_dir=["a"])
        runmod.apply_matrix_options(args, {"prior_runs_dirs": ["b"], "budget": "1h"})
        self.assertEqual((args.prior_runs_dir, args.budget_explicit), (["a", "b"], False))


class NoteAndBudgetTest(unittest.TestCase):
    def test_note(self):
        self.assertEqual(continuation.note(1133.5), FULL_NOTE)
        self.assertIn("after 67 minutes.", continuation.note(4009.9))
        self.assertIn("after 1 minute.", continuation.note(20))
        self.assertIn("after an earlier session.", continuation.note(None))
        self.assertIn("after an earlier session.", continuation.note(0))

    def test_budget(self):
        derive = continuation.derive_budget
        self.assertEqual(derive(None, {"budget_s": 10800, "elapsed_s": 1133.5}, "3600")[:2], (9666, "9666"))
        seconds, _, basis = derive(None, {"budget_s": 10800, "elapsed_s": 4009.9}, "3600")
        self.assertEqual((seconds, basis), (6790, "original budget 10800 s minus 4009.9 s already used = 6790 s"))
        seconds, _, basis = derive(None, {"budget_s": 3600, "elapsed_s": 3500}, "3600")
        self.assertEqual(seconds, 600)
        self.assertIn("raised to the 600 s minimum", basis)
        self.assertEqual(derive(None, {"budget_s": 3600, "elapsed_s": 9000}, "3600")[0], 600)
        self.assertEqual(derive("2h", {"budget_s": 10800, "elapsed_s": 1133.5}, "3600"), (7200, "2h", "explicit"))
        seconds, label, basis = derive(None, {"budget_s": 10800}, "1h")
        self.assertEqual((seconds, label), (3600, "1h"))
        self.assertTrue(basis.startswith("default"))


class HostScriptTest(unittest.TestCase):
    """The exact bash the runner sends to the model host, run here with HOME set to a temp folder."""

    def sh(self, home, dest=None, run_id=PAUSED):
        return subprocess.run(["bash", "-c", continuation.host_script(run_id, dest)], capture_output=True, text=True,
                              env=dict(os.environ, HOME=str(home)))

    def test_copy_and_refusals(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            paused = home / ".cache/bench-paused"
            self.assertEqual(self.sh(home).returncode, 4)                     # missing
            work = paused / PAUSED / "work"
            (work / "bench").mkdir(parents=True)
            (work / "bench" / "a.gd").write_text("extends Node\n")
            (work / ".godot").mkdir()
            (work / ".godot" / "cache").write_text("c")
            (work / "link-in").symlink_to("bench/a.gd")
            secret = Path(tmp) / "secret.txt"
            secret.write_text("outside")
            (work / "link-out").symlink_to(secret)
            (paused / PAUSED / "egress.log").write_text("log\n")
            check = self.sh(home)
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertEqual(json.loads(check.stdout), {"files": 2, "symlinks": 2})
            out = self.sh(home, '"$HOME/.cache/bench-runs/new-run"/work')
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertEqual(json.loads(out.stdout), {"files": 2, "symlinks": 2})
            dest = home / ".cache/bench-runs/new-run/work"
            self.assertEqual((dest / "bench" / "a.gd").read_text(), "extends Node\n")
            self.assertTrue((dest / ".godot" / "cache").exists())             # dotfolders come along
            self.assertTrue((dest / "link-in").is_symlink() and (dest / "link-out").is_symlink())
            self.assertEqual(os.readlink(dest / "link-out"), str(secret))     # a link, never the file it points to
            self.assertFalse((dest / "egress.log").exists())
            self.assertTrue((work / "bench" / "a.gd").exists())               # the paused folder is untouched
            # a symlinked work folder or run folder is refused before anything is copied
            other = Path(tmp) / "elsewhere"
            shutil.copytree(work, other / "work", symlinks=True)
            shutil.rmtree(work)
            work.symlink_to(other / "work")
            self.assertEqual(self.sh(home, '"$HOME/x"').returncode, 3)
            self.assertFalse((home / "x").exists())
            shutil.rmtree(paused / PAUSED)
            (paused / PAUSED).symlink_to(other)
            self.assertEqual(self.sh(home).returncode, 3)
            self.assertIn("symlink", self.sh(home).stderr)
            with self.assertRaises(ValueError):
                continuation.host_script("../../etc", '"$HOME/x"')

    def test_remote_run_sends_it(self):
        from runner.session import Run

        class FakeHost:
            scripts = []

            def run(self, script, **kw):
                self.scripts.append(script)
                return SimpleNamespace(returncode=0, stdout=b'{"files": 12, "symlinks": 0}\n', stderr=b"")
        with tempfile.TemporaryDirectory() as tmp:
            prior_state(tmp, PAUSED)
            cont = continuation.plan(PAUSED, "t-cont", "godot-golf", "strix1", [tmp], None, "3600")
            run = Run("godot-golf", "opencode", "local/inkling2-mini-fast", "strix1", cont["budget_s"], "t-cont", tmp,
                      continue_from=cont)
            run.host = FakeHost()
            self.assertEqual(run.seed_remote(), (12, 0))
            self.assertIn('cp -a "$S/work/." "$HOME/.cache/bench-runs/t-cont"/work/', run.host.scripts[0])
            self.assertIn(f'S="$P/{PAUSED}"', run.host.scripts[0])
            r = run.receipt["continued_from"]
            self.assertEqual((r["run_id"], r["prior_harness_s"], r["prior_files"], r["budget_s"]),
                             (PAUSED, 1133.5, 12, 9666))
            data = run.load_prompt()
            self.assertTrue(data.endswith(b"\n" + FULL_NOTE.encode() + b"\n"))
            self.assertEqual(run.receipt["prompt"]["sha256"], prompt.assemble("godot-golf")[1])
            self.assertEqual(run.receipt["prompt"]["continuation_note"], FULL_NOTE)
            self.assertEqual(json.loads((Path(tmp) / "t-cont" / "state.json").read_text())["continued_from"], PAUSED)
            self.assertEqual(json.loads((Path(tmp) / PAUSED / "state.json").read_text())["elapsed_s"], 1133.5)
            with self.assertRaises(ValueError):
                Run("godot-golf", "opencode", "local/x", "strix1", 600, PAUSED, tmp, continue_from=cont)


class ContinueEndToEnd(unittest.TestCase):
    """--unsafe-local: the mock harness starts in a copy of a seeded paused workspace and finishes without a resume."""

    def seed(self, tmp, run_id, elapsed_s=300):
        work = Path(tmp) / "paused" / run_id / "work" / "bench"
        work.mkdir(parents=True)
        shutil.copy(ROOT / "runner/harnesses/mock_golf/golf_sim.py", work / "golf_sim.py")
        (work / "EARLIER.md").write_text("written before the pause\n")
        prior_state(Path(tmp) / "prior", run_id, host="local", budget_s=1800, elapsed_s=elapsed_s)

    def env(self, tmp):
        return dict(os.environ, BENCH_MOCK_STEP_S="0.05", BENCH_TEST_PAUSED_ROOT=str(Path(tmp) / "paused"))

    def test_single(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.seed(tmp, "paused-a")
            runs = Path(tmp) / "runs"
            out = subprocess.run([sys.executable, str(ROOT / "runner/run.py"), "--bench", "godot-golf", "--harness",
                                  "mock", "--model", "mock/crash", "--unsafe-local", "--runs-dir", str(runs),
                                  "--continue-from", "paused-a", "--prior-runs-dir", str(Path(tmp) / "prior")],
                                 capture_output=True, text=True, env=self.env(tmp), timeout=300)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            folder = next(runs.glob("*-cont"))
            r = json.loads((folder / "receipt.json").read_text())
            c, t = r["continued_from"], r["timing"]
            self.assertEqual((c["run_id"], c["prior_harness_s"], c["prior_files"], c["budget_s"]),
                             ("paused-a", 300, 2, 1500))
            self.assertIn("1800 s minus 300.0 s", c["budget_basis"])
            self.assertEqual((t["budget_s"], t["resumes"], t["one_shot"], t["completed"]), (1500, [], False, True))
            self.assertEqual(r["score_summary"]["scripted"], 70.0)   # crash variant finished: it saw the note
            self.assertEqual(r["prompt"]["sha256"], prompt.assemble("godot-golf")[1])
            self.assertIn("after 5 minutes.", r["prompt"]["continuation_note"])
            events = [json.loads(l) for l in (folder / "transcript.jsonl").read_text().splitlines() if l.startswith("{")]
            seen = next(e for e in events if e.get("type") == "workspace")["files"]
            self.assertIn("bench/EARLIER.md", seen)
            self.assertIn("resumed=True", events[0]["text"])
            with tarfile.open(folder / "workspace.tar.gz") as tar:
                self.assertIn("./bench/EARLIER.md", tar.getnames())
            self.assertEqual(json.loads((folder / "state.json").read_text())["continued_from"], "paused-a")
            self.assertTrue((Path(tmp) / "paused/paused-a/work/bench/EARLIER.md").exists())

    def test_matrix(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.seed(tmp, "paused-b")
            spec = Path(tmp) / "m.json"
            spec.write_text(json.dumps({"id": "cm", "benchmarks": ["godot-golf"], "harnesses": ["mock"], "host": "local",
                                        "prior_runs_dirs": [str(Path(tmp) / "prior")],
                                        "models": [{"model": "mock/stall", "continue_from": "paused-b", "budget": "15m"},
                                                   {"model": "mock/good", "continue_from": "never-paused"}]}))
            runs = Path(tmp) / "runs"
            out = subprocess.run([sys.executable, str(ROOT / "runner/run.py"), "--matrix", str(spec), "--unsafe-local",
                                  "--runs-dir", str(runs)], capture_output=True, text=True, env=self.env(tmp),
                                 timeout=300)
            self.assertEqual(out.returncode, 1, out.stdout + out.stderr)   # the missing paused folder fails its cell
            self.assertIn("no state.json", out.stderr)
            cells = {c["model"]: c for c in json.loads((runs / "matrix-cm.json").read_text())["cells"]}
            self.assertEqual((cells["mock/stall"]["phase"], cells["mock/stall"]["continued_from"]), ("done", "paused-b"))
            self.assertEqual(cells["mock/good"]["phase"], "failed")
            self.assertIn("no paused workspace", cells["mock/good"]["error"])
            r = json.loads((runs / "cm-godot-golf-mock-mock-stall-cont-r1" / "receipt.json").read_text())
            self.assertEqual((r["timing"]["budget_s"], r["continued_from"]["budget_basis"]), (900, "explicit"))
            self.assertEqual((r["timing"]["resumes"], r["score_summary"]["scripted"]), ([], 70.0))
            bad = json.loads((runs / "cm-godot-golf-mock-mock-good-cont-r1" / "receipt.json").read_text())
            self.assertIn("an earlier session", bad["prompt"]["continuation_note"])
            self.assertIsNone(bad["continued_from"]["prior_files"])


if __name__ == "__main__":
    unittest.main()
