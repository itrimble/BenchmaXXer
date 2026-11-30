"""OpenCode 2.4.1 (`opencode`). Flags checked with `opencode --help`, `opencode run --help` and `opencode auth
{export,import} --help` on strix2, 2026-11-25.

Non-interactive: `opencode run --standalone --auto --format json -m <provider/model> <message>`: `--standalone` runs
a private server instead of the shared background service, `--auto` approves every permission not explicitly
denied, `--format json` prints JSON events. The message is the whole prompt as one argument (run has no stdin
mode in its help). Working directory: /work (run has no directory flag; the container starts there).
Models:
- Z.ai Coding Plan: `-m zai-coding-plan/<model>` (e.g. zai-coding-plan/glm-5.1). OpenCode 2.x keeps logins in its
  SQLite database (~/.local/share/opencode/opencode.db, table `credential`), not in a file, so the runner does not
  mount it. Instead it runs `opencode auth export zai-coding-plan` on the host and pipes the output straight into
  `opencode auth import` inside the container (data dir on a tmpfs). Only that one integration crosses; it never
  touches disk outside the container's tmpfs. UNTESTED end to end (no quota spent): import into an empty data dir.
- Local llama-server: "local/<preset>" writes a per-run opencode.json (XDG_CONFIG_HOME on a tmpfs) with one
  OpenAI-compatible provider `bench-local` at the forward 127.0.0.1:18081/v1, in the same `providers` format the
  host's own config uses, and runs `-m bench-local/<preset>`.
Search runs (ctx["search"], runner/search.py): the per-run opencode.json also gets
  "mcp": {"servers": {"websearch": {"type": "local", "command": ["python3", <server>, "--mode", "gated", "--socket",
  <socket>], "codemode": false}}}   (V2 format: servers under mcp.servers; `opencode mcp add` 2.3.2 writes the same)
  "websearch": false and a permissions rule denying "webfetch": OpenCode's own web tools are off, so every model gets
  the same two tools (websearch_web_search, websearch_web_fetch). codemode false lists them as direct tools instead of
  through the JavaScript `execute` sandbox, which local models handle worse. Format per opencode.ai/docs/mcp-servers,
  /docs/tools, /docs/permissions and /docs/websearch (read 2026-11-25); checked with `opencode debug config` 2.3.2 on
  the Mac, not yet with 2.4.1 on the hosts.
"""
import json

from runner.harnesses import HOME, Harness

ZAI = "zai-coding-plan"


def output_limit(local):
    """32,768 reply tokens, except StrixFold: it refuses (400) an explicit max_tokens over the room its window has left
    after the prompt, so a long agent conversation would start failing; strixfold.OUTPUT_LIMIT says why its value."""
    import strixfold  # repo root is on sys.path (runner/hostexec)
    return strixfold.OUTPUT_LIMIT if strixfold.is_strixfold(local or {}) else 32768


class OpenCode(Harness):
    name = "opencode"
    cli = "opencode"
    version_cmd = ["opencode", "--version"]
    supports_local = True
    supports_search = True
    # ~/.cache/opencode is NOT hidden: the image ships a bin/ folder there (helpers OpenCode would otherwise download)
    config_dirs = [f"{HOME}/.config/opencode", f"{HOME}/.local/share/opencode", f"{HOME}/.local/state/opencode"]
    hosts = ["api.z.ai", "open.bigmodel.cn"]

    def check(self, ctx):
        super().check(ctx)
        if not ctx.get("local") and not ctx["model"].startswith(ZAI + "/"):
            raise ValueError(f"opencode: provider models must be {ZAI}/<model> (only the Z.ai login is wired)")

    def cred_export_cmd(self, ctx):
        """Host command printing only the Z.ai credential (None for a local model)."""
        return None if ctx.get("local") else f"opencode auth export --standalone {ZAI}"

    def cred_import_argv(self, ctx):
        return None if ctx.get("local") else ["opencode", "auth", "import", "--standalone"]

    def env(self, ctx):
        return {"XDG_CONFIG_HOME": f"{HOME}/.config", "XDG_DATA_HOME": f"{HOME}/.local/share",
                "XDG_STATE_HOME": f"{HOME}/.local/state", "XDG_CACHE_HOME": f"{HOME}/.cache"}

    def installs(self, ctx):
        return [("opencode.json", f"{HOME}/.config/opencode/opencode.json")]

    def files(self, ctx):
        cfg = {"$schema": "https://opencode.ai/config.json", "snapshots": False}
        if ctx.get("local"):
            preset = ctx["local"]["preset"]
            cfg["model"] = f"bench-local/{preset}"
            cfg["providers"] = {"bench-local": {
                "name": "Benchmark llama-server",
                "package": "@opencode/ai/providers/openai-compatible",
                "settings": {"baseURL": ctx["base_url"], "apiKey": "none", "headerTimeout": 600000,
                             "chunkTimeout": 900000},
                "models": {preset: {"modelID": preset, "name": preset,
                                    "capabilities": {"tools": True, "input": ["text"], "output": ["text"]},
                                    "limit": {"context": int(ctx["local"].get("ctx") or 65536), "output": output_limit(ctx["local"])}}}}}
        else:
            cfg["model"] = ctx["model"]
        search = ctx.get("search")
        if search:
            cfg["mcp"] = {"servers": {"websearch": {
                "type": "local", "codemode": False,
                "command": ["python3", search["server"], "--mode", "gated", "--socket", search["socket"]]}}}
            cfg["websearch"] = False
            cfg["permissions"] = [{"action": "webfetch", "resource": "*", "effect": "deny"},
                                  {"action": "websearch", "resource": "*", "effect": "deny"}]
        return {"opencode.json": json.dumps(cfg, indent=2) + "\n"}

    def command(self, ctx):
        model = f"bench-local/{ctx['local']['preset']}" if ctx.get("local") else ctx["model"]
        return ["opencode", "run", "--standalone", "--auto", "--thinking", "--format", "json", "--title", f"bench {ctx['run_id']}",
                "-m", model, "{PROMPT_TEXT}"]


ADAPTER = OpenCode()
