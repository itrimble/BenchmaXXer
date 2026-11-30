"""Claude Code 2.1.332 (`claude`). Flags checked with `claude --help` on strix2, 2026-11-25.

Non-interactive: `claude -p` reads the prompt from stdin, `--output-format stream-json --verbose` prints one JSON
event per line (assistant turns with per-call `usage`, a final `result` event with cumulative `usage`),
`--dangerously-skip-permissions` approves every tool call (the help text recommends it "only for sandboxes with no
internet access": the container has no network except the egress gate), `--no-session-persistence` keeps no session.
Model: `--model <alias or full id>` (e.g. opus, sonnet, fable, claude-opus-5-5).
Login: ~/.claude/.credentials.json (subscription OAuth) only, copied into CLAUDE_CONFIG_DIR on a tmpfs.
Not tested with a real model (no quota spent). Known risk, untested: if the access token expires mid-run, Claude
Code refreshes it inside the container; with refresh-token rotation that could invalidate the host's copy, which is
never written back. Keep runs well inside the token's lifetime or log in again on the host afterwards.
Local models: not supported here (Claude Code needs an Anthropic-compatible endpoint).
"""
from runner.harnesses import HOME, Harness, find_text, load


class Claude(Harness):
    name = "claude"
    cli = "claude"
    version_cmd = ["claude", "--version"]
    prompt_on_stdin = True
    credentials = [(".claude/.credentials.json", f"{HOME}/.claude/.credentials.json")]
    config_dirs = [f"{HOME}/.claude"]
    hosts = ["api.anthropic.com", "console.anthropic.com", "platform.claude.com", "claude.ai"]
    token_source = "stream-json usage (per assistant message; final result event is cumulative)"

    def env(self, ctx):
        return {"CLAUDE_CONFIG_DIR": f"{HOME}/.claude", "DISABLE_AUTOUPDATER": "1",
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_TELEMETRY": "1",
                "DISABLE_ERROR_REPORTING": "1"}

    def command(self, ctx):
        return ["claude", "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
                "--dangerously-skip-permissions", "--no-session-persistence", "--model", ctx["model"]]

    def parse(self, line, usage):
        obj = load(line)
        if obj is None:
            return line.strip() or None
        kind = obj.get("type")
        if kind == "stream_event":
            return None
        if kind == "assistant":
            msg = obj.get("message") or {}
            u = msg.get("usage") or {}
            per = usage.setdefault("per_message", {})
            per[msg.get("id") or len(per)] = (
                sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")),
                int(u.get("output_tokens") or 0))
            if not usage.get("final"):
                usage["in"] = sum(v[0] for v in per.values())
                usage["out"] = sum(v[1] for v in per.values())
            for block in reversed(msg.get("content") or []):
                if block.get("type") == "tool_use":
                    arg = (block.get("input") or {})
                    detail = arg.get("command") or arg.get("file_path") or arg.get("pattern") or ""
                    return f"{block.get('name')}: {detail}".strip()
                if block.get("type") == "text" and block.get("text", "").strip():
                    return block["text"].strip().splitlines()[0]
            return None
        if kind == "result":
            u = obj.get("usage") or {}
            usage["in"] = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            usage["out"] = int(u.get("output_tokens") or 0)
            usage["final"] = True
            if obj.get("total_cost_usd") is not None:
                usage["cost_usd"] = obj["total_cost_usd"]
            return f"result: {obj.get('subtype', '')} turns={obj.get('num_turns')}"
        text = find_text(obj)
        return text.splitlines()[0] if text else None


ADAPTER = Claude()
