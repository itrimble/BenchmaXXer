#!/usr/bin/env python3
"""Self-tests for named budgets and smart resume (runner/resume.py, runner/watch.py). Standard library only.

Run through selftests/runner/test_runner.py (which imports these cases) or on its own:
  python3 -m unittest selftests/runner/test_resume.py -v
"""
import json
import time
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from runner import resume, state, watch  # noqa: E402
from runner import run as runmod  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class BudgetTest(unittest.TestCase):
    def test_labels(self):
        for label, seconds in (("30m", 1800), ("1h", 3600), ("3h", 10800), ("4h", 14400), ("6h", 21600),
                               ("8h", 28800), ("12h", 43200), ("3600", 3600), (900, 900), ("90m", 5400),
                               ("2h30m", 9000), ("1.5h", 5400), ("48h", 172800), ("60", 60)):
            self.assertEqual(resume.parse_budget(label), (seconds, str(label)), label)
        for bad in ("59", "49h", "abc", "", "5x", "h", "-1h", "1h-"):
            with self.assertRaises(ValueError, msg=bad):
                resume.parse_budget(bad)

    def test_matrix_options(self):
        args = SimpleNamespace(budget=3600, budget_label="3600", resume_opts={"stall": "5m"}, policy=None)
        runmod.apply_matrix_options(args, {"budget": "2h30m", "resume": {"max_resumes": 1, "loop_repeats": 20}})
        self.assertEqual((args.budget, args.budget_label), (9000, "2h30m"))
        self.assertEqual((args.policy.max_resumes, args.policy.loop_repeats, args.policy.stall_s), (1, 20, 300.0))
        runmod.apply_matrix_options(args, {"budget_s": 7200, "resume": False})
        self.assertEqual((args.budget, args.policy.enabled), (7200, False))
        with self.assertRaises(ValueError):
            runmod.apply_matrix_options(args, {"budget_s": "13"})


class LoopTest(unittest.TestCase):
    def feed(self, lines, step_s, **kw):
        clock = Clock()
        det = watch.LoopDetector(clock=clock, **kw)
        for n, line in enumerate(lines):
            clock.t += step_s
            verdict = det.feed(line)
            if verdict:
                return n, verdict
        return None, None

    @staticmethod
    def call(i, cmd="godot --headless --quit"):
        return json.dumps({"type": "tool_use", "id": f"call_{i:08x}a1b2", "sessionID": f"ses_{i}xyz",
                           "timestamp": 1795650000000 + i * 977, "part": {"tool": "bash", "input": {"command": cmd}},
                           "usage": {"input_tokens": 100 + i, "output_tokens": i}})

    def test_same_event_with_volatile_fields(self):
        n, verdict = self.feed([self.call(i) for i in range(40)], 10)
        self.assertEqual(n, 11)   # 12th repeat; 110 s span >= 60 s
        self.assertIn("same event repeated 12 times", verdict)

    def test_cycle(self):
        cycle = lambda i: [self.call(i), json.dumps({"type": "tool_result", "id": f"r{i}", "output": "ERROR: x"}),
                           f"2026-11-25T17:{i % 60:02d}:01Z step done in {i}ms"]
        lines = [line for i in range(30) for line in cycle(i)]
        n, verdict = self.feed(lines, 5)
        self.assertIsNotNone(n)
        self.assertIn("same 3-event cycle", verdict)

    def test_burst_and_varied_work_are_not_loops(self):
        self.assertEqual(self.feed([self.call(i) for i in range(200)], 0.01), (None, None))   # 2 s burst
        self.assertEqual(self.feed([self.call(i, f"sed -n {i},+20p a.gd") for i in range(200)], 10), (None, None))
        self.assertEqual(self.feed(["", " ", "{}", "ok", '{"type":"ping","id":3}'] * 100, 10), (None, None))

    def test_normalize(self):
        a = watch.normalize('{"type":"x","messageID":"m1","time":{"start":1,"end":2},"text":"hi"}')
        b = watch.normalize('{"time":{"start":5,"end":9},"text":"hi","messageID":"m2","type":"x"}')
        self.assertEqual(a, b)
        self.assertEqual(watch.normalize("at 2026-11-25 17:01:02 req 123e4567-e89b-12d3-a456-426614174000"),
                         watch.normalize("at 2026-11-25 18:11:12 req 00000000-e89b-12d3-a456-426614174999"))
        self.assertNotEqual(watch.normalize('{"read":{"start":1,"end":40}}'), watch.normalize('{"read":{"start":41,"end":80}}'))


class StallTest(unittest.TestCase):
    def test_fingerprint_and_stall(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "bench").mkdir()
            (ws / "bench" / "a.txt").write_text("1")
            fp1 = watch.fingerprint(ws)
            (ws / ".godot").mkdir()
            (ws / ".godot" / "cache.bin").write_text("x" * 100)
            (ws / ".git").mkdir()
            (ws / ".git" / "index").write_text("i")
            self.assertEqual(watch.fingerprint(ws), fp1)          # caches and .git are not progress
            (ws / "bench" / "a.txt").write_text("22")
            fp2 = watch.fingerprint(ws)
            self.assertNotEqual(fp2["digest"], fp1["digest"])
            self.assertEqual((fp2["files"], fp2["bytes"]), (1, 2))
            out = subprocess.run([sys.executable, str(ROOT / "runner/watch.py"), "fingerprint", str(ws)],
                                 capture_output=True, text=True)
            self.assertEqual(json.loads(out.stdout)["digest"], fp2["digest"])   # the host-side CLI agrees
        clock = Clock()
        det = watch.StallDetector(1200, clock=clock)
        self.assertIsNone(det.observe(fp1))
        for _ in range(19):
            clock.t += 60
            self.assertIsNone(det.observe(fp1))
            self.assertIsNone(det.observe(None))   # an unreadable fingerprint is no evidence
        clock.t += 60
        self.assertIn("no workspace change for 20.0 min", det.observe(fp1))
        self.assertIsNone(det.observe(fp2))        # a change resets the clock
        clock.t += 1199
        self.assertIsNone(det.observe(fp2))


class ClassifyTest(unittest.TestCase):
    def test_outcomes(self):
        quota = '{"type":"error","error":{"message":"Usage limit reached for 5 hour."}}'
        ctx = '{"type":"error","message":"the request exceeds the available context size"}'
        cases = [((None, 1, False, False, [quota]), "provider quota"),
                 ((("loop", "d"), -9, False, False, ["x", quota]), "provider quota"),
                 ((("stall", "d"), -9, False, False, ["x"]), "stall"),
                 ((None, 0, True, False, []), "timeout"),
                 ((None, None, False, True, []), "killed"),
                 ((None, 0, False, False, [ctx]), "context overflow"),
                 ((None, 1, False, False, [ctx]), "context overflow"),
                 ((None, 0, False, False, ["Done. I kept the context window small and handled HTTP 429."]), "finished"),
                 ((None, 0, False, False, ["all good"]), "finished"),
                 ((None, None, False, False, []), "crash"),
                 ((None, 137, False, False, []), "crash"),
                 ((None, 2, False, False, ["line 429 of main.gd"]), "exit"),
                 ((None, 0, False, False, ["Error: 429 Too Many Requests, retrying in 5s", "edit a.gd", "run tests",
                                           '{"type":"result","text":"done"}']), "finished"),
                 ((None, 0, False, False, [ctx, "compacted the conversation", "edit a.gd", "run tests",
                                           '{"type":"result","text":"done"}']), "finished")]
        for (stuck, code, timed_out, killed, tail), want in cases:
            self.assertEqual(watch.classify_end(stuck, code, timed_out, killed, tail)[0], want, (code, tail))


class FakeSegment:
    def __init__(self, lines, code, remaining):
        self.script, self.code, self.killed = lines, code, False
        self.deadline = 1e12
        self.remaining = remaining

    def lines(self):
        for line in self.script:
            if self.killed:
                return
            yield line

    def kill(self):
        self.killed = True

    def expire(self):
        self.kill()

    def finish(self):
        return {"harness_started": 1.0, "exit": -9 if self.killed else self.code, "timed_out": False,
                "version": "fake"}


class DriverTest(unittest.TestCase):
    """resume.run_segments with scripted segments: resume decisions, limits, observe-only mode, transcript markers."""

    def drive(self, plan, policy, budget=3600):
        tmp = tempfile.mkdtemp()
        st = state.RunState(tmp, "r", "b", "mock", "m", "local", budget)
        run = SimpleNamespace(policy=policy, prompt_bytes=b"TASK\n", budget=budget, dir=Path(tmp), receipt={},
                              state=st, on_line=lambda line: None)
        prompts = []

        def start(n, prompt, remaining):
            prompts.append(prompt)
            lines, code = plan[min(n, len(plan)) - 1]
            return FakeSegment(lines, code, remaining)
        resume.run_segments(run, start, lambda: None)
        return run, prompts, (Path(tmp) / "transcript.jsonl").read_text().splitlines(), st

    loop_lines = [json.dumps({"type": "tool", "cmd": "ls", "id": i}) for i in range(50)]

    def test_operator_stop_ends_without_resume(self):
        class Slow(FakeSegment):
            def lines(self):
                for i in range(200):
                    if self.killed:
                        return
                    time.sleep(0.05)
                    yield f"line {i}"
        tmp = tempfile.mkdtemp()
        st = state.RunState(tmp, "r", "b", "mock", "m", "local", 3600)
        run = SimpleNamespace(policy=resume.ResumePolicy(max_resumes=3), prompt_bytes=b"TASK\n", budget=3600,
                              dir=Path(tmp), receipt={}, state=st, on_line=lambda line: None)
        resume.STOP.set()
        try:
            resume.run_segments(run, lambda n, p, r: Slow([], 0, r), lambda: None)
        finally:
            resume.STOP.clear()
        self.assertEqual([s["ended"] for s in run.segments], ["stopped"])
        self.assertEqual(run.final["outcome"], "stopped")
        self.assertEqual(run.resumes, [])
        self.assertEqual(resume.DNF_TEXT["stopped"], "stopped by the operator")

    def test_loop_then_finish(self):
        pol = resume.ResumePolicy(loop_min_span_s=0)
        run, prompts, transcript, st = self.drive([(self.loop_lines, 0), (["done"], 0)], pol)
        self.assertEqual([s["ended"] for s in run.segments], ["loop", "finished"])
        self.assertEqual(run.segments[0]["exit"], -9)
        self.assertTrue(prompts[0].startswith(b"TASK\n\nDeadline from the benchmark runner: "))
        self.assertIn(b"UTC", prompts[0])
        self.assertTrue(prompts[1].startswith(b"TASK\n\n") and b"you were interrupted" in prompts[1])
        self.assertIn(b"minutes of the time budget remain", prompts[1])
        self.assertNotIn(b"Deadline from the benchmark runner", prompts[1])
        self.assertEqual(len({s["prompt_sha256"] for s in run.segments}), 2)
        self.assertEqual(run.receipt["prompt"]["resume_notes"][0]["segment"], 2)
        marker = json.loads(transcript[12])
        self.assertEqual((marker["bench_segment"], marker["reason"]), (2, "loop"))
        self.assertEqual((st.get("resumes"), st.get("resume_reason")), (1, "loop"))

    def test_limits(self):
        run, prompts, _, _ = self.drive([(["boom"], 1)], resume.ResumePolicy(max_resumes=2))
        self.assertEqual(len(run.resumes), 2)
        self.assertEqual(run.final["not_resumed"], "resume limit (2) reached")
        run, _, _, _ = self.drive([(["boom"], 1)], resume.ResumePolicy(min_segment_s=7200))
        self.assertEqual((len(run.resumes), run.final["outcome"]), (0, "exit"))
        self.assertIn("of budget left", run.final["not_resumed"])
        run, _, _, _ = self.drive([(['{"error":"429 Too Many Requests"}'], 1)], resume.ResumePolicy())
        self.assertEqual((len(run.resumes), run.final["outcome"]), (0, "provider quota"))

    def test_failed_resume_keeps_earlier_work(self):
        tmp = tempfile.mkdtemp()
        run = SimpleNamespace(policy=resume.ResumePolicy(), prompt_bytes=b"T\n", budget=3600, dir=Path(tmp),
                              receipt={}, state=state.RunState(tmp, "r", "b", "mock", "m", "local", 3600),
                              on_line=lambda line: None)

        def start(n, prompt, remaining):
            if n == 2:
                raise OSError("ssh dropped")
            return FakeSegment(["boom"], 1, remaining)
        resume.run_segments(run, start, lambda: None)
        self.assertEqual([s["ended"] for s in run.segments], ["exit", "resume failed"])
        self.assertEqual((run.final["outcome"], run.marks["exit"]), ("resume failed", 1))
        with self.assertRaises(OSError):   # a first segment that cannot start is still a runner error
            resume.run_segments(run, lambda *a: (_ for _ in ()).throw(OSError("no podman")), lambda: None)

    def test_no_resume_only_observes(self):
        pol = resume.ResumePolicy(enabled=False, loop_min_span_s=0)
        run, _, transcript, _ = self.drive([(self.loop_lines + ["finished"], 0)], pol)
        self.assertEqual(len(transcript), 51)   # never killed
        self.assertEqual((run.final["outcome"], run.resumes), ("finished", []))
        self.assertEqual(run.stuck_seen[0]["kind"], "loop")

    def test_timing_fields(self):
        from runner.session import Run
        st = state.RunState(tempfile.mkdtemp(), "r", "b", "mock", "m", "local", 600)
        st.phase("harness")
        segs = [{"n": 1, "seconds": 100.0}, {"n": 2, "seconds": 150.0}]
        fake = SimpleNamespace(marks={"exit": 0}, receipt={}, budget=600, state=st, budget_label="10m",
                               segments=segs, resumes=[{"at_s": 101, "reason": "crash", "detail": "x"}],
                               final={"outcome": "finished"}, policy=resume.ResumePolicy())
        t = Run.timing(fake, 0.0, 300.0, 10.0, 270.0)
        self.assertEqual((t["complete_s"], t["one_shot"], t["resumed"], t["budget_label"]), (250.0, False, True, "10m"))
        fake.final, fake.marks = {"outcome": "stall"}, {"exit": -9}
        t = Run.timing(fake, 0.0, 300.0, 10.0, 270.0)
        self.assertEqual((t["dnf_reason"], t["complete_s"]), ("stalled (no workspace change)", None))


class RemoteSegmentScriptTest(unittest.TestCase):
    """The container path cannot run here; check what a resumed segment would send to the host."""

    def test_segment_two(self):
        from runner.session import Run

        class FakeHost:
            pushed, scripts = [], []

            def push(self, files, remote):
                self.pushed.append(files)

            def popen(self, script):
                self.scripts.append(script)
                return SimpleNamespace(stdout=iter(()), wait=lambda: 0)
        with tempfile.TemporaryDirectory() as tmp:
            run = Run("godot-golf", "mcode", "minimax/MiniMax-M3", "strix2", 3600, "t-1", tmp)
            run.host = FakeHost()
            run.ctx = {"run_id": "t-1", "model": "minimax/MiniMax-M3", "budget_s": 3600, "local": None,
                       "host": "strix2", "base_url": None, "proxy": "x"}
            run.cfg = {"argv": run.adapter.command(run.ctx), "budget_s": 3600, "nonce": run.nonce}
            seg = run.remote_segment(2, b"TASK\nnote\n", 1234.5)
            cfg = json.loads(run.host.pushed[0]["ctl/run.json"])
            self.assertEqual(cfg["budget_s"], 1234)
            self.assertIn("1234s", cfg["argv"])                  # adapters rebuild argv from the segment's ctx
            self.assertEqual(run.host.pushed[0]["ctl/prompt.md"], b"TASK\nnote\n")
            # segment 1: stage() already pushed run.json and the base prompt; the deadline line must still reach it
            run.host.pushed.clear()
            run.prompt_bytes = b"TASK\n"
            run.remote_segment(1, b"TASK\n\nDeadline from the benchmark runner: x\n", 3600)
            self.assertEqual(run.host.pushed, [{"ctl/prompt.md": b"TASK\n\nDeadline from the benchmark runner: x\n"}])
            script = run.host.scripts[0]
            self.assertIn(f"rm -f {run.remote_sock}/ready {run.remote_sock}/*.sock", script)  # short /tmp socket folder
            self.assertIn(f"--name {run.container_base}-s2 ", script)
            self.assertIn("--timeout=1414", script)
            self.assertEqual(seg.container, f"{run.container_base}-s2")


class ResumeEndToEnd(unittest.TestCase):
    """The mock harness under --unsafe-local: stuck variants are resumed in the same workspace and then finish."""

    def run_mock(self, tmp, model, *extra):
        env = dict(os.environ, BENCH_MOCK_STEP_S="0.05")
        out = subprocess.run([sys.executable, str(ROOT / "runner/run.py"), "--bench", "godot-golf", "--harness", "mock",
                              "--model", model, "--unsafe-local", "--runs-dir", tmp, "--budget", "10m",
                              "--stall", "1.5s", "--stall-check", "0.25s", "--loop-span", "0.3s", *extra],
                             capture_output=True, text=True, env=env, timeout=300)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        rid = out.stdout.split(":", 1)[0].strip().splitlines()[-1]
        return json.loads((Path(tmp) / rid / "receipt.json").read_text()), Path(tmp) / rid

    def test_variants(self):
        with tempfile.TemporaryDirectory() as tmp:
            for model, reason in (("mock/loop", "loop"), ("mock/stall", "stall"), ("mock/crash", "exit"),
                                  ("mock/context", "context overflow")):
                r, folder = self.run_mock(tmp, model)
                t = r["timing"]
                self.assertEqual([x["reason"] for x in t["resumes"]], [reason], model)
                self.assertTrue(t["completed"] and t["resumed"] and not t["one_shot"], model)
                self.assertEqual(t["budget_label"], "10m")
                self.assertAlmostEqual(t["complete_s"], sum(s["seconds"] for s in t["segments"]), delta=0.2)
                self.assertEqual(r["score_summary"]["scripted"], 70.0, model)
                self.assertEqual(json.loads((folder / "state.json").read_text())["resumes"], 1)
                marks = [l for l in (folder / "transcript.jsonl").read_text().splitlines() if "bench_segment" in l]
                self.assertEqual(len(marks), 1)
            r, _ = self.run_mock(tmp, "mock/quota")
            self.assertEqual((r["timing"]["dnf_reason"], r["timing"]["resumes"]), ("provider quota", []))
            self.assertLess(r["score_summary"]["scripted"], 70.0)
            r, _ = self.run_mock(tmp, "mock/crash-always", "--max-resumes", "2")
            self.assertEqual((r["timing"]["dnf_reason"], len(r["timing"]["resumes"])), ("harness exited 1", 2))
            r, _ = self.run_mock(tmp, "mock/crash", "--no-resume")
            self.assertEqual((r["timing"]["dnf_reason"], r["timing"]["one_shot"]), ("harness exited 1", True))

    def test_matrix_cells_carry_resumes(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "m.json"
            spec.write_text(json.dumps({"id": "rz", "benchmarks": ["godot-golf"], "harnesses": ["mock"],
                                        "models": ["mock/crash", "mock/good"], "host": "local", "budget": "30m",
                                        "resume": {"max_resumes": 1}}))
            out = subprocess.run([sys.executable, str(ROOT / "runner/run.py"), "--matrix", str(spec), "--unsafe-local",
                                  "--runs-dir", tmp], capture_output=True, text=True, timeout=300,
                                 env=dict(os.environ, BENCH_MOCK_STEP_S="0.05"))
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            cells = {c["model"]: c for c in json.loads((Path(tmp) / "matrix-rz.json").read_text())["cells"]}
            self.assertEqual((cells["mock/crash"]["resumes"], cells["mock/good"]["resumes"]), (1, 0))
            r = json.loads((Path(tmp) / "rz-godot-golf-mock-mock-crash-r1" / "receipt.json").read_text())
            self.assertEqual((r["timing"]["budget_s"], r["timing"]["budget_label"]), (1800, "30m"))


if __name__ == "__main__":
    unittest.main()
