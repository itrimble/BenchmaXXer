"""Grok Build 1.0.92 (`grok`). Flags checked with `grok --help` and `grok agent --help` on strix2, 2026-11-25.

Non-interactive: headless single-turn mode, `grok --prompt-file <file>` ("Single-turn prompt from a file": one user
turn; the agent keeps calling tools within it), `--output-format streaming-json`, `--always-approve` plus
`--permission-mode bypassPermissions` (auto-approve every tool), `--cwd /work`, `--no-memory` (no cross-session
memory), `--disable-web-search` (the gate would refuse it anyway). `grok agent stdio|headless|serve` are protocol
servers for other clients, not a one-shot mode, so they are not used.
Model: `-m <model id>` (e.g. grok-build; `grok models` lists them and was not run, it needs the login).
Login: ~/.grok/auth.json only, copied into a tmpfs ~/.grok (no host config.toml, hooks, skills or MCP servers).
Same refresh caveat as claude.py. UNTESTED with a real model. Local models: not wired.
"""
from runner.harnesses import HOME, PROMPT, Harness


class Grok(Harness):
    name = "grok"
    cli = "grok"
    version_cmd = ["grok", "--version"]
    credentials = [(".grok/auth.json", f"{HOME}/.grok/auth.json")]
    config_dirs = [f"{HOME}/.grok"]
    hosts = [".x.ai", "x.ai", "grok.com", ".grok.com"]

    def command(self, ctx):
        return ["grok", "--prompt-file", PROMPT, "--output-format", "streaming-json", "--always-approve",
                "--permission-mode", "bypassPermissions", "--cwd", "/work", "--no-memory", "--disable-web-search",
                "-m", ctx["model"]]


ADAPTER = Grok()
