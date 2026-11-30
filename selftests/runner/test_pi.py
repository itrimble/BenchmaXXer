#!/usr/bin/env python3
"""Self-tests for the pi adapter (runner/harnesses/pi.py) and its output filter (pi_events.py). Standard library only;
no podman, no network, no real pi: the end-to-end test runs the adapter's argv against a fake `pi` on PATH.

  python3 -m unittest selftests/runner/test_runner.py -v      (from the repository root; imports these classes)
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from runner import harnesses  # noqa: E402
from runner.harnesses import CTL, HOME, HarnessUnsupported  # noqa: E402
from runner.harnesses import pi as pimod  # noqa: E402

LOCAL = {"preset": "qwen-test", "port": 18090, "ctx": 131072, "engine": "llama.cpp abc", "arch": None, "gib": 20}


def ctx(model, local=None):
    return {"run_id": "t1", "model": model, "budget_s": 600, "local": local, "host": "strix2",
            "base_url": "http://127.0.0.1:18081/v1" if local else None, "proxy": "http://127.0.0.1:18080"}


def rec(**fields):
    return json.dumps(fields, ensure_ascii=False)


USAGE = {"input": 100, "output": 20, "cacheRead": 50, "cacheWrite": 5, "totalTokens": 175,
         "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0, "total": 0}}
ASSISTANT = {"role": "assistant", "api": "openai-completions", "provider": "bench-local", "model": "qwen-test",
             "usage": USAGE, "stopReason": "toolUse", "timestamp": 1,
             "content": [{"type": "text", "text": "Listing files"},
                         {"type": "toolCall", "id": "call_1", "name": "bash", "arguments": {"command": "ls"}}]}


class PiAdapterTest(unittest.TestCase):
    def setUp(self):
        self.ad = harnesses.get("pi")
        self.c = ctx("local/qwen-test", LOCAL)

    def test_local_only(self):
        for model in ("opus", "zai-coding-plan/glm-5.1", "openai/gpt-5"):
            with self.assertRaises(HarnessUnsupported) as cm:
                self.ad.check(ctx(model))
            self.assertIn("local", str(cm.exception))
        self.ad.check(self.c)
        self.assertEqual(self.ad.provider_hosts(self.c), [])
        self.assertEqual(self.ad.credentials, [])
        self.assertIsNone(self.ad.cred_export_cmd(self.c))
        self.assertIsNone(self.ad.cred_import_argv(self.c))

    def test_config_files(self):
        files = self.ad.files(self.c)
        models = json.loads(files["pi-models.json"])
        provider = models["providers"]["bench-local"]
        self.assertEqual((provider["baseUrl"], provider["api"]), ("http://127.0.0.1:18081/v1", "openai-completions"))
        self.assertTrue(provider["apiKey"])
        self.assertEqual(len(provider["models"]), 1)
        model = provider["models"][0]
        self.assertEqual((model["id"], model["contextWindow"], model["maxTokens"]), ("qwen-test", 131072, 32768))
        settings = json.loads(files["pi-settings.json"])
        self.assertEqual((settings["defaultProvider"], settings["defaultModel"]), ("bench-local", "qwen-test"))
        self.assertGreaterEqual(settings["compaction"]["reserveTokens"], model["maxTokens"])
        self.assertLess(settings["compaction"]["reserveTokens"] + settings["compaction"]["keepRecentTokens"], 131072)
        self.assertGreaterEqual(settings["httpIdleTimeoutMs"], 600000)
        self.assertIn("def main", files["pi_events.py"])
        self.assertEqual(pimod.limits(65536), (16384, 16384, 16384))
        self.assertEqual(pimod.limits(262144), (32768, 32768, 20000))
        for name, dest in self.ad.installs(self.c):
            self.assertIn(name, files)
            self.assertTrue(any(dest.startswith(d + "/") for d in self.ad.config_dirs), dest)
        env = self.ad.env(self.c)
        self.assertTrue(env["PI_CODING_AGENT_DIR"].startswith(f"{HOME}/.pi/"))
        self.assertEqual(env["PI_OFFLINE"], "1")

    def test_argv(self):
        argv = self.ad.command(self.c)
        self.assertEqual(argv[:3], ["python3", f"{CTL}/pi_events.py", "pi"])
        self.assertEqual(argv[-2:], ["--", "{PROMPT_TEXT}"])
        for flag in ("--no-session", "--no-approve", "--offline", "--no-extensions"):
            self.assertIn(flag, argv)
        self.assertEqual(argv[argv.index("--mode") + 1], "json")
        self.assertEqual(argv[argv.index("--provider") + 1], "bench-local")
        self.assertEqual(argv[argv.index("--model") + 1], "qwen-test")
        self.assertFalse(self.ad.prompt_on_stdin)

    def test_parse_counts_each_assistant_message_once(self):
        ad, usage = self.ad, {}
        delta = rec(type="message_update", usage=USAGE,
                    assistantMessageEvent={"type": "text_delta", "contentIndex": 0, "delta": "Hi"})
        self.assertIsNone(ad.parse(delta, usage))
        self.assertEqual(usage, {})
        user = {"role": "user", "content": "the whole prompt\nsecond line", "timestamp": 1}
        self.assertIsNone(ad.parse(rec(type="message_end", message=user), usage))
        self.assertEqual(ad.parse(rec(type="message_end", message=ASSISTANT), usage), "bash: ls")
        self.assertEqual((usage["in"], usage["out"]), (155, 20))
        ad.parse(rec(type="turn_end", message=ASSISTANT, toolResults=[]), usage)
        ad.parse(rec(type="agent_end", messages=[ASSISTANT], willRetry=False), usage)
        self.assertEqual((usage["in"], usage["out"]), (155, 20))
        self.assertEqual(ad.parse(rec(type="tool_execution_start", toolCallId="call_1", toolName="bash",
                                      args={"command": "ls -la"}), usage), "bash: ls -la")
        ad.parse(rec(type="compaction_end", reason="threshold", aborted=False, willRetry=False,
                     result={"summary": "s", "tokensBefore": 9, "usage": dict(USAGE, input=10, output=2,
                                                                             cacheRead=0, cacheWrite=0)}), usage)
        self.assertEqual((usage["in"], usage["out"]), (165, 22))
        err = dict(ASSISTANT, stopReason="error", errorMessage="400 context size exceeded\nmore", content=[],
                   usage=dict(USAGE, input=0, output=0, cacheRead=0, cacheWrite=0))
        self.assertEqual(ad.parse(rec(type="message_end", message=err), usage), "error: 400 context size exceeded")
        self.assertEqual(ad.parse("plain stderr line", usage), "plain stderr line")
        self.assertEqual(ad.parse(rec(type="bench_pi_filter", dropped_delta_records=3, pi_exit=0), usage),
                         "pi exited 0")


STUB = r'''#!{python}
import json, os, sys
agent = os.environ["PI_CODING_AGENT_DIR"]
models = json.load(open(os.path.join(agent, "models.json")))
settings = json.load(open(os.path.join(agent, "settings.json")))
json.dump({{"argv": sys.argv[1:], "models": models, "settings": settings, "cwd": os.getcwd()}},
          open(os.environ["PI_STUB_LOG"], "w"))
usage = {usage}
def out(**r):
    sys.stdout.write(json.dumps(r, ensure_ascii=False) + "\n")
out(type="session", version=3, id="u1", timestamp="2026-11-25T00:00:00.000Z", cwd=os.getcwd())
out(type="agent_start")
out(type="message_update", usage=usage, assistantMessageEvent={{"type": "text_delta", "contentIndex": 0, "delta": "a"}})
out(type="message_update", usage=usage, assistantMessageEvent={{"type": "toolcall_start", "contentIndex": 1,
    "id": "call_1", "toolName": "bash"}})
out(type="message_update", usage=usage, assistantMessageEvent={{"type": "toolcall_delta", "contentIndex": 1,
    "delta": "{{\"command\""}})
out(type="message_update", usage=usage, assistantMessageEvent={{"type": "text_end", "contentIndex": 0,
    "content": "line still the same record"}})
out(type="message_end", message={{"role": "assistant", "usage": usage, "stopReason": "stop",
    "content": [{{"type": "text", "text": "done"}}]}})
if os.environ.get("PI_STUB_LAST_STOP"):  # a failed final response (pi still exits 0 in JSON mode)
    out(type="message_end", message={{"role": "assistant", "usage": usage, "content": [],
        "stopReason": os.environ["PI_STUB_LAST_STOP"], "errorMessage": "connection refused"}})
out(type="agent_settled", aborted=False)
sys.stdout.flush()
sys.stderr.write("a diagnostic on stderr\n")
sys.exit(int(os.environ.get("PI_STUB_EXIT", "3")))
'''


class PiStubEndToEnd(unittest.TestCase):
    """The adapter's argv, config files and env as inner.py would apply them, against a fake pi on PATH."""

    def run_stub(self, tmp, **stub_env):
        """Stage the adapter's files as stage()/inner.py would and run its argv against the fake pi.
        Returns (exit status, output lines, prompt, the adapter, what the stub saw)."""
        ad = harnesses.get("pi")
        c = ctx("local/qwen-test", LOCAL)
        tmp = Path(tmp)
        bindir, ctl, home, work = tmp / "bin", tmp / "ctl", tmp / "home", tmp / "work"
        for d in (bindir, ctl, home, work):
            d.mkdir()
        stub = bindir / "pi"
        stub.write_text(STUB.format(python=sys.executable, usage=repr(USAGE)))
        stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
        for name, text in ad.files(c).items():                      # stage(): ctl/ files
            (ctl / name).write_text(text)
        for name, dest in ad.installs(c):                           # inner.py: installs
            target = home / os.path.relpath(dest, HOME)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ctl / name, target)
        env = dict(os.environ, PATH=f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}",
                   PI_STUB_LOG=str(tmp / "stub.json"), **stub_env)
        env.update({k: v.replace(HOME, str(home)) for k, v in ad.env(c).items()})
        prompt = "- a prompt that starts with a dash\nand has two lines"
        argv = [prompt if a == "{PROMPT_TEXT}" else a for a in ad.command(c)]
        argv = [sys.executable, str(ctl / "pi_events.py")] + argv[2:]
        proc = subprocess.run(argv, cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=60)
        seen = json.loads((tmp / "stub.json").read_text())
        return proc.returncode, proc.stdout.decode("utf-8"), prompt, ad, seen, work

    def test_failed_final_response_is_not_a_clean_exit(self):
        for stop, pi_exit, want in (("error", "0", 4), ("aborted", "0", 4), ("length", "0", 4), ("error", "1", 1)):
            with tempfile.TemporaryDirectory() as tmp:
                code, raw, *_ = self.run_stub(tmp, PI_STUB_LAST_STOP=stop, PI_STUB_EXIT=pi_exit)
                self.assertEqual(code, want, stop)
                last = json.loads(raw.split("\n")[-2])
                self.assertEqual((last["pi_exit"], last["last_stop_reason"], last["exit"]), (int(pi_exit), stop, want))
        with tempfile.TemporaryDirectory() as tmp:
            code, raw, _, ad, _, _ = self.run_stub(tmp, PI_STUB_EXIT="0")
            self.assertEqual(code, 0)
            self.assertEqual(ad.parse(raw.split("\n")[-2], {}), "pi exited 0")
        line = json.dumps({"type": "bench_pi_filter", "dropped_delta_records": 0, "pi_exit": 0,
                           "last_stop_reason": "error", "exit": 4})
        self.assertEqual(ad.parse(line, {}), "pi exited 0 after a final error response; reporting exit 4")

    def test_filter_config_and_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, raw, prompt, ad, seen, work = self.run_stub(tmp)
            self.assertEqual(code, 3)
            lines = raw.split("\n")[:-1]
            for kind in ("text_delta", "toolcall_delta", "thinking_delta"):
                self.assertNotIn(f'"{kind}"', raw)
            self.assertIn("line still the same record", raw)
            self.assertIn("toolcall_start", raw)
            self.assertIn("a diagnostic on stderr", lines)
            self.assertEqual(json.loads(lines[-1]), {"type": "bench_pi_filter", "dropped_delta_records": 2,
                                                     "pi_exit": 3, "last_stop_reason": "stop", "exit": 3})
            usage = {}
            shown = [ad.parse(line, usage) for line in lines]
            self.assertEqual((usage["in"], usage["out"]), (155, 20))
            self.assertIn("calling bash", shown)
            self.assertIn("done", shown)
            self.assertEqual(seen["argv"][-2:], ["--", prompt])
            self.assertEqual(seen["models"]["providers"]["bench-local"]["models"][0]["contextWindow"], 131072)
            self.assertEqual(seen["settings"]["defaultModel"], "qwen-test")
            self.assertEqual(os.path.realpath(seen["cwd"]), os.path.realpath(work))


if __name__ == "__main__":
    unittest.main()
