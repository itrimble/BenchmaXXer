#!/usr/bin/env python3
"""Self-tests for web search (tools/websearch_mcp.py, runner/searchgate.py, runner/search.py, egress --search).

Standard library only. Provider APIs are a fake HTTP server on 127.0.0.1 (WEBSEARCH_TEST_BASE_*), keys are fake files
in a temporary folder (WEBSEARCH_KEYS_DIR): no real provider is ever called and ~/.config/agent-keys is never read.
Run through selftests/runner/test_runner.py, or alone:  python3 -m unittest selftests/runner/test_search.py -v
"""
import json
import os
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import websearch_mcp as ws  # noqa: E402
from runner import harnesses, prompt, search  # noqa: E402
from runner import run as runmod  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from search_fakes import FakeEnv, Gate, ask, assert_no_keys, public  # noqa: E402

class UrlPolicyTest(unittest.TestCase):
    def test_refused(self):
        fake = {"mixed.example.org": ["93.184.215.14", "10.1.2.3"], "rebind.example.org": ["127.0.0.1"],
                "v6.example.org": ["fd7a:115c:a1e0::5"]}

        def resolve(host, port, type=None):
            if host in fake:
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in fake[host]]
            return socket.getaddrinfo(host, port, type=type, flags=socket.AI_NUMERICHOST)
        for url in ("http://localhost:8080/", "http://127.0.0.1/", "http://10.0.0.5/", "http://192.168.1.1/",
                    "http://172.16.3.4/", "http://169.254.169.254/latest/meta-data", "http://100.101.102.103/",
                    "http://[fd7a:115c:a1e0::1]/", "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://0.0.0.0/",
                    "http://224.0.0.1/", "https://box.tail1234.ts.net/", "http://printer.local/", "http://intranet/",
                    "http://x.internal/", "file:///etc/passwd", "ftp://ftp.example.org/", "javascript:alert(1)",
                    "http://user:pw@example.org/", "https://a b.org/", "http:///nohost", "https://mixed.example.org/",
                    "https://rebind.example.org/", "https://v6.example.org/", "http://2130706433/", "",
                    "https://example.org/" + "a" * 3000):
            with self.assertRaises(ws.ToolError, msg=url) as cm:
                ws.check_url(url, resolve)
            self.assertIn(cm.exception.kind, ("refused", "bad_request"), url)

    def test_public_allowed_without_dns(self):
        self.assertEqual(ws.check_url("https://docs.example.org/x?y=1", public), "https://docs.example.org/x?y=1")
        self.assertEqual(ws.check_url("https://8.8.8.8/doc"), "https://8.8.8.8/doc")   # literal: no DNS query

    def test_clamps(self):
        self.assertEqual((ws.clamp_results(1000), ws.clamp_results(-3), ws.clamp_results("x")), (10, 1, 5))
        self.assertEqual((ws.clamp_chars(10 ** 9), ws.clamp_chars(1)), (ws.FETCH_MAX, ws.FETCH_MIN))
        with self.assertRaises(ws.ToolError):
            ws.clean_query("q" * 401)


class KeyFileTest(unittest.TestCase):
    def test_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            cases = {"exa": "EXA_API_KEY=a1\nOTHER=zz\n", "brave": "export BRAVE_API_KEY=\"b2\"\n",
                     "serper": "SOMETHING=c3\n", "firecrawl": "A=1\nB=2\n"}
            for name, text in cases.items():
                Path(tmp, f"{name}.env").write_text(text)
            got = {n: ws.load_key(n, tmp) for n in cases}
            self.assertEqual(got, {"exa": "a1", "brave": "b2", "serper": "c3", "firecrawl": None})
            self.assertIsNone(ws.load_key("exa", tmp + "/missing"))


class ProviderTest(unittest.TestCase):
    def test_search_providers_and_fetch(self):
        with FakeEnv() as env:
            for provider, title in (("exa", "Result 1"), ("brave", "Brave 1"), ("serper", "Serper 1")):
                res = ws.Backend(provider).search("golf drift", 3)
                self.assertEqual(len(res["results"]), 3, provider)
                self.assertEqual(res["results"][0]["title"], title)
                self.assertTrue(res["results"][0]["url"].startswith("https://8.8."))
            self.assertEqual(ws.Backend("brave").search("q", 2)["results"][0]["snippet"], "about q")  # tags stripped
            exa_body = next(c[2] for c in env.calls if c[1] == "/exa/search")
            self.assertEqual((exa_body["numResults"], exa_body["type"]), (3, "auto"))
            page = ws.Backend("exa").fetch("https://8.8.8.8/doc", 1000)
            self.assertEqual((page["source"], page["truncated"], len(page["text"])), ("firecrawl", True, 1000))
            page = ws.Backend("exa").fetch("https://8.8.8.8/fcfail", 1000)
            self.assertEqual((page["source"], page["fallback"]), ("exa", True))

    def test_key_echo_is_redacted(self):
        with FakeEnv():
            with self.assertRaises(ws.ToolError) as cm:
                ws.Backend("exa").search("echo-key", 3)
            self.assertIn("HTTP 401", str(cm.exception))
            self.assertIn("[redacted]", str(cm.exception))
            assert_no_keys(self, str(cm.exception), "error text")


class GatewayTest(unittest.TestCase):
    def test_socket_is_treated_as_hostile(self):
        with FakeEnv() as env, tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "search"
            gate = Gate(state, "--search-max-searches", "3", "--search-max-fetches", "2")
            try:
                r = ask(gate.sock, {"tool": "web_search", "provider": "serper", "base_url": "http://evil.example/",
                                    "headers": {"x": "y"}, "args": {"query": "golf  drift", "num_results": 1000,
                                                                    "provider": "brave"}})
                self.assertTrue(r["ok"], r)
                self.assertEqual(r["result"]["provider"], "exa")
                self.assertEqual(len(r["result"]["results"]), 10)                  # clamped from 1000
                self.assertEqual([c[1] for c in env.calls], ["/exa/search"])       # no serper/brave/evil call
                r = ask(gate.sock, {"tool": "web_fetch", "args": {"url": "http://169.254.169.254/latest"}})
                self.assertEqual((r["ok"], r["kind"]), (False, "refused"))
                r = ask(gate.sock, {"tool": "web_fetch", "args": {"url": "https://8.8.8.8/doc", "max_chars": 10 ** 9}})
                self.assertTrue(r["ok"], r)
                self.assertEqual(len(r["result"]["text"]), ws.FETCH_MAX)
                self.assertEqual(ask(gate.sock, None, raw=b"not json\n")["kind"], "bad_request")
                self.assertEqual(ask(gate.sock, None, raw=b"x" * 20000)["kind"], "bad_request")
                self.assertEqual(ask(gate.sock, {"tool": "shell", "args": {}})["kind"], "bad_request")
                self.assertFalse(ask(gate.sock, {"tool": "web_search", "args": {"query": "echo-key"}})["ok"])
                n_calls = len(env.calls)
                r = ask(gate.sock, {"tool": "web_search", "args": {"query": "golf drift", "num_results": 10}})
                self.assertTrue(r["ok"])                                             # same clamped request: cached
                self.assertEqual(len(env.calls), n_calls)
                r = ask(gate.sock, {"tool": "web_search", "args": {"query": "another"}})
                self.assertEqual((r["ok"], r["kind"]), (False, "cap"))               # 3 searches used: cap reached
                ask(gate.sock, {"tool": "web_fetch", "args": {"url": "https://8.8.8.8/two"}})
                self.assertEqual(ask(gate.sock, {"tool": "web_fetch", "args": {"url": "https://8.8.8.8/3"}})["kind"],
                                 "cap")
            finally:
                gate.stop()
            stats = json.loads((state / "stats.json").read_text())
            self.assertEqual((stats["searches"], stats["fetches"], stats["refused_urls"]), (3, 2, 1))
            self.assertEqual((stats["cap_hits"], stats["cache_hits"]["searches"]), ({"searches": 1, "fetches": 1}, 1))
            gate = Gate(state, "--search-max-searches", "3")               # a resumed segment: counts carry over
            try:
                self.assertEqual(ask(gate.sock, {"tool": "web_search", "args": {"query": "x"}})["kind"], "cap")
            finally:
                gate.stop()
            log = gate.log.read_text()
            self.assertIn("web_search golf%20drift ok:exa results=10", log)
            self.assertIn("web_search golf%20drift cached results=10", log)
            self.assertIn("refused:", log)
            self.assertIn("cap:3", log)
            self.assertNotIn(" denied:", log)
            everything = log + json.dumps(stats) + "".join(p.read_text() for p in (state / "cache").glob("*.json"))
            assert_no_keys(self, everything, "log, stats or cache")

    def test_replay_only_and_shared_cache(self):
        with FakeEnv() as env, tempfile.TemporaryDirectory() as tmp:
            shared = Path(tmp) / "shared"
            gate = Gate(Path(tmp) / "a", "--search-shared-cache", str(shared))
            try:
                self.assertTrue(ask(gate.sock, {"tool": "web_search", "args": {"query": "q1"}})["ok"])
            finally:
                gate.stop()
            gate = Gate(Path(tmp) / "b", "--search-shared-cache", str(shared), "--search-replay-only")
            try:
                n = len(env.calls)
                first = ask(gate.sock, {"tool": "web_search", "args": {"query": "q1"}})
                self.assertTrue(first["ok"])
                self.assertEqual(ask(gate.sock, {"tool": "web_search", "args": {"query": "q2"}})["kind"], "replay_miss")
                self.assertEqual(len(env.calls), n)                               # replay never calls a provider
            finally:
                gate.stop()


class McpServerTest(unittest.TestCase):
    def test_stdio_protocol_direct_mode(self):
        with FakeEnv():
            proc = subprocess.Popen([sys.executable, str(ROOT / "tools/websearch_mcp.py"), "--mode", "direct"],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                    {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                     "params": {"name": "web_search", "arguments": {"query": "golf"}}},
                    {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                     "params": {"name": "web_fetch", "arguments": {"url": "http://localhost:3000/"}}},
                    {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                     "params": {"name": "web_search", "arguments": {"query": "echo-key"}}},
                    {"jsonrpc": "2.0", "id": 6, "method": "nope"},
                    {"jsonrpc": "2.0", "id": 7, "method": "initialize", "params": {"protocolVersion": "1999-01-01"}}]
            out, err = proc.communicate("\n".join(json.dumps(m) for m in msgs) + "\nnot json\n", timeout=60)
            replies = [json.loads(l) for l in out.splitlines()]
            self.assertEqual([r.get("id") for r in replies], [1, 2, 3, 4, 5, 6, 7, None])
            self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-06-18")
            self.assertEqual(replies[6]["result"]["protocolVersion"], "2025-11-25")
            self.assertEqual([t["name"] for t in replies[1]["result"]["tools"]], ["web_search", "web_fetch"])
            self.assertFalse(replies[2]["result"]["isError"])
            self.assertIn("1. Result 1", replies[2]["result"]["content"][0]["text"])
            self.assertTrue(replies[3]["result"]["isError"])
            self.assertTrue(replies[4]["result"]["isError"])
            self.assertEqual((replies[5]["error"]["code"], replies[7]["error"]["code"]), (-32601, -32700))
            assert_no_keys(self, out + err, "MCP stdout/stderr")


class AdapterSearchTest(unittest.TestCase):
    def ctx(self, model, local=None):
        return {"run_id": "t1", "model": model, "budget_s": 600, "local": local, "host": "strix2",
                "base_url": "http://127.0.0.1:18081/v1" if local else None, "proxy": "http://127.0.0.1:18080",
                "search": search.ctx_entry(search.parse(True))}

    def test_opencode_registers_the_server(self):
        local = {"preset": "q", "port": 18090, "ctx": 65536, "engine": None}
        oc = harnesses.get("opencode")
        c = self.ctx("local/q", local)
        oc.check(c)
        cfg = json.loads(oc.files(c)["opencode.json"])
        server = cfg["mcp"]["servers"]["websearch"]
        self.assertEqual(server["command"], ["python3", search.SERVER, "--mode", "gated", "--socket", search.SOCKET])
        self.assertEqual((server["type"], server["codemode"], cfg["websearch"]), ("local", False, False))
        self.assertIn({"action": "webfetch", "resource": "*", "effect": "deny"}, cfg["permissions"])
        self.assertNotIn("mcp", json.loads(oc.files(dict(c, search=None))["opencode.json"]))
        self.assertEqual(harnesses.get("mock").command(self.ctx("mock/good"))[-3:],
                         ["--search", search.SERVER, search.SOCKET])

    def test_unwired_harnesses_refuse(self):
        for name in ("claude", "codex", "dsh", "mcode", "grok", "antigravity"):
            with self.assertRaises(harnesses.HarnessUnsupported, msg=name):
                harnesses.get(name).check(self.ctx("m1"))

    def test_runs_with_a_provider_login_refuse(self):
        with self.assertRaises(harnesses.HarnessUnsupported) as cm:   # the Z.ai login would sit in the container
            harnesses.get("opencode").check(self.ctx("zai-coding-plan/glm-5.1"))
        self.assertIn("login", str(cm.exception))
        harnesses.get("mock").check(self.ctx("mock/good"))           # no login: allowed


class SearchConfigTest(unittest.TestCase):
    def test_parse_and_run_ids(self):
        self.assertIsNone(search.parse(False))
        cfg = search.parse(True)
        self.assertEqual((cfg["provider"], cfg["max_searches"], cfg["max_fetches"]), ("exa", 40, 80))
        for bad in ({"provider": "google"}, {"max_searches": -1}, {"colour": 1}, "yes", {"max_fetches": True}):
            with self.assertRaises(ValueError, msg=bad):
                search.parse(bad)
        spec = {"id": "m1", "benchmarks": ["godot-golf"], "harnesses": ["mock"], "models": ["mock/good"], "host": "h"}
        self.assertEqual(runmod.matrix_cells(spec)[0]["run_id"], "m1-godot-golf-mock-mock-good-r1")
        self.assertEqual(runmod.matrix_cells(dict(spec, search=True))[0]["run_id"],
                         "m1-godot-golf-mock-mock-good-search-r1")
        args = search.egress_args(search.parse({"provider": "brave", "shared_cache": True, "replay_only": True}), "S")
        self.assertEqual(args[:4], ["--search", "brave", "--search-state", "S"])
        self.assertIn("--search-replay-only", args)
        self.assertEqual([label for label, _ in search.key_files(search.parse({"provider": "brave"}))],
                         ["brave", "firecrawl or exa"])
        self.assertEqual(search.summary(None, None), {"enabled": False})


class RemoteStageTest(unittest.TestCase):
    """The container path cannot run here: check what a search run stages, starts and collects on the host."""

    class FakeHost:
        def __init__(self, keys_present=True):
            self.pushed, self.keys_present, self.pulled = {}, keys_present, []

        def run(self, script, **kw):
            # Shaped like subprocess.CompletedProcess: collect() reads .stdout (the live model stream copy).
            return subprocess.CompletedProcess(script, 0, stdout="", stderr="")

        def push(self, files, remote):
            self.pushed.update(files)

        def text(self, script, **kw):
            if "agent-keys" in script:
                return "" if self.keys_present else "missing\n"
            if "podman image inspect" in script:
                return "sha256:abc\n"
            if "scrub.py --scan" in script:
                return '{"hits": 0, "paths": []}'
            if "stats.json" in script:
                return json.dumps({"searches": 4, "fetches": 2, "cap_hits": {"searches": 1, "fetches": 0}})
            return ""

        def pull_tar(self, remote, local):
            self.pulled.append(remote)
            Path(local).write_bytes(b"")

    def make(self, tmp, cfg):
        from runner.session import Run
        run = Run("godot-golf", "opencode", "local/q", "strix2", 600, "t-1", tmp, search=cfg)
        run.ctx = {"run_id": "t-1", "model": "local/q", "budget_s": 600, "host": "strix2", "proxy": "x",
                   "local": {"preset": "q", "port": 18090, "ctx": 65536}, "base_url": "http://127.0.0.1:18081/v1",
                   "search": search.ctx_entry(cfg)}
        return run

    def test_stage_script_collect(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self.make(tmp, search.parse({"provider": "brave", "max_searches": 7, "shared_cache": True}))
            run.host = self.FakeHost()
            run.stage()
            pushed = run.host.pushed
            self.assertIn("ctl/websearch_mcp.py", pushed)
            self.assertIn("ctl/searchgate.py", pushed)
            self.assertIn("websearch", json.loads(pushed["ctl/opencode.json"])["mcp"]["servers"])
            self.assertTrue(pushed["ctl/prompt.md"].endswith(search.note(run.search).encode()))
            self.assertEqual(run.receipt["prompt"]["sha256"], prompt.assemble("godot-golf")[1])
            script = run.harness_script()
            self.assertIn('--search brave --search-state "$HOME/.cache/bench-runs/t-1"/search --search-max-searches 7 '
                          '--search-max-fetches 80 --search-shared-cache "$HOME/.cache/bench-search-cache"', script)
            run.collect()
            self.assertTrue(run.receipt["network"]["search_socket"])
            self.assertEqual(run.host.pulled[-1], '"$HOME/.cache/bench-runs/t-1"/search/cache')
            out = search.summary(run.search, run.search_stats, run.search_cache)
            self.assertEqual((out["searches"], out["cap_reached"], out["cache"]), (4, True, "search-cache.tar.gz"))

    def test_offline_unchanged_and_missing_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self.make(tmp, None)
            run.host = self.FakeHost()
            run.stage()
            self.assertNotIn("ctl/websearch_mcp.py", run.host.pushed)
            self.assertNotIn("--search", run.harness_script())
            self.assertNotIn("search_note", run.receipt["prompt"])
            run = self.make(tmp, search.parse(True))
            run.host = self.FakeHost(keys_present=False)
            with self.assertRaises(RuntimeError):
                run.stage()


class InstallerTest(unittest.TestCase):
    def test_merge_backup_and_rerun(self):
        with tempfile.TemporaryDirectory() as home:
            conf = Path(home) / ".config/opencode/opencode.json"
            conf.parent.mkdir(parents=True)
            conf.write_text(json.dumps({"model": "x/y", "providers": {"p": {"name": "P"}},
                                        "mcp": {"servers": {"other": {"type": "local", "command": ["a"]}}}}))
            env = dict(os.environ, HOME=home, XDG_CONFIG_HOME=str(Path(home) / ".config"),
                       WEBSEARCH_KEYS_DIR=str(Path(home) / "keys"))
            for _ in range(2):
                out = subprocess.run(["bash", str(ROOT / "scripts/websearch-install.sh"), "--provider", "brave"],
                                     env=env, capture_output=True, text=True, timeout=60)
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                time.sleep(1.1)   # distinct backup names
            cfg = json.loads(conf.read_text())
            self.assertEqual(cfg["providers"], {"p": {"name": "P"}})
            self.assertEqual(sorted(cfg["mcp"]["servers"]), ["other", "websearch"])
            cmd = cfg["mcp"]["servers"]["websearch"]["command"]
            self.assertEqual(cmd[1:6], [f"{home}/.local/share/websearch-mcp/websearch_mcp.py", "--mode", "direct",
                                        "--provider", "brave"])
            self.assertTrue(Path(cmd[1]).exists())
            self.assertEqual(len(list(conf.parent.glob("opencode.json.bak-websearch-*"))), 2)
            self.assertIn("warning: no brave.env", out.stdout)


class SearchEndToEnd(unittest.TestCase):
    def run_mock(self, tmp, *extra):
        env = dict(os.environ, BENCH_MOCK_STEP_S="0.1")
        return subprocess.run([sys.executable, str(ROOT / "runner/run.py"), "--bench", "godot-golf", "--harness",
                               "mock", "--model", "mock/good", "--unsafe-local", "--runs-dir", tmp, "--budget", "120",
                               "--search", *extra], capture_output=True, text=True, env=env, timeout=600)

    def test_unsafe_local_search_run_and_replay(self):
        with FakeEnv() as env, tempfile.TemporaryDirectory() as tmp:
            out = self.run_mock(tmp, "--search-max-fetches", "5")
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            run_dir = next(Path(tmp).glob("*-search"))
            r = json.loads((run_dir / "receipt.json").read_text())
            s = r["search"]
            self.assertTrue(s["enabled"])
            self.assertEqual((s["provider"], s["searches"], s["fetches"], s["refused_urls"]), ("exa", 1, 1, 1))
            self.assertEqual(s["caps"], {"searches": 40, "fetches": 5})
            self.assertFalse(s["cap_reached"])
            self.assertEqual(r["prompt"]["sha256"], prompt.assemble("godot-golf")[1])
            self.assertIn("web_search", r["prompt"]["search_note"])
            self.assertEqual(r["score_summary"]["scripted"], 70.0)
            tr = (run_dir / "transcript.jsonl").read_text()
            probe = next(json.loads(l)["results"] for l in tr.splitlines() if '"search_probe"' in l)
            self.assertEqual(probe["tools"], ["web_search", "web_fetch"])
            self.assertEqual((probe["search_error"], probe["fetch_error"], probe["loopback_refused"]),
                             (False, False, True))
            self.assertEqual(probe["first_url"], "https://8.8.8.1/page1")
            self.assertIn("web_fetch https://8.8.8.1/page1 ok:firecrawl", (run_dir / "network.log").read_text())
            with tarfile.open(run_dir / "search-cache.tar.gz") as tar:
                cached = [m for m in tar.getmembers() if m.isfile()]
                self.assertEqual(len(cached), 2)
                blob = b"".join(tar.extractfile(m).read() for m in cached).decode()
            for p in run_dir.rglob("*"):
                if p.is_file() and not p.name.endswith(".gz"):
                    assert_no_keys(self, p.read_text(errors="replace"), str(p))
            assert_no_keys(self, blob + out.stdout + out.stderr, "cache archive or runner output")
            calls = len(env.calls)
            out = self.run_mock(tmp + "/replay", "--search-replay-from", str(run_dir), "--search-replay-only")
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            r2 = json.loads(next(Path(tmp, "replay").glob("*/receipt.json")).read_text())
            self.assertEqual((r2["search"]["cache_hits"], r2["search"]["replay_misses"]),
                             ({"searches": 1, "fetches": 1}, 0))
            self.assertEqual(len(env.calls), calls)                               # replay called no provider


if __name__ == "__main__":
    unittest.main()
