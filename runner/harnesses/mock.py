"""Mock harness for runner self-tests: a fake CLI (mock_cli.py) that writes a known mock godot-golf candidate.

Models: "mock/good" (scores the full scripted points), "mock/bad" (wind sign flipped), or "local/<preset>" (good
candidate, plus a GET of the llama-server's /v1/models through the model forward: no generation, no tokens).
Stuck variants for the resume logic (runner/resume.py); each writes half the candidate first and finishes the good
candidate when its prompt carries the runner's resume note:
  mock/loop          prints the same tool call forever (fresh ids and timestamps each time)
  mock/stall         prints one line, then sleeps without writing anything
  mock/crash         exits 1
  mock/context       prints a context-overflow error and exits 0
  mock/quota         prints a provider "Usage limit reached" error and exits 1 (never resumed)
  mock/crash-always  exits 1 on every segment (resume limit)
With --probe (BENCH_MOCK_PROBE=1 in the runner's environment) it also checks the sandbox's network from inside:
direct internet must fail, CONNECT to example.com must be refused, CONNECT to example.org (this adapter's allowlist
for provider models) must be admitted.
Search runs: mock_cli.py --search SERVER SOCKET starts the in-container MCP server (gated) over stdio like a real
harness would, lists its tools, runs one web_search, a web_fetch of the first result and a web_fetch of a loopback URL
(which must be refused), and prints the outcome as a {"type": "search_probe"} event.
"""
import os
from pathlib import Path

from runner.harnesses import CTL, Harness

HERE = Path(__file__).resolve().parent
VARIANTS = ("good", "bad", "loop", "stall", "crash", "context", "quota", "crash-always")


class Mock(Harness):
    name = "mock"
    cli = "python3"
    version_cmd = ["python3", "--version"]
    prompt_on_stdin = True
    supports_local = True
    supports_search = True
    hosts = ["example.org"]
    token_source = "mock (made-up numbers)"

    def check(self, ctx):
        super().check(ctx)
        if not ctx.get("local") and ctx["model"] not in tuple(f"mock/{v}" for v in VARIANTS):
            raise ValueError(f"mock: model must be mock/<{'|'.join(VARIANTS)}> or local/<preset>")

    @staticmethod
    def variant(ctx):
        return "good" if ctx.get("local") else ctx["model"].split("/", 1)[1]

    def env(self, ctx):
        env = {"BENCH_MOCK_STEP_S": os.environ.get("BENCH_MOCK_STEP_S", "1")}
        if not ctx.get("local"):
            env["BENCH_ALLOW_PROBE"] = "example.org"
        return env

    def files(self, ctx):
        files = {"mock_cli.py": (HERE / "mock_cli.py").read_text()}
        for name in ("run.sh", "golf_sim.py", "selftest.json", "results.json"):
            files[f"mock_golf/{name}"] = (HERE / "mock_golf" / name).read_text()
        return files

    def command(self, ctx):
        argv = ["python3", f"{CTL}/mock_cli.py", self.variant(ctx), f"{CTL}/mock_golf"]
        if os.environ.get("BENCH_MOCK_PROBE") == "1":
            argv.append("--probe")
        if ctx.get("search"):
            argv += ["--search", ctx["search"]["server"], ctx["search"]["socket"]]
        return argv

    def endpoint(self, ctx):
        return super().endpoint(ctx) if ctx.get("local") else "none (mock)"


ADAPTER = Mock()
