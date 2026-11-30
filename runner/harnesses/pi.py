"""pi 1.6.1 (`pi`, @earendil-works/pi-coding-agent; mise backend aqua:earendil-works/pi). Flags checked with
`pi --version` and `pi --help` on strix2, 2026-11-25; config formats from the docs shipped with that install
(~/.local/share/mise/installs/pi/1.6.1/pi/docs: cli.md, json.md, message-types.md, models.md,
models-configuration.md, settings.md, compaction.md, security.md, configuration.md, environment-variables.md).

Why pi: a system prompt of under ~1K tokens (OpenCode's overhead measured ~9K), which matters for small local
models; Thinking Machines reported Inkling 2 Mini on Terminal Bench v2.1 in pi v0.83.0 (this runner uses 1.6.1).

Non-interactive: `pi --mode json ... -- <prompt>`: json mode "runs the supplied prompts, writes JSONL events to
stdout, then exits" (cli.md). The prompt is one argument after `--` (cli.md: `--` lets a prompt begin with `-`).
Approvals: pi has none to switch off ("it does not ask for approval before every tool call", security.md); print,
JSON and RPC modes never show the project-trust prompt, and `--no-approve` ignores trust-gated project files
(.pi/settings.json, .pi/extensions, ...) the candidate might create in /work before a resumed segment.
Other flags: `--no-session` (in-memory session, nothing persisted), `--offline` (no startup network: model catalog
refresh, version check), `--no-extensions` (no built-in MCP, llama.cpp router, codemode or tool_search extensions;
the default tools read, bash, edit, write are built-in tools and stay on), `--no-skills`, `--no-prompt-templates`,
`--provider bench-local --model <preset>` (explicit provider: the runner also exports OPENAI_API_KEY=none, which
would make pi's built-in openai provider look logged in to a fuzzy --model match).
Output: runs under runner/harnesses/pi_events.py, which drops the per-token message_update delta records (see its
docstring) and passes every other record through to the transcript.

Local llama-server only ("local/<preset>"): config in PI_CODING_AGENT_DIR (~/.pi/agent, on a tmpfs):
- models.json: one provider `bench-local`, api "openai-completions", baseUrl the forward 127.0.0.1:18081/v1, a dummy
  apiKey (models.md: "The dummy key makes the model available to Pi"), one model with contextWindow = the running
  ctx of the preset and maxTokens = min(32768, ctx // 4), costs 0. reasoning stays false, so pi's thinking level
  is clamped to off; what pi then sends llama-server about thinking (if anything) was NOT checked, since the
  thinking format is auto-detected from the URL. Expected, unverified: the server's chat template decides.
- settings.json: compaction.reserveTokens = max(16384, maxTokens) so a full-length reply still fits when compaction
  starts (it starts when contextTokens > contextWindow - reserveTokens, compaction.md), keepRecentTokens =
  min(20000, ctx // 4); httpIdleTimeoutMs 900000 (default 300 s is short for a long local prefill; OpenCode gets
  900 s too); install telemetry, cache warming and project trust off.
Proxy: the runner's HTTP(S)_PROXY stays set (candidate commands that try the network are logged by the gate) and
NO_PROXY covers 127.0.0.1; pi honours NO_PROXY (CHANGELOG 1.6.x: "Fixed inherited NO_PROXY matching"). UNTESTED.
Provider models: not wired. pi reads provider keys from environment variables or its auth.json, and the hosts have
no pi login ("No models available" on strix2), so there is nothing to mount; the runner refuses them.
Exit status: JSON mode exits 0 even when the last model call failed (cli-integration.md); pi_events.py exits 4 then.
Tokens: usage of every assistant message_end (input + cacheRead + cacheWrite, output) summed, plus compaction calls.
UNTESTED against a real run: the model call through the forward, llama-server usage in the stream, exit codes.
"""
import json
from pathlib import Path

from runner.harnesses import CTL, HOME, Harness, HarnessUnsupported, load

PROVIDER = "bench-local"
AGENT_DIR = f"{HOME}/.pi/agent"
IDLE_TIMEOUT_MS = 900000


def limits(ctx_tokens):
    """(maxTokens, reserveTokens, keepRecentTokens) for a context window."""
    ctx_tokens = int(ctx_tokens or 65536)
    max_tokens = min(32768, ctx_tokens // 4)
    return max_tokens, max(16384, max_tokens), min(20000, ctx_tokens // 4)


def first_line(text):
    text = (text or "").strip()
    return text.splitlines()[0] if text else None


class Pi(Harness):
    name = "pi"
    cli = "pi"
    version_cmd = ["pi", "--version"]
    supports_local = True
    supports_provider = False
    config_dirs = [f"{HOME}/.pi"]
    notes = "local llama-server models only"
    token_source = ("message_end usage per assistant message, summed, plus compaction usage (schema from pi "
                    "docs json.md/message-types.md, not checked against a real run)")

    def check(self, ctx):
        if not ctx.get("local"):
            raise HarnessUnsupported("pi runs only local llama-server models here (model local/<preset>); no "
                                     "provider login is wired or mounted for pi")
        super().check(ctx)

    def env(self, ctx):
        return {"PI_CODING_AGENT_DIR": AGENT_DIR, "PI_OFFLINE": "1", "PI_SKIP_VERSION_CHECK": "1",
                "PI_TELEMETRY": "0"}

    def installs(self, ctx):
        return [("pi-models.json", f"{AGENT_DIR}/models.json"), ("pi-settings.json", f"{AGENT_DIR}/settings.json")]

    def files(self, ctx):
        preset = ctx["local"]["preset"]
        window = int(ctx["local"].get("ctx") or 65536)
        max_tokens, reserve, keep = limits(window)
        models = {"providers": {PROVIDER: {
            "name": "Benchmark llama-server", "baseUrl": ctx["base_url"], "api": "openai-completions",
            "apiKey": "none",
            "models": [{"id": preset, "name": preset, "input": ["text"], "reasoning": False,
                        "contextWindow": window, "maxTokens": max_tokens,
                        "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0}}]}}}
        settings = {"defaultProvider": PROVIDER, "defaultModel": preset,
                    "compaction": {"enabled": True, "reserveTokens": reserve, "keepRecentTokens": keep},
                    "httpIdleTimeoutMs": IDLE_TIMEOUT_MS, "enableInstallTelemetry": False, "cacheWarming": "off",
                    "defaultProjectTrust": "never", "quietStartup": True}
        return {"pi-models.json": json.dumps(models, indent=2) + "\n",
                "pi-settings.json": json.dumps(settings, indent=2) + "\n",
                "pi_events.py": Path(__file__).with_name("pi_events.py").read_text()}

    def command(self, ctx):
        return ["python3", f"{CTL}/pi_events.py",
                "pi", "--mode", "json", "--no-session", "--no-approve", "--offline", "--no-extensions", "--no-skills",
                "--no-prompt-templates", "--provider", PROVIDER, "--model", ctx["local"]["preset"],
                "--", "{PROMPT_TEXT}"]

    def parse(self, line, usage):
        obj = load(line)
        if obj is None:
            return line.strip() or None
        kind = obj.get("type")
        if kind == "message_end":
            msg = obj.get("message") or {}
            if msg.get("role") != "assistant":
                return None  # the user message is the whole prompt
            self._count(msg.get("usage"), usage)
            if msg.get("stopReason") in ("error", "aborted"):
                return f"{msg['stopReason']}: {first_line(msg.get('errorMessage')) or ''}".strip()
            for block in reversed(msg.get("content") or []):
                if block.get("type") == "toolCall":
                    return f"{block.get('name')}: {self._detail(block.get('arguments'))}".strip()
                if block.get("type") == "text" and first_line(block.get("text")):
                    return first_line(block["text"])
            return None
        if kind == "tool_execution_start":
            return f"{obj.get('toolName')}: {self._detail(obj.get('args'))}".strip()
        if kind == "tool_execution_end":
            return f"{obj.get('toolName')} failed" if obj.get("isError") else None
        if kind == "message_update":
            event = obj.get("assistantMessageEvent") or {}
            return f"calling {event.get('toolName')}" if event.get("type") == "toolcall_start" else None
        if kind == "compaction_start":
            return f"compaction ({obj.get('reason')})"
        if kind == "compaction_end":
            self._count((obj.get("result") or {}).get("usage"), usage)
            return f"compaction failed: {first_line(obj.get('errorMessage')) or ''}" if not obj.get("result") else None
        if kind == "auto_retry_start":
            return f"retry {obj.get('attempt')}/{obj.get('maxAttempts')}: {first_line(obj.get('errorMessage')) or ''}"
        if kind == "agent_settled":
            return "settled" + (" (aborted)" if obj.get("aborted") else "")
        if kind == "bench_pi_filter":
            if obj.get("exit", obj.get("pi_exit")) == obj.get("pi_exit"):
                return f"pi exited {obj.get('pi_exit')}"
            return (f"pi exited {obj.get('pi_exit')} after a final {obj.get('last_stop_reason')} response; "
                    f"reporting exit {obj.get('exit')}")
        return None

    @staticmethod
    def _detail(args):
        args = args if isinstance(args, dict) else {}
        return str(args.get("command") or args.get("path") or args.get("file_path") or args.get("pattern") or "")

    @staticmethod
    def _count(u, usage):
        if not isinstance(u, dict):
            return
        num = lambda k: u.get(k) if isinstance(u.get(k), (int, float)) else 0  # noqa: E731
        usage["in"] = (usage.get("in") or 0) + int(num("input") + num("cacheRead") + num("cacheWrite"))
        usage["out"] = (usage.get("out") or 0) + int(num("output"))


ADAPTER = Pi()
