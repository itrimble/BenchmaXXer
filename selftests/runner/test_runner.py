#!/usr/bin/env python3
"""Self-tests for runner/ (standard library only; no podman, no network, no model).

  python3 -m unittest selftests/runner/test_runner.py -v      (from the repository root)

The container path is tested on a strix host with selftests/runner/strix_e2e.sh.
"""
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from runner import harnesses, prompt, scrub, state  # noqa: E402
from runner import run as runmod  # noqa: E402
from runner.harnesses import PROMPT  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_resume import (BudgetTest, ClassifyTest, DriverTest, LoopTest, RemoteSegmentScriptTest,  # noqa: E402,F401
                         ResumeEndToEnd, StallTest)
from test_search import (AdapterSearchTest, GatewayTest, InstallerTest, KeyFileTest, McpServerTest,  # noqa: E402,F401
                         ProviderTest, RemoteStageTest, SearchConfigTest, SearchEndToEnd, UrlPolicyTest)
from test_pi import PiAdapterTest, PiStubEndToEnd  # noqa: E402,F401
from test_continue import (ArgumentTest, ContinueEndToEnd, HostScriptTest, NoteAndBudgetTest)  # noqa: E402,F401

LOCAL = {"preset": "qwen-test", "port": 18090, "ctx": 131072, "engine": "llama.cpp abc", "arch": None, "gib": 20}


def ctx(model, local=None):
    return {"run_id": "t1", "model": model, "budget_s": 600, "local": local, "host": "strix2",
            "base_url": "http://127.0.0.1:18081/v1" if local else None, "proxy": "http://127.0.0.1:18080"}


class PromptTest(unittest.TestCase):
    def test_concatenation_and_hash(self):
        data, sha, parts = prompt.assemble("godot-golf")
        self.assertEqual(parts, ["benchmarks/godot-golf/task.md", "environments/linux-sandbox.md",
                                 "contract/output-contract.md"])
        raw = b"".join((ROOT / p).read_bytes() for p in parts)
        self.assertEqual(data, raw)
        self.assertEqual(sha, hashlib.sha256(raw).hexdigest())

    def test_comfy_profile_and_bad_ids(self):
        self.assertEqual(prompt.profile_for("comfyui-game-trailer"), "comfyui-host")
        for bad in ("../etc", "Godot", "", "a" * 80):
            with self.assertRaises(ValueError):
                prompt.assemble(bad)


class ScrubTest(unittest.TestCase):
    def test_patterns(self):
        samples = ["key sk-ant-oat01-" + "A1b2" * 10, "Authorization: Bearer " + "x9Y8" * 8,
                   '{"access_token": "' + "q1W2e3R4t5" * 3 + '"}', "eyJhbGciOiJIUzI1.eyJzdWIiOiIxMjM0.SflKxwRJSMeKKF2QT4",
                   "zai " + "0123456789abcdef" * 2 + ".AbCdEfGh12345678", "AIza" + "B" * 35, "xai-" + "k3" * 15]
        for s in samples:
            out = scrub.scrub(s)
            self.assertIn(scrub.MASK, out, s)
        self.assertEqual(scrub.scrub("plain build log: 70/70 points"), "plain build log: 70/70 points")

    def test_exact_values_and_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            cred = Path(tmp) / "cred.json"
            secret = "Zq8" + "mN4" * 10
            cred.write_text(json.dumps({"claudeAiOauth": {"accessToken": secret, "expiresAt": 1795642386164}}))
            exact = scrub.exact_values([cred])
            self.assertIn(secret, exact)
            self.assertNotIn("claudeAiOauth", exact)
            self.assertEqual(scrub.scrub(f"echo {secret}", exact), f"echo {scrub.MASK}")
            ws = Path(tmp) / "ws"
            (ws / "sub").mkdir(parents=True)
            (ws / "sub" / "leak.txt").write_text(f"token={secret}\n")
            (ws / "ok.txt").write_text("nothing here\n")
            self.assertEqual(scrub.scan(ws, exact), [os.path.join("sub", "leak.txt")])
            login = Path(tmp) / "login" / "prod" / "en"      # a login folder (MiniMax keeps one)
            login.mkdir(parents=True)
            other = "Pp7" + "xK2" * 10
            (login / "token").write_text(other)
            self.assertIn(other, scrub.exact_values([Path(tmp) / "login"]))

    def test_filter_cli(self):
        out = subprocess.run([sys.executable, str(ROOT / "runner/scrub.py")], input=b"a sk-" + b"Q1" * 15 + b"\nfine\n",
                             capture_output=True).stdout.decode()
        self.assertEqual(out, f"a {scrub.MASK}\nfine\n")


class StateTest(unittest.TestCase):
    def test_run_state_phases(self):
        with tempfile.TemporaryDirectory() as tmp:
            seen = []
            st = state.RunState(tmp, "r1", "godot-golf", "mock", "mock/good", "local", 600, on_change=seen.append)
            d = json.loads((Path(tmp) / "state.json").read_text())
            self.assertEqual(d["phase"], "queued")
            for key in ("run_id", "benchmark", "harness", "model", "host", "phase", "phase_started", "started",
                        "budget_s", "elapsed_s", "tokens_in", "tokens_out", "last_line", "score", "error"):
                self.assertIn(key, d)
            st.phase("harness")
            st.update(last_line="x" * 500, tokens_in=5)
            time.sleep(0.2)
            st.flush()
            d = json.loads((Path(tmp) / "state.json").read_text())
            self.assertEqual(len(d["last_line"]), 200)
            self.assertGreater(d["elapsed_s"], 0)
            st.fail("boom")
            d = json.loads((Path(tmp) / "state.json").read_text())
            self.assertEqual((d["phase"], d["error"]), ("failed", "boom"))
            self.assertTrue(seen)
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["state.json"])  # no temp files left

    def test_matrix_cells_and_state(self):
        spec = {"id": "m1", "benchmarks": ["godot-golf"], "harnesses": ["mock", "opencode"],
                "models": {"mock": ["mock/good", {"model": "mock/bad", "host": "strix1"}], "opencode": ["local/q"]},
                "repeats": 2, "host": "strix2"}
        cells = runmod.matrix_cells(spec)
        self.assertEqual(len(cells), 6)
        self.assertEqual(cells[0]["run_id"], "m1-godot-golf-mock-mock-good-r1")
        self.assertEqual(cells[3]["run_id"], "m1-godot-golf-opencode-local-q-r2")   # second repeat reversed
        self.assertEqual(cells[1]["host"], "strix1")
        with tempfile.TemporaryDirectory() as tmp:
            ms = state.MatrixState(Path(tmp) / "matrix-m1.json", "m1", "m.json", cells)
            ms.cell_update(cells[0]["run_id"], {"phase": "done", "elapsed_s": 3, "score": {"scripted": 70}})
            d = json.loads((Path(tmp) / "matrix-m1.json").read_text())
            self.assertEqual((d["done"], d["total"]), (1, 6))

    def test_suite_catalog_is_one_batch(self):
        spec = runmod.suite_spec("pi", "local/flash-next", "strix2", suite_id="suite", repeats=1, budget="30m")
        catalog = json.loads((ROOT / "suite.json").read_text())["benchmarks"]
        self.assertEqual(spec["benchmarks"], [item["id"] for item in catalog])
        self.assertEqual(len(spec["benchmarks"]), 25)
        cells = runmod.matrix_cells(spec)
        self.assertEqual([cell["benchmark"] for cell in cells], spec["benchmarks"])
        self.assertTrue(all(cell["host"] == "strix2" and cell["model"] == "local/flash-next" for cell in cells))
        self.assertEqual(cells[0]["run_id"], f"suite-{spec['benchmarks'][0]}-pi-local-flash-next-r1")
        self.assertEqual(cells[-1]["benchmark"], catalog[-1]["id"])

    def test_a_batch_lock_is_kept_for_the_next_cell(self):
        from runner.session import release_owned_lock
        released = []

        class Lock:
            def release(self):
                released.append(True)

        release_owned_lock(Lock(), own_lock=False)
        self.assertEqual(released, [])
        release_owned_lock(Lock(), own_lock=True)
        self.assertEqual(released, [True])
        release_owned_lock(None, own_lock=True)


class AdapterTest(unittest.TestCase):
    def test_all_adapters_build_commands(self):
        models = {"claude": "opus", "codex": "gpt-5.5", "opencode": "zai-coding-plan/glm-5.1", "dsh": "deepseek-pro",
                  "mcode": "minimax/MiniMax-M3", "grok": "grok-build", "antigravity": "gemini-3-pro", "mock": "mock/good"}
        for name in harnesses.NAMES:
            ad = harnesses.get(name)
            if not ad.supports_provider:  # local-only adapters (pi): covered by test_pi.py
                continue
            c = ctx(models[name])
            ad.check(c)
            argv = ad.command(c)
            self.assertTrue(argv and isinstance(argv, list), name)
            self.assertTrue(ad.prompt_on_stdin or "{PROMPT_TEXT}" in argv or PROMPT in argv, name)
            for _, dest in ad.credentials:
                self.assertTrue(dest.startswith("env:") or any(dest.startswith(d) for d in ad.config_dirs),
                                f"{name}: credential copied outside its tmpfs config dirs")
            ad.files(c)
            self.assertTrue(ad.provider_hosts(c), name)

    def test_auto_approve_flags(self):
        flags = {"claude": "--dangerously-skip-permissions", "codex": "--dangerously-bypass-approvals-and-sandbox",
                 "opencode": "--auto", "dsh": "danger-full-access", "mcode": "full", "grok": "--always-approve",
                 "antigravity": "--dangerously-skip-permissions"}
        for name, flag in flags.items():
            ad = harnesses.get(name)
            model = "zai-coding-plan/glm-5.1" if name == "opencode" else "m1"
            self.assertIn(flag, ad.command(ctx(model)), name)

    def test_local_models(self):
        for name in ("claude", "dsh", "mcode", "grok", "antigravity"):
            with self.assertRaises(ValueError, msg=name):
                harnesses.get(name).check(ctx("local/qwen-test", LOCAL))
        oc = harnesses.get("opencode")
        c = ctx("local/qwen-test", LOCAL)
        oc.check(c)
        cfg = json.loads(oc.files(c)["opencode.json"])
        self.assertEqual(cfg["providers"]["bench-local"]["settings"]["baseURL"], "http://127.0.0.1:18081/v1")
        self.assertEqual(oc.provider_hosts(c), [])
        self.assertIsNone(oc.cred_export_cmd(c))
        with self.assertRaises(ValueError):
            oc.check(ctx("openai/gpt-5"))
        self.assertIn("-m", harnesses.get("codex").command(c))

    def test_claude_parse(self):
        ad, usage = harnesses.get("claude"), {}
        line = json.dumps({"type": "assistant", "message": {"id": "m1", "usage": {
            "input_tokens": 10, "cache_read_input_tokens": 100, "output_tokens": 5},
            "content": [{"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}})
        self.assertEqual(ad.parse(line, usage), "Bash: ls")
        ad.parse(line, usage)  # the same message again must not double count
        self.assertEqual((usage["in"], usage["out"]), (110, 5))
        ad.parse(json.dumps({"type": "result", "subtype": "success", "num_turns": 3, "total_cost_usd": 0.5,
                             "usage": {"input_tokens": 20, "cache_read_input_tokens": 300, "output_tokens": 40}}), usage)
        self.assertEqual((usage["in"], usage["out"], usage["cost_usd"]), (320, 40, 0.5))

    def test_codex_and_generic_parse(self):
        usage = {}
        codex = harnesses.get("codex")
        codex.parse(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 7, "output_tokens": 3}}), usage)
        codex.parse(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 7, "output_tokens": 3}}), usage)
        self.assertEqual((usage["in"], usage["out"]), (14, 6))
        usage = {}
        self.assertEqual(harnesses.generic_parse('{"type":"step","text":"hello\\nworld","usage":{"prompt_tokens":4,'
                                                 '"completion_tokens":2}}', usage), "hello")
        harnesses.generic_parse('{"type":"result","usage":{"input_tokens":9,"output_tokens":1}}', usage)
        harnesses.generic_parse('{"type":"step","usage":{"input_tokens":9,"output_tokens":1}}', usage)
        self.assertEqual((usage["in"], usage["out"]), (9, 1))
        self.assertEqual(harnesses.generic_parse("plain text line", {}), "plain text line")


class EgressTest(unittest.TestCase):
    def test_gate_and_relay(self):
        echo = socket.socket()
        echo.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        port = next(p for p in range(18099, 18082, -1) if not _busy(p))
        echo.bind(("127.0.0.1", port))
        echo.listen(4)

        def serve():  # the relay readiness check also connects once, so keep accepting
            while True:
                try:
                    conn, _ = echo.accept()
                except OSError:
                    return
                conn.sendall(conn.recv(100).upper())
                conn.close()
        threading.Thread(target=serve, daemon=True).start()
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:   # short path: Unix socket names are limited
            log = Path(tmp) / "egress.log"
            gate = subprocess.Popen([sys.executable, str(ROOT / "runner/egress.py"), "--dir", tmp, "--allow", "localhost",
                                     "--allow", ".example.org", "--model-port", str(port), "--log", str(log)])
            try:
                for _ in range(100):
                    if (Path(tmp) / "ready").exists():
                        break
                    time.sleep(0.05)
                self.assertEqual(_connect(tmp, "example.com"), "HTTP/1.1 403 Forbidden")
                self.assertEqual(_connect(tmp, "localhost"), "HTTP/1.1 502 Bad Gateway")  # loopback is never admitted
                self.assertEqual(_connect(tmp, "a.example.org", 22), "HTTP/1.1 403 Forbidden")
                s = socket.socket(socket.AF_UNIX)
                s.connect(f"{tmp}/proxy.sock")
                s.sendall(b"GET http://example.org/ HTTP/1.1\r\n\r\n")
                self.assertTrue(s.recv(100).startswith(b"HTTP/1.1 403"))
                s.close()
                rport = next(p for p in range(18181, 18199) if not _busy(p))
                relay = subprocess.Popen([sys.executable, str(ROOT / "runner/relay.py"), f"{rport}={tmp}/model.sock"])
                try:
                    for _ in range(100):
                        if _busy(rport):
                            break
                        time.sleep(0.05)
                    c = socket.create_connection(("127.0.0.1", rport), timeout=5)
                    c.sendall(b"ping")
                    self.assertEqual(c.recv(10), b"PING")
                    c.close()
                finally:
                    relay.kill()
                    relay.wait()
            finally:
                gate.terminate()
                gate.wait()
                echo.close()
            text = log.read_text()
            self.assertIn("example.com:443 denied:not-allowlisted", text)
            self.assertIn(f"model 127.0.0.1:{port} allowed", text)


def _busy(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def _connect(sockdir, host, port=443):
    s = socket.socket(socket.AF_UNIX)
    s.connect(f"{sockdir}/proxy.sock")
    s.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\n\r\n".encode())
    reply = s.recv(200).split(b"\r\n", 1)[0].decode()
    s.close()
    return reply


class TimingTest(unittest.TestCase):
    """Complete time counts only a clean, self-ended finish inside the budget; everything else is a DNF with a reason."""

    def timing(self, marks, error=None, h=(100.0, 400.0)):
        from types import SimpleNamespace
        from runner.session import Run
        with tempfile.TemporaryDirectory() as tmp:
            st = state.RunState(tmp, "r", "godot-golf", "mock", "m", "local", 600)
            st.phase("workspace"); st.phase("harness"); st.phase("score")
            fake = SimpleNamespace(marks=marks, receipt={"error": error} if error else {}, budget=600, state=st)
            return Run.timing(fake, 50.0, 460.0, *h)

    def test_clean_finish_counts(self):
        t = self.timing({"exit": 0, "timed_out": False})
        self.assertTrue(t["completed"]); self.assertEqual(t["complete_s"], 300.0); self.assertIsNone(t["dnf_reason"])
        self.assertEqual(t["wall_s"], 410.0)
        self.assertTrue({"workspace", "harness", "score"} <= set(t["phase_s"]))

    def test_dnf_cases(self):
        cases = [({"exit": 0, "timed_out": True}, None, "timed out at the 600 s budget"),
                 ({"exit": 0, "killed_by_runner": True}, None, "killed by the runner"),
                 ({"exit": 2}, None, "harness exited 2"),
                 ({"exit": 0}, "RuntimeError: boom", "runner error")]
        for marks, error, reason in cases:
            t = self.timing(marks, error)
            self.assertFalse(t["completed"]); self.assertIsNone(t["complete_s"]); self.assertEqual(t["dnf_reason"], reason)
            self.assertEqual(t["harness_s"], 300.0)  # the time worked is still recorded, just not as a completion
        t = self.timing({"exit": 0}, h=(None, None))
        self.assertEqual(t["dnf_reason"], "harness did not run"); self.assertIsNone(t["harness_s"])

    def test_state_wall_and_phase_times(self):
        with tempfile.TemporaryDirectory() as tmp:
            st = state.RunState(tmp, "r", "b", "mock", "m", "local", 600)
            st.phase("queued"); st.phase("queued"); st.phase("workspace"); st.phase("done")
            d = json.loads((Path(tmp) / "state.json").read_text())
            self.assertIn("queued", d["phase_s"]); self.assertIn("workspace", d["phase_s"])
            self.assertGreaterEqual(d["wall_s"], 0.0); self.assertIsNone(d["complete_s"])


class ComfyForwardTest(unittest.TestCase):
    def test_only_8188_is_accepted(self):
        proc = subprocess.run([sys.executable, str(ROOT / "runner/egress.py"), "--dir", "/tmp",
                               "--comfy-port", "8189"], capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("8188", proc.stderr)

    def test_command_line_must_be_the_loopback_server(self):
        from runner.comfyhost import argv, ours
        home = Path("/home/ian/.local/share/fleet-ai")
        good = " ".join(argv(home / "venv/bin/python", home / "ComfyUI",
                             home / "models/comfy-trees/bench-image"))
        self.assertIn("--models-directory", good)
        self.assertIn("--whitelist-custom-nodes ComfyUI-GGUF-h3", good)
        self.assertIn("--disable-all-custom-nodes", good)
        self.assertTrue(ours(good))
        self.assertFalse(ours(good.replace(" --whitelist-custom-nodes ComfyUI-GGUF-h3", "")))
        self.assertFalse(ours(good.replace("--listen 127.0.0.1", "--listen")))
        self.assertFalse(ours(good.replace("127.0.0.1", "0.0.0.0")))
        self.assertFalse(ours(good.replace(" --models-directory ", " ")))

    def test_fixture_files_are_staged_under_work(self):
        from runner.session import fixture_payload
        from runner.comfyhost import BENCHES
        from runner.schedule import COMFY
        self.assertEqual(BENCHES, set(COMFY))
        files = fixture_payload("comfy-golf")
        self.assertIn("work/fixture/package.json", files)
        self.assertTrue(files["work/fixture/package.json"].is_file())

    def test_missing_or_changed_reference_plates_refuse_the_run(self):
        import shutil
        from runner.fixtures import plate_problems
        bench = "last-train-below-trailer"
        self.assertEqual(plate_problems("comfy-golf"), [])   # no plates.json: nothing to check
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / "benchmarks" / bench, Path(tmp) / "benchmarks" / bench)
            refs = Path(tmp) / "benchmarks" / bench / "fixture" / "references"
            names = [p["file"] for p in json.loads((refs / "plates.json").read_text())["plates"]]
            for name in names:   # the public repository ships the manifest without the plates
                (refs / name).unlink(missing_ok=True)
            problems = plate_problems(bench, root=tmp)
            self.assertEqual(len(problems), len(names))
            self.assertTrue(all("missing reference plate" in p for p in problems))
            (refs / names[0]).write_bytes(b"not the plate")
            self.assertIn("does not match the sha256", plate_problems(bench, root=tmp)[0])

    def test_socket_forwards_only_to_loopback_8188(self):
        if _busy(8188):
            self.skipTest("8188 is already in use")
        echo = socket.socket()
        echo.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        echo.bind(("127.0.0.1", 8188))
        echo.listen(4)

        def serve():
            while True:
                try:
                    conn, _ = echo.accept()
                except OSError:
                    return
                conn.sendall(conn.recv(100).upper())
                conn.close()
        threading.Thread(target=serve, daemon=True).start()
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            gate = subprocess.Popen([sys.executable, str(ROOT / "runner/egress.py"), "--dir", tmp,
                                     "--comfy-port", "8188", "--log", str(Path(tmp) / "egress.log"),
                                     "--max-seconds", "5"])
            try:
                for _ in range(50):
                    if (Path(tmp) / "ready").exists():
                        break
                    time.sleep(0.05)
                self.assertTrue((Path(tmp) / "comfy.sock").is_socket())
                s = socket.socket(socket.AF_UNIX)
                s.connect(f"{tmp}/comfy.sock")
                s.sendall(b"ping")
                self.assertEqual(s.recv(10), b"PING")
                s.close()
            finally:
                gate.kill()
                gate.wait()
                echo.close()


class EgressLongPathTest(unittest.TestCase):
    def test_sockets_bind_in_a_folder_longer_than_af_unix_allows(self):
        with tempfile.TemporaryDirectory() as tmp:
            sock = Path(tmp) / ("x" * 60) / ("golf-inkling-agent-godot-golf-opencode-local-inkling2-mini-agent-r1") / "sock"
            sock.mkdir(parents=True)
            self.assertGreater(len(str(sock / "proxy.sock")), 108)
            proc = subprocess.Popen([sys.executable, str(ROOT / "runner" / "egress.py"), "--dir", str(sock),
                                     "--allow", "example.org", "--model-port", "18083", "--log", str(Path(tmp) / "e.log"),
                                     "--max-seconds", "5"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            try:
                for _ in range(50):
                    if (sock / "ready").exists():
                        break
                    time.sleep(0.1)
                self.assertTrue((sock / "ready").exists(), proc.stderr.read().decode() if proc.poll() is not None else "")
                self.assertTrue((sock / "proxy.sock").is_socket() and (sock / "model.sock").is_socket())
            finally:
                proc.kill(); proc.wait()


class LocalMockEndToEnd(unittest.TestCase):
    def test_good_and_bad(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, BENCH_MOCK_STEP_S="0.1")
            for model, want in (("mock/good", 70.0), ("mock/bad", None)):
                out = subprocess.run([sys.executable, str(ROOT / "runner/run.py"), "--bench", "godot-golf", "--harness",
                                      "mock", "--model", model, "--unsafe-local", "--runs-dir", tmp, "--budget", "120"],
                                     capture_output=True, text=True, env=env, timeout=600)
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            receipts = {json.loads(p.read_text())["model"]["id"]: json.loads(p.read_text())
                        for p in Path(tmp).glob("*/receipt.json")}
            good, bad = receipts["mock/good"], receipts["mock/bad"]
            self.assertEqual(good["score_summary"]["scripted"], 70.0)
            self.assertLess(bad["score_summary"]["scripted"], 70.0)
            self.assertIn("calm-vs-crosswind", bad["score"]["unreproduced_claims"])
            self.assertEqual(good["prompt"]["sha256"], prompt.assemble("godot-golf")[1])
            self.assertEqual((good["tokens"]["in"], good["tokens"]["out"]), (3000, 300))
            st = json.loads((Path(tmp) / good["run_id"] / "state.json").read_text())
            self.assertEqual(st["phase"], "done")


if __name__ == "__main__":
    unittest.main()
