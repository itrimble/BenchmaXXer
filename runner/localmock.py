"""--unsafe-local: the mock harness and the scorer's --unsafe-local mode on this machine, with no container, no
network gate and no GPU lock. Exists only to test the runner's own plumbing (state, transcript, receipt, scoring)
where podman is not available (e.g. the Mac). Refuses every harness except mock.
A search run (--search) starts the real gate, runner/egress.py with --search, on a short socket folder under /tmp, and
the mock drives the real MCP server (tools/websearch_mcp.py --mode gated) through it. Provider calls go wherever the
gateway's environment points them: the self-tests set WEBSEARCH_TEST_BASE_* to a fake provider on 127.0.0.1 and
WEBSEARCH_KEYS_DIR to fake keys. Without those it would call the real APIs with ~/.config/agent-keys.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

from runner import continuation, fixtures as fixturelib, resume, search as searchlib, watch
from runner.hostexec import ROOT
from runner.session import Run, summarize_score
from runner.state import Ticker, write_json_atomic


class LocalSegment:
    """One mock harness process (the interface of session.RemoteSegment; see resume.run_segments)."""

    def __init__(self, argv, cwd, prompt, remaining):
        self.proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, start_new_session=True)
        self.deadline = time.time() + remaining
        self.marks = {"harness_started": time.time(), "version": sys.version.split()[0], "timed_out": False}
        try:
            self.proc.stdin.write(prompt)
            self.proc.stdin.close()
        except OSError:
            pass

    def lines(self):
        for raw in self.proc.stdout:
            yield raw.decode("utf-8", "replace").rstrip("\n")

    def kill(self):
        try:
            os.killpg(self.proc.pid, signal.SIGKILL)
        except OSError:
            pass

    def expire(self):
        self.marks["timed_out"] = True
        self.kill()

    def finish(self):
        self.marks["exit"] = self.proc.wait()
        self.kill()  # stray children
        return self.marks


class LocalMockRun(Run):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        if self.adapter.name != "mock":
            raise ValueError("--unsafe-local runs only the mock harness")

    def host_marked_regular(self):   # a local run has no host mark
        return False

    def start_gate(self, tmp):
        """The real egress.py with only search.sock, in a short /tmp folder (AF_UNIX paths are limited)."""
        self.sockdir = tempfile.mkdtemp(prefix="bs-", dir="/tmp")
        state = Path(tmp) / "search"
        (state / "cache").mkdir(parents=True)
        for name, body in searchlib.replay_files(self.search).items():
            (state / "cache" / name).write_bytes(body)
        self.gate_log = Path(tmp) / "egress.log"
        argv = [sys.executable, str(ROOT / "runner/egress.py"), "--dir", self.sockdir, "--log", str(self.gate_log),
                "--max-seconds", str(self.budget + 900)]
        argv += searchlib.egress_args(self.search, str(state), os.environ.get("BENCH_SEARCH_SHARED_CACHE"))
        self.gate = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        for _ in range(200):
            if os.path.exists(os.path.join(self.sockdir, "ready")) or self.gate.poll() is not None:
                break
            time.sleep(0.05)
        if not os.path.exists(os.path.join(self.sockdir, "ready")):
            raise RuntimeError("egress gate (search) did not start")
        return searchlib.ctx_entry(self.search, os.path.join(self.sockdir, "search.sock"),
                                   str(ROOT / "tools" / "websearch_mcp.py"))

    def stop_gate(self, tmp):
        if getattr(self, "gate", None) is None:
            return
        self.gate.terminate()
        self.gate.wait(timeout=30)
        self.gate = None
        shutil.rmtree(self.sockdir, ignore_errors=True)
        state = Path(tmp) / "search"
        try:
            self.search_stats = json.loads((state / "stats.json").read_text())
        except (OSError, ValueError):
            self.search_stats = None
        with tarfile.open(self.dir / "search-cache.tar.gz", "w:gz") as tar:
            tar.add(state / "cache", arcname=".")
        self.search_cache = "search-cache.tar.gz"
        shutil.copyfile(self.gate_log, self.dir / "network.log")

    def execute(self):
        start = time.time()
        h_start = h_end = None
        ticker = Ticker(self.state)
        ticker.start()
        with tempfile.TemporaryDirectory(prefix="bench-local-") as tmp:
            try:
                work = Path(tmp) / "work"
                work.mkdir()
                self.ctx = {"run_id": self.run_id, "model": self.model, "budget_s": self.budget, "local": None,
                            "host": "local", "base_url": None, "proxy": None, "search": searchlib.ctx_entry(self.search)}
                self.adapter.check(self.ctx)
                self.fixture = fixturelib.resolve(self.bench, prompt_version=self.prompt_version)
                self.state.phase("workspace")
                self.load_prompt()
                self.argv = [sys.executable, str(ROOT / "runner/harnesses/mock_cli.py"),
                             self.adapter.variant(self.ctx), str(ROOT / "runner/harnesses/mock_golf")]
                if self.search:
                    self.ctx["search"] = self.start_gate(tmp)
                    self.argv += ["--search", self.ctx["search"]["server"], self.ctx["search"]["socket"]]
                if self.continue_from:   # the paused root is BENCH_TEST_PAUSED_ROOT here (tests), never a host's
                    files, links = continuation.seed_local(self.continue_from["run_id"], work)
                    self.receipt["continued_from"] = continuation.receipt_entry(self.continue_from, files, links)
                    self.receipt["continued_from"]["source"] = os.path.join(continuation.local_root(),
                                                                            self.continue_from["run_id"], "work")
                    if self.fixture:
                        self.receipt["fixture"] = fixturelib.receipt_entry(self.fixture, staged=False, note="continued_from")
                elif self.fixture:
                    fixturelib.stage_local(self.fixture, work)
                    self.receipt["fixture"] = fixturelib.receipt_entry(self.fixture, staged=True)
                else:
                    self.receipt["fixture"] = None
                self.state.phase("harness")
                h_start = time.time()
                resume.run_segments(self, lambda n, prompt, remaining: LocalSegment(self.argv, work, prompt, remaining),
                                    lambda: watch.fingerprint(work))
                h_end = time.time()
                self.state.phase("collect")
                self.stop_gate(tmp)
                with tarfile.open(self.dir / "workspace.tar.gz", "w:gz") as tar:
                    tar.add(work, arcname=".")
                self.receipt.update(workspace_tar="workspace.tar.gz", credential_leak_paths=[],
                                    network={"allowlist": [], "model_port": None, "denied": 0,
                                             "search_socket": bool(self.search),
                                             "log": "network.log" if self.search else None},
                                    image={"name": None, "id": None, "note": "unsafe-local: no container"})
                self.state.phase("score")
                out = Path(tmp) / "score.json"
                cmd = [sys.executable, str(ROOT / "benchmarks" / self.bench / "evaluator" / "score.py"),
                       str(work), "--out", str(out), "--unsafe-local"]
                if self.fixture and self.fixture.get("scorer_flag"):
                    cmd += ["--fixture", str(self.fixture["dir"])]
                subprocess.run(cmd, capture_output=True, timeout=3600)
                score = json.loads(out.read_text())
                write_json_atomic(self.dir / "score.json", score)
                self.receipt.update(score=score, score_summary=summarize_score(score))
                self.state.update(score=summarize_score(score))
                self.finish(start, h_start, h_end)
                self.state.phase("done")
            except Exception as error:
                self.receipt["error"] = f"{type(error).__name__}: {error}"
                try:
                    self.stop_gate(tmp)
                except Exception:  # already failing: keep the first error
                    pass
                self.finish(start, h_start, h_end)
                self.state.fail(self.receipt["error"])
        ticker.stop()
        return self.receipt

