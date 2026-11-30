"""Codex CLI 0.172.0 (`codex`). Flags checked with `codex --help` and `codex exec --help` on strix2, 2026-11-25.

Non-interactive: `codex exec` with `-` reads the prompt from stdin; `--json` prints events as JSONL (token usage on
`turn.completed` events); `--dangerously-bypass-approvals-and-sandbox` skips approvals and Codex's own sandbox (the
help text: "intended solely for running in environments that are externally sandboxed" - the container is);
`--skip-git-repo-check` because /work starts empty; `--ephemeral` keeps no session files; `-C /work`.
Model: `-m <model>`. Login: ~/.codex/auth.json only, copied into CODEX_HOME on a tmpfs (no host config.toml).
Local models ("local/<preset>"): a custom provider set with `-c model_providers.bench...` pointing at the
llama-server forward. UNTESTED: whether Codex 0.172's wire API ("responses") works against llama-server; set
BENCH_CODEX_WIRE_API=chat in the runner's environment to try the chat API instead.
Same refresh-token caveat as claude.py (no write-back to the host's auth.json). Not run against a real model.
"""
import os

from runner.harnesses import HOME, Harness, find_text, load


class Codex(Harness):
    name = "codex"
    cli = "codex"
    version_cmd = ["codex", "--version"]
    prompt_on_stdin = True
    supports_local = True
    credentials = [(".codex/auth.json", f"{HOME}/.codex/auth.json")]
    config_dirs = [f"{HOME}/.codex"]
    hosts = ["chatgpt.com", "api.openai.com", "auth.openai.com"]
    token_source = "turn.completed usage, summed (schema from Codex docs, not checked against a real run)"

    def env(self, ctx):
        return {"CODEX_HOME": f"{HOME}/.codex"}

    def command(self, ctx):
        argv = ["codex", "exec", "--json", "--skip-git-repo-check", "--ephemeral",
                "--dangerously-bypass-approvals-and-sandbox", "-C", "/work",
                "-o", f"{HOME}/.codex/last-message.txt"]
        if ctx.get("local"):
            wire = os.environ.get("BENCH_CODEX_WIRE_API", "responses")
            argv += ["-c", 'model_provider="bench"', "-c", 'model_providers.bench.name="bench-local"',
                     "-c", f'model_providers.bench.base_url="{ctx["base_url"]}"',
                     "-c", f'model_providers.bench.wire_api="{wire}"',
                     "-m", ctx["local"]["preset"]]
        else:
            argv += ["-m", ctx["model"]]
        return argv + ["-"]

    def parse(self, line, usage):
        obj = load(line)
        if obj is None:
            return line.strip() or None
        if obj.get("type") == "turn.completed" and isinstance(obj.get("usage"), dict):
            u = obj["usage"]
            usage["in"] = (usage.get("in") or 0) + int(u.get("input_tokens") or 0)
            usage["out"] = (usage.get("out") or 0) + int(u.get("output_tokens") or 0)
            return "turn completed"
        item = obj.get("item") or {}
        if item.get("type") == "command_execution":
            return f"exec: {item.get('command', '')}"
        text = find_text(item or obj)
        return text.splitlines()[0] if text else None


ADAPTER = Codex()
