"""Harness adapters: one small module per agent CLI, all with the interface of `Harness` below.

An adapter only describes things; runner/run.py does the work. For one run it tells the runner:
- `command(ctx)`: the argv run inside the container, in /work, with the prompt at PROMPT (and on stdin when
  `prompt_on_stdin`). Tool use is auto-approved by the CLI's own flag: the container is the sandbox.
- `credentials`: the ONE login file or folder of this harness, as paths under the host user's home. Each is bind-
  mounted read-only at /run/bench-cred/<n> and copied by inner.sh into a tmpfs config folder in the container, so the
  CLI starts with a clean config (no host settings, skills, hooks, MCP servers) plus that login. Nothing is written
  back to the host, nothing goes into the image, runs/ or logs.
- `cred_export_cmd(ctx)`: for a CLI whose login lives in a database (OpenCode), a host command that prints only
  that one credential; the runner pipes it into the container's stdin and `cred_import_argv(ctx)` loads it there.
  It never touches disk outside the container's tmpfs.
- `provider_hosts(ctx)`: the host names the egress gate admits (TLS only) for a provider model; a local model gets
  none, only the forward to its llama-server port (see runner/egress.py).
- `env(ctx)`, `files(ctx)`, `installs(ctx)`: environment, non-secret config files for the run (written into the
  read-only /run/bench-runner folder) and where inner.py copies them before the CLI starts.
- In `command(ctx)`, the argument "{PROMPT_TEXT}" is replaced by the prompt text (for CLIs without a stdin mode).
- `parse(line, usage)`: turns one output line into a short display text and updates the token counters.

ctx keys: run_id, model, budget_s, local (None, or {"preset", "port", "ctx", "engine"} for model "local/<preset>"),
          base_url (http://127.0.0.1:18081/v1 inside the container when local), proxy (http://127.0.0.1:18080),
          search (None, or {"provider", "socket", "server", "max_searches", "max_fetches"} for a search run: the
          adapter registers `python3 <server> --mode gated --socket <socket>` as a local stdio MCP server named
          "websearch"; see runner/search.py). Only adapters with `supports_search` accept a search run. TODO: claude,
          codex, dsh, mcode, grok and antigravity are not wired yet (each needs its own MCP config format checked
          against its CLI version before it can be added).
"""
import importlib
import json

PROMPT = "/run/bench-runner/prompt.md"
CTL = "/run/bench-runner"
HOME = "/home/bench"
NAMES = ("claude", "codex", "opencode", "pi", "dsh", "mcode", "grok", "antigravity", "mock")


class HarnessUnsupported(ValueError):
    pass


class Harness:
    name = "base"
    cli = ""
    version_cmd = []
    prompt_on_stdin = False
    supports_local = False
    supports_provider = True
    supports_search = False   # True: files()/command() register the websearch MCP server when ctx["search"] is set
    credentials = []          # [(path under host home, container path)] for files or folders
    config_dirs = []          # container folders mounted as tmpfs (the CLI's config/state folders)
    hosts = []                # provider host names admitted by the egress gate (".suffix" allowed)
    noninteractive = True     # False: the CLI has no usable non-interactive mode (the runner refuses)
    notes = ""
    token_source = "parsed (unverified against a real run)"

    def check(self, ctx):
        if not self.noninteractive:
            raise HarnessUnsupported(f"{self.name}: no non-interactive mode ({self.notes})")
        if ctx.get("local") and not self.supports_local:
            raise HarnessUnsupported(f"{self.name} cannot use a local llama-server model in this runner")
        if not ctx.get("local") and not self.supports_provider:
            raise HarnessUnsupported(f"{self.name} only runs local models here")
        if ctx.get("search") and not self.supports_search:
            raise HarnessUnsupported(f"{self.name}: search runs are not wired for this harness yet (TODO: register "
                                     "tools/websearch_mcp.py as an MCP server in its config)")
        if ctx.get("search") and (self.credentials or self.cred_export_cmd(ctx)):
            # A login inside the container could leave through web_fetch URLs (the provider fetches any public host),
            # and those URLs land in network.log and the search cache. Search is for runs without a login.
            raise HarnessUnsupported(f"{self.name}: search runs are refused while a provider login is in the "
                                     "container (use a local/<preset> model)")

    def provider_hosts(self, ctx):
        return [] if ctx.get("local") else list(self.hosts)

    def env(self, ctx):
        return {}

    def files(self, ctx):
        return {}

    def installs(self, ctx):
        return []

    def cred_export_cmd(self, ctx):
        return None

    def cred_import_argv(self, ctx):
        return None

    def command(self, ctx):
        raise NotImplementedError

    def endpoint(self, ctx):
        if ctx.get("local"):
            return f"llama-server 127.0.0.1:{ctx['local']['port']} on {ctx.get('host')}"
        return ", ".join(self.hosts)

    def parse(self, line, usage):
        return generic_parse(line, usage)


def get(name):
    if name not in NAMES:
        raise ValueError(f"unknown harness {name!r}; choose one of {', '.join(NAMES)}")
    module = importlib.import_module(f"runner.harnesses.{name}")
    return module.ADAPTER


# ---- shared parsing helpers -------------------------------------------------------------------------------------

def load(line):
    line = line.strip()
    if not line.startswith("{"):
        return None
    try:
        obj = json.loads(line)
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


TEXT_KEYS = ("text", "content", "message", "delta", "command", "cmd", "summary", "name", "result")


def find_text(obj, depth=0):
    if depth > 5:
        return None
    if isinstance(obj, str):
        return obj.strip() or None
    if isinstance(obj, dict):
        for key in TEXT_KEYS:
            if key in obj:
                found = find_text(obj[key], depth + 1)
                if found:
                    return found
        for value in obj.values():
            if isinstance(value, (dict, list)):
                found = find_text(value, depth + 1)
                if found:
                    return found
    if isinstance(obj, list):
        for item in reversed(obj):
            found = find_text(item, depth + 1)
            if found:
                return found
    return None


IN_KEYS = ("input_tokens", "prompt_tokens", "input", "inputTokens", "promptTokens")
OUT_KEYS = ("output_tokens", "completion_tokens", "output", "outputTokens", "completionTokens")
CACHE_KEYS = ("cache_read_input_tokens", "cache_creation_input_tokens", "cacheRead", "cacheWrite", "cache_read",
              "cache_write", "cachedInputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")


def find_usage(obj, depth=0):
    """First dict under a 'usage' or 'tokens' key that has numeric input/output fields: (in, out) or None."""
    if depth > 6 or not isinstance(obj, (dict, list)):
        return None
    items = obj.items() if isinstance(obj, dict) else enumerate(obj)
    for key, value in items:
        if key in ("usage", "tokens", "token_usage", "tokenUsage") and isinstance(value, dict):
            tin = next((value[k] for k in IN_KEYS if isinstance(value.get(k), (int, float))), None)
            tout = next((value[k] for k in OUT_KEYS if isinstance(value.get(k), (int, float))), None)
            if tin is not None or tout is not None:
                cache = value.get("cache")
                extra = sum(value[k] for k in CACHE_KEYS if isinstance(value.get(k), (int, float)))
                if isinstance(cache, dict):
                    extra += sum(v for v in cache.values() if isinstance(v, (int, float)))
                return int((tin or 0) + extra), int(tout or 0)
        found = find_usage(value, depth + 1)
        if found:
            return found
    return None


FINAL_TYPES = ("result", "final", "done", "summary", "session.completed", "run.completed", "finish")


def generic_parse(line, usage):
    """Display text plus token counting for CLIs whose JSON event schema was not checked against a real run:
    usage on an event whose type looks final replaces the totals; other usage objects are summed per step."""
    obj = load(line)
    if obj is None:
        return line.strip() or None
    found = find_usage(obj)
    if found:
        kind = str(obj.get("type") or obj.get("event") or "").lower()
        if any(t == kind or kind.endswith(t) for t in FINAL_TYPES):
            usage["in"], usage["out"] = found
            usage["final"] = True
        elif not usage.get("final"):
            usage["in"] = (usage.get("in") or 0) + found[0]
            usage["out"] = (usage.get("out") or 0) + found[1]
    text = find_text(obj)
    return text.splitlines()[0] if text else None
