"""Planner for scripts/machine-mode.py. No SSH and no stops."""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("machine_mode", ROOT / "scripts" / "machine-mode.py")
mode = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mode)


def snap(**kw):
    base = {"host": "strix1", "error": None, "containers": [], "other_containers": [],
            "llama_ports": [], "other_units": [], "rpc": "inactive", "lock_held": False,
            "lock_owner": "", "mode": "", "gtt_used": 0, "gtt_total": 0,
            "download": False, "comfy": False, "strixfold": []}
    base.update(kw)
    return base


class PlanTest(unittest.TestCase):
    def test_inspect_script_compiles(self):
        compile(mode.INSPECT, "inspect", "exec")

    def test_regular_stops_only_the_sandbox_container(self):
        actions = mode.plan(snap(containers=[
            "bench-run-6b66a1d1d6ea", "bench-run-6b66a1d1d6ea-s2", "bench-score-aeeed36fab7d",
            "halogen-18102", "bench-run-;rm"]))
        self.assertEqual(actions, (
            ("podman-stop", "bench-run-6b66a1d1d6ea"),
            ("podman-stop", "bench-run-6b66a1d1d6ea-s2"),
            ("podman-stop", "bench-score-aeeed36fab7d"),
        ))

    def test_free_gpu_adds_the_model_servers(self):
        actions = mode.plan(snap(containers=["bench-run-6b66a1d1d6ea", "halogen-18102"],
                                 llama_ports=[18083], rpc="active"), free_gpu=True)
        self.assertEqual(actions, (
            ("podman-stop", "bench-run-6b66a1d1d6ea"),
            ("unload-llama", 18083),
            ("stop-rpc", 50052),
            ("halogen-stop", 18102),
        ))

    def test_bench_containers_with_a_bad_name_are_ignored(self):
        self.assertEqual(mode.plan(snap(containers=["bench-run-ABCDEFABCDEF", "not-ours"])), ())

    def test_free_gpu_refuses_strixfold_and_a_stray_unit(self):
        with self.assertRaises(ValueError):
            mode.plan(snap(strixfold=["strixfold-lab.service"]), free_gpu=True)
        with self.assertRaises(ValueError):
            mode.plan(snap(other_units=["llama-server-18102.service"]), free_gpu=True)

    def test_describe_rejects_a_name_the_planner_would_not_emit(self):
        with self.assertRaises(ValueError):
            mode.describe(("podman-stop", "bench-run-;rm"))
        with self.assertRaises(ValueError):
            mode.describe(("stop-rpc", 22))
        with self.assertRaises(ValueError):
            mode.describe(("halogen-stop", 80))
        with self.assertRaises(ValueError):
            mode.describe(("unload-llama", 22))

    def test_render_strips_terminal_controls(self):
        text = mode.render([snap(lock_held=True, lock_owner="runner\x1b[2J", download=True, comfy=True,
                                 gtt_used=2**30, gtt_total=2 * 2**30)])
        self.assertNotIn("\x1b", text)
        self.assertIn("weights download still running", text)
        self.assertIn("127.0.0.1:8188 is open", text)
        self.assertIn("GTT 1.0 / 2.0 GiB", text)

    def test_declining_the_prompt_stops_nothing(self):
        calls = []
        mode.interactive(["strix1"], lambda header, options: "Regular: free the GPU", lambda question: False,
                         inspect_host=lambda host: snap(containers=["bench-run-6b66a1d1d6ea"], llama_ports=[18083]),
                         apply_host=lambda *args: calls.append(args))
        self.assertEqual(calls, [])

    def test_accepting_regular_passes_the_shown_list(self):
        calls = []
        seen = []
        mode.interactive(["strix1"], lambda header, options: "Regular: code on the host, keep the loaded model",
                         lambda question: seen.append(question) or True,
                         inspect_host=lambda host: snap(containers=["bench-run-6b66a1d1d6ea"], llama_ports=[18083],
                                                        download=True),
                         apply_host=lambda *args: calls.append(args))
        self.assertEqual(calls, [("strix1", False, (("podman-stop", "bench-run-6b66a1d1d6ea"),))])
        self.assertEqual(seen, ["Stop what is listed above?"])

    def test_bench_marks_without_a_stop(self):
        marks = []
        mode.interactive(["strix1", "strix2"], lambda header, options: "Bench: next run uses the sandbox",
                         lambda question: True,
                         inspect_host=lambda host: snap(host=host, containers=["bench-run-6b66a1d1d6ea"]),
                         apply_host=lambda *args: self.fail("bench must not stop anything"),
                         set_mode_host=lambda host, name: marks.append((host, name)))
        self.assertEqual(marks, [("strix1", "bench"), ("strix2", "bench")])


if __name__ == "__main__":
    unittest.main()


class GuardTest(unittest.TestCase):
    """The runner side: a host marked regular gets no scored run. No SSH (fleet.ssh is replaced)."""

    def test_host_mode_reads_only_known_words(self):
        from unittest import mock
        import fleet
        for text, want in (("regular\n", "regular"), ("bench\n", "bench"), ("", ""), ("rm -rf\n", ""),
                           ("regular extra\n", "regular")):
            with mock.patch.object(fleet, "ssh", return_value=text):
                self.assertEqual(fleet.host_mode("strix1"), want, text)

    def test_unreachable_host_is_not_regular(self):
        from unittest import mock
        from runner import run as runmod
        with mock.patch.object(runmod.fleet, "ssh", side_effect=OSError("strix1: timed out")):
            self.assertFalse(runmod.regular_mode("strix1"))
        with mock.patch.object(runmod.fleet, "ssh", return_value="regular\n"):
            self.assertTrue(runmod.regular_mode("strix1"))

    def test_preflight_refuses_a_host_marked_regular(self):
        import tempfile
        from runner.session import Run
        with tempfile.TemporaryDirectory() as tmp:
            r = Run("godot-golf", "mock", "mock/good", "strix1", 300, "test-mode-1", tmp,
                    probe=lambda h: {"host": h, "online": True, "error": None, "models": [], "mode": "regular"})
            with self.assertRaises(RuntimeError) as ctx:
                r.preflight()
            self.assertIn("regular coding", str(ctx.exception))
            self.assertIn("machine-mode.py bench --host strix1", str(ctx.exception))

    def test_probe_script_reports_the_mode(self):
        text = (ROOT / "probe_host.py").read_text()
        compile(text, "probe_host", "exec")
        self.assertIn('out["mode"] = machine_mode()', text)

    def test_matrix_waits_while_the_host_is_regular(self):
        """The cell starts only after the mark goes back to bench; nothing fails meanwhile."""
        import json
        import sys
        import tempfile
        from unittest import mock
        from runner import run as runmod

        marks = iter([True, True, False, False])   # regular twice, then bench (worker checks before and per cell)
        seen = []

        class FakeRun:
            def __init__(self, *a, **kw):
                seen.append(("run", a[5]))

            def execute(self):
                return {"run_id": seen[-1][1], "score_summary": {}}

        def mark(host):
            value = next(marks, False)
            seen.append(("mode", value))
            return value

        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "m.json"
            spec.write_text(json.dumps({"id": "mt1", "benchmarks": ["godot-golf"], "harnesses": ["mock"],
                                        "models": {"mock": ["mock/good"]}, "host": "strix1"}))
            argv = ["run.py", "--matrix", str(spec), "--runs-dir", tmp]
            with mock.patch.object(sys, "argv", argv), mock.patch.object(runmod, "make_run", FakeRun), \
                    mock.patch.object(runmod, "regular_mode", mark), mock.patch.object(runmod, "MODE_POLL_S", 0), \
                    mock.patch.object(runmod, "install_stop_handlers", lambda: None), \
                    mock.patch.object(runmod, "report", lambda receipt: None):
                code = runmod.main()
        self.assertEqual(code, 0)
        runs = [i for i, (kind, _) in enumerate(seen) if kind == "run"]
        self.assertEqual(len(runs), 1)
        self.assertEqual([v for k, v in seen[:runs[0]] if k == "mode"][:2], [True, True])
        self.assertFalse(seen[runs[0] - 1][1], "the last mark read before the run must be bench")


class StopTest(unittest.TestCase):
    """machine-mode regular stops a running sandbox: the runner must end that run, not resume it."""

    def test_no_resume_after_the_host_is_marked_regular(self):
        import json
        import tempfile
        from types import SimpleNamespace
        from runner import resume, state
        from selftests.runner.test_resume import FakeSegment
        tmp = tempfile.mkdtemp()
        st = state.RunState(tmp, "r", "b", "mock", "m", "strix1", 3600)
        run = SimpleNamespace(policy=resume.ResumePolicy(), prompt_bytes=b"TASK\n", budget=3600, dir=Path(tmp),
                              receipt={}, state=st, on_line=lambda line: None, host_marked_regular=lambda: True)
        starts = []

        def start(n, prompt, remaining):
            starts.append(n)
            return FakeSegment([json.dumps({"type": "text", "text": "working"})], 143, remaining)   # podman stop
        resume.run_segments(run, start, lambda: None)
        self.assertEqual(starts, [1])
        self.assertEqual(run.final["outcome"], "stopped")
        self.assertIn("regular coding", run.final["detail"])
        self.assertEqual(run.resumes, [])

    def test_the_same_crash_resumes_when_not_marked(self):
        import json
        import tempfile
        from types import SimpleNamespace
        from runner import resume, state
        from selftests.runner.test_resume import FakeSegment
        tmp = tempfile.mkdtemp()
        st = state.RunState(tmp, "r", "b", "mock", "m", "strix1", 3600)
        run = SimpleNamespace(policy=resume.ResumePolicy(), prompt_bytes=b"TASK\n", budget=3600, dir=Path(tmp),
                              receipt={}, state=st, on_line=lambda line: None, host_marked_regular=lambda: False)
        plan = [143, 0]
        resume.run_segments(run, lambda n, p, r: FakeSegment([], plan[n - 1], r), lambda: None)
        self.assertEqual(len(run.segments), 2)

    def test_refused_preflight_writes_no_receipt(self):
        import tempfile
        from unittest import mock
        from runner import session

        class FakeHost:
            def __init__(self, name):
                self.name = name

            def run(self, *a, **kw):
                return None

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(session, "Host", FakeHost):
            r = session.Run("godot-golf", "mock", "mock/good", "strix1", 300, "test-mode-2", tmp,
                            probe=lambda h: {"host": h, "online": True, "error": None, "models": [], "mode": "regular"})
            receipt = r.execute()
            self.assertTrue(receipt.get("refused_regular"))
            self.assertIn("regular coding", receipt["error"])
            self.assertFalse((Path(tmp) / "test-mode-2" / "receipt.json").exists())

    def test_apply_marks_before_it_stops(self):
        from unittest import mock
        order = []
        shown = (("podman-stop", "bench-run-6b66a1d1d6ea"),)
        with mock.patch.object(mode, "_ssh", lambda host, cmd, timeout=30: order.append(
                "mark" if "bench-suite/mode" in cmd else "stop")):
            mode.apply("strix1", False, shown,
                       inspect_host=lambda host: snap(containers=["bench-run-6b66a1d1d6ea"]))
        self.assertEqual(order, ["mark", "stop"])
