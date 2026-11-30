"""Offline tests for the live interface's read-only views: the workspace probe, transcript events and run files.

    python3 -m unittest discover -s selftests/live -v

No host or SSH is touched. probe_workspace.py runs as a subprocess against a fake HOME holding a hostile workspace
(symlinks out of it, a FIFO, a large file, binary data); runs_view reads a fake runs folder.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import runs_view  # noqa: E402
import transcript_view  # noqa: E402


def hexpath(text):
    return text.encode().hex()


class WorkspaceProbeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        home = Path(self.tmp.name)
        (home / "secret").mkdir()
        (home / "secret" / "key").write_text("PRIVATE")
        work = home / ".cache" / "bench-runs" / "r1" / "work"
        (work / "sub").mkdir(parents=True)
        (work / "a.py").write_text("print(1)\n")
        (work / "sub" / "b.txt").write_text("ok\n")
        (work / "big.txt").write_text("x" * 400_000)
        (work / "bin.dat").write_bytes(b"a\0b")
        os.symlink(home / "secret" / "key", work / "link")
        os.symlink(home / "secret", work / "dirlink")
        os.mkfifo(work / "fifo")
        self.home = home

    def tearDown(self):
        self.tmp.cleanup()

    def probe(self, *args):
        out = subprocess.run([sys.executable, str(ROOT / "probe_workspace.py"), *args], capture_output=True, text=True,
                             timeout=10, env={**os.environ, "HOME": str(self.home)})
        return json.loads(out.stdout)

    def test_listing_marks_links_and_never_follows_them(self):
        found = {e["path"]: e for e in self.probe("list", "r1")["entries"]}
        self.assertEqual(found["link"]["type"], "link")
        self.assertEqual(found["dirlink"]["type"], "link")
        self.assertNotIn("dirlink/key", found)
        self.assertEqual(found["fifo"]["type"], "other")
        self.assertEqual(found["sub/b.txt"]["type"], "file")

    def test_reads_stay_inside_the_workspace(self):
        self.assertEqual(self.probe("read", "r1", hexpath("sub/b.txt"))["text"], "ok\n")
        for bad in ("link", "dirlink/key", "fifo", "../../../../secret/key", "/etc/passwd", "sub/../a.py", ""):
            reply = self.probe("read", "r1", hexpath(bad))
            self.assertIn("error", reply, bad)
            self.assertNotIn("PRIVATE", json.dumps(reply))
        self.assertIn("error", self.probe("list", "../r1"))
        self.assertIn("error", self.probe("list", "nope"))

    def test_size_cap_and_binary(self):
        big = self.probe("read", "r1", hexpath("big.txt"))
        self.assertEqual((big["size"], len(big["text"]), big["truncated"]), (400_000, 256 * 1024, True))
        binary = self.probe("read", "r1", hexpath("bin.dat"))
        self.assertTrue(binary["binary"])
        self.assertIsNone(binary["text"])


class TranscriptEventTests(unittest.TestCase):
    def test_opencode_dsh_claude_codex_and_plain_text(self):
        oc = transcript_view.normalize(json.dumps({"type": "tool_use", "sessionID": "s", "part": {
            "callID": "c1", "tool": "shell", "state": {"status": "completed", "input": {"command": "ls -la"}, "output": "x" * 9000}}}))
        self.assertEqual((oc[0]["k"], oc[0]["name"], oc[0]["summary"], oc[0]["output_cut"]), ("tool", "shell", "ls -la", 9000))
        self.assertEqual(len(oc[0]["output"]), transcript_view.OUTPUT_MAX)
        ds = transcript_view.normalize('{"type": "tool_result", "callId": "c2", "status": "completed", "result": "done"}')
        self.assertEqual((ds[0]["k"], ds[0]["id"], ds[0]["text"]), ("result", "c2", "done"))
        cl = transcript_view.normalize(json.dumps({"type": "assistant", "message": {"content": [
            {"type": "thinking", "thinking": "hmm"}, {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "pwd"}}]}}))
        self.assertEqual([e["k"] for e in cl], ["thinking", "tool"])
        cx = transcript_view.normalize(json.dumps({"type": "item.completed", "item": {
            "id": "i1", "type": "command_execution", "command": "pwd", "aggregated_output": "/work", "exit_code": 0}}))
        self.assertEqual((cx[0]["k"], cx[0]["status"]), ("result", "exit 0"))
        self.assertEqual(transcript_view.normalize("[warn] plain stderr")[0], {"k": "raw", "text": "[warn] plain stderr"})
        self.assertEqual(transcript_view.normalize('{"broken": '), [{"k": "raw", "text": '{"broken":'}])
        self.assertEqual(transcript_view.normalize(""), [])


class RunFilesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name) / "runs"
        run = base / "pilot-a-r1"
        run.mkdir(parents=True)
        now = time.time()
        (run / "state.json").write_text(json.dumps({"run_id": "pilot-a-r1", "benchmark": "godot-golf", "model": "local/m",
                                                    "host": "strix1", "phase": "harness", "updated": now, "budget_s": 60}))
        (base / "play").mkdir()  # no state.json: not a run
        (base / "old-r1").mkdir()
        (base / "old-r1" / "state.json").write_text(json.dumps({"phase": "harness", "updated": now - 3600}))
        self.run = run
        runs_view.configure([base])

    def tearDown(self):
        runs_view.configure([])
        self.tmp.cleanup()

    def test_list_marks_live_and_stale(self):
        runs = {r["run_id"]: r for r in runs_view.list_runs({"godot-golf": "Golf"})}
        self.assertEqual(set(runs), {"pilot-a-r1", "old-r1"})
        self.assertEqual((runs["pilot-a-r1"]["status"], runs["pilot-a-r1"]["preset"], runs["pilot-a-r1"]["title"]), ("live", "m", "Golf"))
        self.assertEqual(runs["old-r1"]["status"], "stale")
        for bad in ("../x", "matrix-a", "a/b", "", ".hidden"):
            with self.assertRaises(ValueError):
                runs_view.find_run(bad)

    def test_transcript_whole_lines_and_offsets(self):
        path = self.run / "transcript.jsonl"
        path.write_text('{"type": "thinking", "text": "one"}\nplain two\n{"type": "thinking", "text": "thr')
        first = runs_view.transcript("pilot-a-r1", 0)
        self.assertEqual([e["text"] for e in first["events"]], ["one", "plain two"])
        with path.open("a") as handle:
            handle.write('ee"}\n')
        second = runs_view.transcript("pilot-a-r1", first["next"])
        self.assertEqual([e["text"] for e in second["events"]], ["three"])
        self.assertEqual(second["next"], path.stat().st_size)
        self.assertTrue(runs_view.transcript("pilot-a-r1", 10**9)["reset"])

    def test_paths_are_checked(self):
        for bad in ("../a", "/etc/passwd", "a//b", "a/./b", "a\nb", "", "x" * 2000):
            with self.assertRaises(ValueError, msg=repr(bad)):
                runs_view.check_path(bad)
        self.assertEqual(runs_view.check_path("scripts/a b.gd"), "scripts/a b.gd")

    def test_engine_path_is_dropped_from_receipts(self):
        out = runs_view.receipt_summary({"model": {"engine": {"name": "llama.cpp", "exe": "/home/x/bin", "backend": "ROCm"}},
                                         "timing": {"complete_s": None, "dnf_reason": "timed out"}})
        self.assertNotIn("exe", json.dumps(out))
        self.assertEqual(out["timing"]["dnf_reason"], "timed out")
        self.assertNotIn("resumes", out)


class TerminalSafetyTests(unittest.TestCase):
    EVIL = "\x1b[2J\x1b]0;pwned\x07\x9b31m\x90q\x9c\x00\x08\x7f\r\nlone\x1b"

    def assert_clean(self, text):
        bad = [c for c in text if (ord(c) < 32 and c != "\t") or 0x7f <= ord(c) <= 0x9f]
        self.assertEqual(bad, [], repr(text))

    def test_clean_strips_controls_and_truncates(self):
        import labtui
        self.assert_clean(labtui.clean(self.EVIL))
        self.assertEqual(labtui.clean("a\tb"), "a\tb")
        self.assertEqual(len(labtui.clean("x" * 500, 50)), 50)
        self.assertEqual(labtui.clean(None), "")

    def test_meter_lines_never_print_controls(self):
        import labtui
        run = {"run_id": "r", "host": "strix1" + self.EVIL, "benchmark": "b" + self.EVIL, "model": "local/m" + self.EVIL,
               "preset": "m" + self.EVIL, "harness": "h" + self.EVIL, "status": "live", "phase": "harness" + self.EVIL,
               "budget_s": 100, "elapsed_s": 50, "tokens_in": self.EVIL, "tokens_out": 1, "last_line": self.EVIL * 3,
               "error": self.EVIL, "reason": None}
        snapshot = {"hosts": {"strix1" + self.EVIL: {"servers": [{"alias": "m" + self.EVIL, "stage": "decode" + self.EVIL,
                                                                   "gen_tps": 1.0, "prompt_tps": 2.0}]}}}
        for line in labtui.meter_lines([run], snapshot):
            self.assert_clean(line)

    def test_errors_leaving_the_tui_are_cleaned(self):
        import labtui
        from unittest import mock
        with mock.patch.object(labtui, "show_meters", side_effect=OSError("strix1: " + self.EVIL)):
            with self.assertRaises(ValueError) as caught:
                labtui.main("runs", ["strix1"])
        self.assert_clean(str(caught.exception))


if __name__ == "__main__":
    unittest.main()
