"""MiniMax Code 0.7.9 (`mcode`). Flags checked with `mcode --help`, `mcode exec --help` and `mcode provider --help` on
strix2, 2026-11-25.

Non-interactive: `mcode exec --input - --cwd /work --permission full --output-format stream-json --timeout <s>s`
reads the prompt from stdin and runs it without the TUI. `--permission full` is the non-asking policy ("ask requires
TUI/ACP"; the other choices are smart and off). `--timeout` is set to the run budget as a second stop.
Model: `--model <provider/model>`, e.g. minimax/MiniMax-M3 (provider and model names from the host's
~/.minimax/config.yaml).
Login: the MiniMax account login folder ~/.minimax/auth (mounted read-only, copied to a tmpfs), plus the two
non-secret files it needs to pick the region and providers: ~/.minimax/preferences/mcode-region.json and
~/.minimax/config.yaml. No hooks, MCP servers, skills or plugins from the host. UNTESTED with a real model.
Local models: not wired.
"""
from runner.harnesses import HOME, Harness


class MCode(Harness):
    name = "mcode"
    cli = "mcode"
    version_cmd = ["mcode", "--version"]
    prompt_on_stdin = True
    credentials = [(".minimax/auth", f"{HOME}/.minimax/auth"),
                   (".minimax/preferences/mcode-region.json", f"{HOME}/.minimax/preferences/mcode-region.json"),
                   (".minimax/config.yaml", f"{HOME}/.minimax/config.yaml")]
    config_dirs = [f"{HOME}/.minimax"]
    hosts = [".minimax.io", "minimax.io", ".minimaxi.com", "minimaxi.com"]

    def command(self, ctx):
        return ["mcode", "exec", "--input", "-", "--cwd", "/work", "--permission", "full",
                "--output-format", "stream-json", "--timeout", f"{int(ctx['budget_s'])}s", "--model", ctx["model"]]


ADAPTER = MCode()
