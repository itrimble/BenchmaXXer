"""The `lab` provider entry for each coding CLI, added beside the CLI's own providers (used by lab-agents.py configs).

Every entry points at the lab router, http://127.0.0.1:18150/v1, which speaks OpenAI Chat Completions with streaming
and tool calls and routes by model name. Each `add(text, machine)` takes the config file's current text and returns
it with the `lab` entry added or replaced; nothing else in the file changes meaning. It raises ValueError when the file
cannot be parsed, and the caller then leaves that file alone.
"""
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

ROUTER = "http://127.0.0.1:18150/v1"
PRESETS = Path.home() / "projects" / "bosgame" / "guide" / "models" / "presets.tsv"
# (served model id, display name, preset for the context size, output limit)
MODELS = [
    ("halogen-qwen3.8-flash-next", "Halogen Qwen3.8 Flash-Next (lab default)", "halogen-qwen3.8-flash-next", 32768),
    ("glm-flash-fast", "GLM-5.3 Flash (llama.cpp)", "glm-flash-fast", 32768),
    ("libstrix-inkling2-mini", "Inkling 2 Mini (libstrix)", "libstrix-inkling2-mini", 32768),
    ("qwen27b-q8", "Qwen3.8 27B Q8 (llama.cpp)", "qwen27b-q8", 32768),
    ("dsv41", "DeepSeek V4.1 Flash (StrixFold, both boxes)", "strixfold-deepseek-v4.1-flash", 24576),
]
DEFAULT = MODELS[0][0]
# MCP servers that act on accounts (trades, payments, DNS). Lab sessions run local models, which are easier to steer
# with instructions planted in a page or file, so the -lab commands and the Codex lab profile switch these off.
ACCOUNT_MCP = ("robinhood", "stripe", "namecheap", "cloudflare")
TIMEOUT_MS = {"header": 600000, "chunk": 900000}   # the harness's values: a long agent turn thinks for minutes


def contexts():
    """{preset: context} from presets.tsv, with the values measured on 28 Nov when the file is not on this machine."""
    ctx = {"halogen-qwen3.8-flash-next": 262144, "glm-flash-fast": 131072, "libstrix-inkling2-mini": 131072,
           "qwen27b-q8": 131072, "strixfold-deepseek-v4.1-flash": 63488}
    try:
        for line in PRESETS.read_text().splitlines():
            cols = line.split("\t")
            if len(cols) > 3 and not line.startswith("#") and cols[3].isdigit():
                ctx[cols[0]] = int(cols[3])
    except OSError:
        pass
    return ctx


def _json(text):
    try:
        return json.loads(text) if text.strip() else {}
    except ValueError as error:
        raise ValueError(f"not plain JSON ({error.msg} at line {error.lineno}); add the lab provider by hand") from None


def opencode(text, machine):
    cfg = _json(text)
    ctx = contexts()
    providers = cfg.setdefault("providers", {})
    providers["lab"] = {
        "name": "Strix lab (lab-router)",
        "package": "@opencode/ai/providers/openai-compatible",
        "settings": {"baseURL": ROUTER, "apiKey": "lab", "headerTimeout": TIMEOUT_MS["header"],
                     "chunkTimeout": TIMEOUT_MS["chunk"]},
        "models": {mid: {"modelID": mid, "name": name,
                         "capabilities": {"tools": True, "input": ["text"], "output": ["text"]},
                         "limit": {"context": ctx.get(preset, 65536), "output": out}}
                   for mid, name, preset, out in MODELS},
    }
    new = json.dumps(cfg, indent=2) + "\n"
    return text if text.strip() and _json(text) == cfg else new   # already current: keep the file byte for byte


MARK_START = "# >>> lab provider (scripts/lab-agents.py configs; edit there, not here)"
MARK_END = "# <<< lab provider"


def _marks(tag):
    return ((MARK_START, MARK_END) if tag == "provider" else
            (f"# >>> lab {tag} (scripts/lab-agents.py; edit there, not here)", f"# <<< lab {tag}"))


def _marked(text, body, tag="provider"):
    """text with the marked block replaced by body, or body appended. Used for TOML and YAML files."""
    start, end = _marks(tag)
    blk = f"{start}\n{body.rstrip()}\n{end}\n"
    if start in text and end in text:
        head, rest = text.split(start, 1)
        return head + blk + rest.split(end, 1)[1].lstrip("\n")
    return text + ("" if not text or text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")) + blk


def _without_mark(text, tag="provider"):
    start, end = _marks(tag)
    if start in text and end in text:
        head, rest = text.split(start, 1)
        return head + rest.split(end, 1)[1]
    return text


def codex(text, machine, base=""):
    """A profile file of its own (codex -p lab, or codex-lab, layers it on config.toml): the main config is never
    touched. Codex 0.172 speaks only the Responses API; every engine behind the router serves /v1/responses.
    The profile also turns telemetry off and switches off the account-acting MCP servers the base config defines
    (a profile entry for a server the base lacks makes Codex refuse the whole profile)."""
    import tomllib
    try:
        defined = set((tomllib.loads(base).get("mcp_servers") or {})) if base.strip() else set()
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"config.toml does not parse ({error})") from None
    off = "".join(f"\n[mcp_servers.{n}]\nenabled = false\n" for n in ACCOUNT_MCP if n in defined)
    return (f"# Codex profile for the Strix lab: codex -p lab (scripts/lab-agents.py configs writes this file)\n"
            f'model_provider = "lab"\nmodel = "{DEFAULT}"\ncheck_for_update_on_startup = false\n\n'
            f'[model_providers.lab]\nname = "Strix lab (lab-router)"\nbase_url = "{ROUTER}"\nwire_api = "responses"\n'
            f'request_max_retries = 1\nstream_idle_timeout_ms = {TIMEOUT_MS["chunk"]}\n\n'
            f'[analytics]\nenabled = false\n\n[feedback]\nenabled = false\n\n'
            f'[otel]\nexporter = "none"\ntrace_exporter = "none"\nmetrics_exporter = "none"\n\n'
            # ChatGPT app connectors (Vercel, Resend, Finances, GitHub, Spaces...): 19 tools, 1.27 MB of the request on
            # 28 Nov, which put Codex's prompt at 322,604 tokens, over Halogen's 262,144; and they act on accounts.
            # plugins add more tools (computer history, screen control, MCP search) to every prompt
            f'[features]\napps = false\nplugins = false\n' + off)


def grok_key(mid):
    """grok -m lab-halogen: a catalog key without dots (a dot in a TOML table name nests tables)."""
    return "lab-" + mid.split("-")[0]


def grok(text, machine):
    import tomllib
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"config.toml does not parse ({error})") from None
    ctx = contexts()
    body = "\n".join(f'[model.{grok_key(mid)}]\nmodel = "{mid}"\nname = "{name}"\nbase_url = "{ROUTER}"\n'
                     f'api_backend = "chat_completions"\napi_key = "lab"\ncontext_window = {ctx.get(preset, 65536)}\n'
                     for mid, name, preset, _out in MODELS)
    new = _marked(text, body)
    tomllib.loads(new)   # still valid TOML, or nothing is written
    if any(f"[model.{grok_key(m[0])}]" in _without_mark(text) for m in MODELS):
        raise ValueError("a [model.lab-*] table already exists outside the marked block")
    return new


def hermes(text, machine):
    """The `lab` named provider, plus a model: section when Hermes has none. Without a default model Hermes 0.23 stops
    every non-interactive run at its first-run setup message, whatever -m or --provider says (tested 28 Nov)."""
    if any(line.startswith(("providers:", "custom_providers:")) for line in _without_mark(text).splitlines()):
        raise ValueError("config.yaml already has a providers: section; add `lab` to it by hand")
    has_model = any(line.startswith("model:") for line in _without_mark(text).splitlines())
    ctx = contexts()
    models = "".join(f"      {mid}:\n        context_length: {ctx.get(preset, 65536)}\n" for mid, _n, preset, _o in MODELS)
    default = "" if has_model else f"model:\n  provider: custom\n  base_url: {ROUTER}\n  default: {DEFAULT}\n"
    return _marked(text, default + f"providers:\n  lab:\n    name: Strix lab (lab-router)\n    api: {ROUTER}\n"
                                   f"    transport: chat_completions\n    default_model: {DEFAULT}\n    models:\n{models}")


def pi(text, machine):
    cfg = _json(text)
    ctx = contexts()
    cfg.setdefault("providers", {})["lab"] = {
        "baseUrl": ROUTER, "api": "openai-completions", "apiKey": "lab",
        "models": [{"id": mid, "name": name, "contextWindow": ctx.get(preset, 65536), "maxTokens": out}
                   for mid, name, preset, out in MODELS]}
    return text if text.strip() and _json(text) == cfg else json.dumps(cfg, indent=2) + "\n"


def qwen(text, machine):
    cfg = _json(text)
    cfg.setdefault("providerProtocol", {})["lab"] = "openai"
    cfg.setdefault("modelProviders", {})["lab"] = [
        {"id": mid, "name": name, "baseUrl": ROUTER, "envKey": "LAB_API_KEY", "wireApi": "chat-completions"}
        for mid, name, _p, _o in MODELS]
    cfg.setdefault("env", {})["LAB_API_KEY"] = "lab"   # the router takes any key; qwen reads it from the environment
    return text if text.strip() and _json(text) == cfg else json.dumps(cfg, indent=2) + "\n"


@dataclass
class Cli:
    name: str
    path: str          # relative to $HOME
    add: Callable
    proc: str = ""     # a CLI that rewrites its own config: skip the file while this process runs
    base: str = ""     # another file the adder reads (Codex: the main config, to see which servers exist)


CLIS = [   # the folder must exist on a machine (the CLI is installed and has run once) before a file is written there
    Cli("opencode", ".config/opencode/opencode.json", opencode),
    Cli("codex", ".codex/lab.config.toml", codex, base=".codex/config.toml"),
    Cli("grok", ".grok/config.toml", grok, proc="grok"),
    Cli("hermes", ".hermes/config.yaml", hermes, proc="hermes"),
    Cli("pi", ".pi/agent/models.json", pi),
    Cli("qwen", ".qwen/settings.json", qwen),
]


# Launchers for CLIs configured only through the environment. They change nothing for the plain `claude`
# command and are written to ~/.local/bin only where that CLI is installed.
QUIET = "DISABLE_TELEMETRY=1 DISABLE_ERROR_REPORTING=1"   # read by Claude Code and Grok

# Every launcher asks this helper, at start-up, which servers in that CLI's config act on accounts: by keyword, not
# by exact name, so "stripe-live" counts too. It reads the config as it is now, not as it was when the launcher was
# written. A config it cannot read, or a matching name it cannot pass safely, makes it exit 2 and the launcher stop.
# The MCP servers a Codex lab session keeps; every other one is switched off at start-up. Each server's tool list goes
# into every prompt: on the Mac on 28 Nov, cua and cua-driver (screen control) and firecrawl were 370 KB of tools and
# put Codex's prompt at 212,436 tokens before the first word. Account keywords are never kept.
LAB_MCP_KEEP = ("filesystem", "fetch", "brave-search", "codebase-memory", "shared-brain")
ACCOUNT_KEYWORDS = ("robinhood", "stripe", "namecheap", "cloudflare", "godaddy", "porkbun", "route53", "paypal",
                    "coinbase", "plaid", "alpaca", "schwab", "fidelity", "etrade", "kraken", "binance", "venmo")
HELPER = """#!/usr/bin/env python3
# lab-account-mcp CLI [--enabled] [--claude-settings]: the MCP servers in CLI's configs (user and project, as they are
# now) whose names mention an account service, one per line. For grok, claude and qwen the fixed names are always
# included too (denying an unknown name is harmless there); codex gets only names it defines (an unknown one makes
# Codex refuse its config). --enabled: only those not switched off. --claude-settings: a Claude Code settings JSON
# denying them. Exit 2 when any config it should read cannot be parsed or a name is not plain: the launcher stops.
# Written by scripts/lab-agents.py; used by the *-lab launchers.
import json, os, re, sys, tomllib
KEYS = __KEYS__
FIXED = __FIXED__
KEEP = __KEEP__
H = os.path.expanduser("~")
CWD = os.getcwd()

def load(path, kind):
    if not os.path.exists(path):
        return None
    text = open(path, encoding="utf-8").read()
    if kind == "toml":
        return tomllib.loads(text)
    if kind == "jsonc":   # comments and trailing commas, outside strings
        text = re.sub(r'"(?:\\\\.|[^"\\\\])*"|//[^\\n]*|/\\*.*?\\*/', lambda m: m.group(0) if m.group(0).startswith('"') else "", text, flags=re.S)
        text = re.sub(r",(\\s*[}\\]])", r"\\1", text)
    if kind in ("json", "jsonc"):
        return json.loads(text)
    import yaml   # PyYAML; missing means exit 2 below, not a guess
    return yaml.safe_load(text) or {}

def project_paths(*rels):
    # rel paths in each folder from the home folder (or /) down to the working folder: lowest precedence first
    chain, d = [], CWD
    while True:
        chain.append(d)
        if d in (H, os.path.dirname(d)):
            break
        d = os.path.dirname(d)
    return [os.path.join(d, r) for d in reversed(chain) for r in rels]

def merge(layers, pick, lists=None):
    # layers: parsed configs, lowest precedence first. Each server's settings are merged key by key, so a later
    # layer's enabled: true undoes an earlier enabled: false. A list of switched-off names (Grok's
    # disabled_mcp_servers, Qwen's mcp.excluded) comes from the highest layer that sets it.
    servers, off_list = {}, []
    for cfg in layers:
        if not isinstance(cfg, dict):
            raise ValueError("a config file is not a mapping")
        found = pick(cfg) or {}
        if not isinstance(found, dict):
            raise ValueError("an MCP section is not a mapping")
        for name, v in found.items():
            old = servers.get(name)
            servers[name] = {**old, **v} if isinstance(v, dict) and isinstance(old, dict) else v
        if lists:
            got = lists(cfg)
            if got is not None:
                off_list = list(got)
    return servers, set(off_list) | set(flag_off(servers))

def files(paths, kind):
    return [c for c in (load(p, kind) for p in paths) if c is not None]

def flag_off(found, key="enabled"):
    return [n for n, v in found.items() if isinstance(v, dict) and (v.get(key) is False or v.get("disabled") is True)]

cli, flags = sys.argv[1], set(sys.argv[2:])
try:
    if cli == "codex":
        servers, off = merge(files([H + "/.codex/config.toml"] + project_paths(".codex/config.toml"), "toml"),
                             lambda c: c.get("mcp_servers"))
    elif cli == "grok":
        servers, off = merge(files([H + "/.grok/config.toml"] + project_paths(".grok/config.toml"), "toml"),
                             lambda c: c.get("mcp_servers"), lambda c: c.get("disabled_mcp_servers"))
    elif cli == "claude":
        def claude_pick(c):
            found = dict(c.get("mcpServers") or {})
            for proj in (c.get("projects") or {}).values():   # per-project servers, every project
                if isinstance(proj, dict):
                    found.update(proj.get("mcpServers") or {})
            return found
        servers, off = merge(files([H + "/.claude.json"] + project_paths(".mcp.json"), "json"), claude_pick)
    elif cli == "qwen":
        servers, off = merge(files([H + "/.qwen/settings.json"] + project_paths(".qwen/settings.json"), "json"),
                             lambda c: c.get("mcpServers"), lambda c: (c.get("mcp") or {}).get("excluded"))
    elif cli == "opencode":
        # opencode itself says which files it loaded, in order (global, OPENCODE_CONFIG/_DIR, project), so the two
        # cannot disagree; inline OPENCODE_CONFIG_CONTENT is not listed there and is applied last here.
        import subprocess
        r = subprocess.run(["opencode", "debug", "config"], capture_output=True, text=True, timeout=90,
                           stdin=subprocess.DEVNULL)
        sources = json.loads(r.stdout[r.stdout.index("["):]) if "[" in r.stdout else None
        if r.returncode or not isinstance(sources, list):
            raise ValueError(f"opencode debug config failed (exit {r.returncode})")
        layers = []
        for x in sources:   # every source that carries settings is a layer, whatever opencode calls it
            info = x.get("info") if isinstance(x, dict) else None
            if not isinstance(x, dict) or (info is not None and not isinstance(info, dict)):
                raise ValueError(f"opencode debug config: a source this helper cannot read: {str(x)[:80]}")
            layers.append(info or {})
        if os.environ.get("OPENCODE_CONFIG_CONTENT"):
            layers.append(json.loads(os.environ["OPENCODE_CONFIG_CONTENT"]))
        def oc_pick(c):
            mcp = c.get("mcp") or {}
            return mcp.get("servers") if isinstance(mcp.get("servers"), dict) else mcp
        servers, off = merge(layers, oc_pick)
    elif cli == "hermes":
        servers, off = merge(files([H + "/.hermes/config.yaml"], "yaml"), lambda c: c.get("mcp_servers"))
    else:
        sys.exit(f"lab-account-mcp: unknown CLI {cli}")
except (ValueError, OSError, ImportError, tomllib.TOMLDecodeError, Exception) as error:
    print(f"lab-account-mcp: cannot read the {cli} config ({type(error).__name__}: {error})", file=sys.stderr)
    sys.exit(2)
if "--lab-disable" in flags:   # every server except the lab allowlist (LAB_MCP_KEEP=a,b overrides it)
    keep = set(filter(None, os.environ.get("LAB_MCP_KEEP", ",".join(KEEP)).split(",")))
    names = [n for n in servers if n not in keep or any(k in n.lower() for k in KEYS)]
else:
    names = [n for n in servers if any(k in n.lower() for k in KEYS) and not ("--enabled" in flags and n in off)]
bad = [n for n in names if not re.fullmatch(r"[A-Za-z0-9_-]+", n)]
if bad:
    print(f"lab-account-mcp: cannot safely pass server name(s) {bad}", file=sys.stderr)
    sys.exit(2)
if cli in ("grok", "claude", "qwen") and "--enabled" not in flags:
    names += [n for n in FIXED if n not in names]
if "--claude-settings" in flags:
    print(json.dumps({"permissions": {"deny": [f"mcp__{n}" for n in names]}}, separators=(",", ":")))
else:
    print("\\n".join(names))
""".replace("__KEYS__", repr(ACCOUNT_KEYWORDS)).replace("__FIXED__", repr(ACCOUNT_MCP)).replace("__KEEP__", repr(LAB_MCP_KEEP))

_STOP = 'echo "$0: cannot work out which MCP servers act on accounts; not starting" >&2; exit 2'
WRAPPERS = {
    "claude-lab": ("claude", f"""#!/bin/sh
# Claude Code against the Strix lab (Anthropic Messages through lab-router on 127.0.0.1:18150). Plain `claude`
# keeps your Anthropic login and tools. Here: account-acting MCP servers denied (found at start-up by
# lab-account-mcp), claude.ai connectors off (the lab token replaces the login), telemetry and updates off.
# Pick a model: LAB_MODEL=glm-flash-fast claude-lab. Written by scripts/lab-agents.py.
deny=$(lab-account-mcp claude --claude-settings) || {{ {_STOP}; }}
m="${{LAB_MODEL:-{DEFAULT}}}"
export ANTHROPIC_BASE_URL=http://127.0.0.1:18150 ANTHROPIC_AUTH_TOKEN=lab ANTHROPIC_MODEL="$m"
export ANTHROPIC_DEFAULT_OPUS_MODEL="$m" ANTHROPIC_DEFAULT_SONNET_MODEL="$m" ANTHROPIC_DEFAULT_HAIKU_MODEL="$m"
export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 {QUIET} DISABLE_AUTOUPDATER=1
exec claude --settings "$deny" "$@"
"""),
    "codex-lab": ("codex", f"""#!/bin/sh
# Codex against the Strix lab: the lab profile (~/.codex/lab.config.toml: router, telemetry off, ChatGPT app
# connectors and plugins off), plus every MCP server in config.toml outside a short allowlist switched off.
# Pick a model: LAB_MODEL=glm-flash-fast codex-lab. Written by scripts/lab-agents.py.
# Lab sessions keep only a short list of MCP servers (LAB_MCP_KEEP=a,b to change it for one session): every tool
# list goes into every prompt, and a local model has a smaller window. Account-acting servers are never kept.
names=$(lab-account-mcp codex --lab-disable) || {{ {_STOP}; }}
off=""; for n in $names; do off="$off -c mcp_servers.$n.enabled=false"; done
if [ -n "$LAB_MODEL" ]; then exec codex -p lab $off -m "$LAB_MODEL" "$@"; fi
exec codex -p lab $off "$@"
"""),
    "grok-lab": ("grok", f"""#!/bin/sh
# Grok against the Strix lab: a lab model, account-acting MCP tools denied (lab-account-mcp), telemetry, error
# reports and updates off. Pick a model: LAB_MODEL=lab-glm grok-lab (lab-halogen, lab-glm, lab-libstrix,
# lab-qwen27b, lab-dsv41). Written by scripts/lab-agents.py.
names=$(lab-account-mcp grok) || {{ {_STOP}; }}
deny=""; for n in $names; do deny="$deny --deny mcp__$n"; done
export {QUIET} GROK_TELEMETRY_ENABLED=false GROK_TELEMETRY_MIXPANEL_ENABLED=false GROK_TELEMETRY_TRACE_UPLOAD=false
export GROK_FEEDBACK_ENABLED=false GROK_DISABLE_AUTOUPDATER=1
exec grok -m "${{LAB_MODEL:-lab-halogen}}" $deny "$@"
"""),
    "qwen-lab": ("qwen", f"""#!/bin/sh
# Qwen Code against the Strix lab: a lab model, account-acting MCP servers off (lab-account-mcp), usage statistics
# and telemetry off. Pick a model: LAB_MODEL=glm-flash-fast qwen-lab. Written by scripts/lab-agents.py.
names=$(lab-account-mcp qwen) || {{ {_STOP}; }}
off=""; for n in $names; do off="$off --disable-mcp-server=$n"; done
export QWEN_USAGE_STATISTICS_ENABLED=false QWEN_TELEMETRY_ENABLED=false
# your arguments first: --disable-mcp-server takes a list and would swallow a prompt that came after it
exec qwen "$@" --auth-type openai -m "${{LAB_MODEL:-{DEFAULT}}}" $off
"""),
    "pi-lab": ("pi", f"""#!/bin/sh
# pi against the Strix lab: a lab model; no version check or catalog refresh (pi's analytics are off by default;
# pi has no MCP servers). Pick a model: LAB_MODEL=glm-flash-fast pi-lab. Written by scripts/lab-agents.py.
export PI_OFFLINE=1 PI_SKIP_VERSION_CHECK=1
exec pi --model "lab/${{LAB_MODEL:-{DEFAULT}}}" "$@"
"""),
    "hermes-lab": ("hermes", f"""#!/bin/sh
# Hermes against the Strix lab. Hermes cannot switch an MCP server off for one session, so this refuses to start
# while an account-acting server is enabled in ~/.hermes/config.yaml (hermes mcp disable NAME switches it off).
# Pick a model: LAB_MODEL=glm-flash-fast hermes-lab. Written by scripts/lab-agents.py.
names=$(lab-account-mcp hermes --enabled) || {{ {_STOP}; }}
if [ -n "$names" ]; then echo "hermes-lab: account-acting MCP server(s) enabled: $names; run hermes mcp disable on each first" >&2; exit 3; fi
exec hermes chat -m "custom:lab:${{LAB_MODEL:-{DEFAULT}}}" "$@"
"""),
    "opencode-lab": ("opencode", f"""#!/bin/sh
# opencode against the Strix lab. opencode cannot switch an MCP server off for one session, so this refuses to
# start while an account-acting server is enabled in opencode.json; update checks off. `opencode-lab run ...` uses
# the lab model (LAB_MODEL=glm-flash-fast to change it); in the full-screen app pick lab/<model> from /models.
# Written by scripts/lab-agents.py.
names=$(lab-account-mcp opencode --enabled) || {{ {_STOP}; }}
if [ -n "$names" ]; then echo "opencode-lab: account-acting MCP server(s) enabled: $names; disable them in opencode.json first" >&2; exit 3; fi
export OPENCODE_DISABLE_AUTOUPDATE=1
if [ "$1" = run ]; then shift; exec opencode run -m "lab/${{LAB_MODEL:-{DEFAULT}}}" "$@"; fi
exec opencode "$@"
"""),
}


# MCP servers that only run on macOS (AppleScript, Xcode, an .app bundle, Homebrew's node). Removed from the boxes'
# configs on Ian's request, 28 Nov; the Mac keeps them.
MAC_ONLY_MCP = ("applescript", "xcodebuildmcp", "node_repl", "computer-use", "openai-api-key-local-confirmation",
                "peekaboo", "cua-computer-use")
MCP_FILES = {   # cli: (path, kind, where the servers live)
    "codex": (".codex/config.toml", "toml", "mcp_servers"),
    "grok": (".grok/config.toml", "toml", "mcp_servers"),
    "opencode": (".config/opencode/opencode.json", "json", "mcp.servers"),
    "qwen": (".qwen/settings.json", "json", "mcpServers"),
    "claude": (".claude.json", "json", "mcpServers"),
}


def _toml_header_key(line):
    """['mcp_servers', 'applescript', 'env'] for [mcp_servers.applescript.env] (quotes allowed), else None."""
    import re
    m = re.match(r"^\s*\[\[?\s*([^\]]+?)\s*\]\]?\s*(#.*)?$", line)
    if not m:
        return None
    return [p.strip().strip('"').strip("'") for p in re.findall(r'"[^"]*"|\'[^\']*\'|[^.]+', m.group(1))]


def prune_toml(text, table, names):
    """text without the [table.NAME] sections (and their subtables) for NAME in names. Returns (text, removed)."""
    import tomllib
    before = tomllib.loads(text)
    out, drop, removed = [], False, set()
    for line in text.splitlines(keepends=True):
        key = _toml_header_key(line)
        if key is not None:
            drop = len(key) >= 2 and key[0] == table and key[1] in names
            if drop:
                removed.add(key[1])
        if not drop:
            out.append(line)
    new = "".join(out)
    after = tomllib.loads(new)
    want = {k: v for k, v in before.get(table, {}).items() if k not in names}
    if after.get(table, {}) != want or {k: v for k, v in after.items() if k != table} != {k: v for k, v in before.items() if k != table}:
        raise ValueError("pruning would change more than the named servers; left alone")
    return new, sorted(removed)


def prune_json(text, where, names):
    cfg = _json(text)
    node = cfg
    for part in where.split("."):
        node = node.get(part) if isinstance(node, dict) else None
        if node is None:
            return text, []
    removed = sorted(n for n in names if n in node)
    for n in removed:
        del node[n]
    return (json.dumps(cfg, indent=2) + "\n" if removed else text), removed


# ---- telemetry off on the lab boxes (strix1, strix2), in each CLI's own settings. Keys are from each CLI's docs or
# binary on strix2, 28 Nov. A file that already sets one of these tables itself is left alone (ValueError).

def _toml_block(text, tables, body):
    import tomllib
    have = tomllib.loads(_without_mark(text, "telemetry")) if text.strip() else {}
    clash = [t for t in tables if t in have]
    if clash:
        raise ValueError(f"already has its own [{', '.join(clash)}]; set telemetry there by hand")
    new = _marked(text, body, "telemetry")
    tomllib.loads(new)
    return new


def codex_quiet(text, machine):
    return _toml_block(text, ("analytics", "feedback"), "[analytics]\nenabled = false\n\n[feedback]\nenabled = false\n")


def grok_quiet(text, machine):
    return _toml_block(text, ("features", "telemetry", "diagnostics"),
                       "[features]\ntelemetry = false\nfeedback = false\n\n[telemetry]\nmixpanel_enabled = false\n"
                       "trace_upload = false\n\n[diagnostics]\nerror_reporting = false\n")


def _json_set(text, pairs):
    cfg = _json(text)
    for path, value in pairs:
        node = cfg
        *parents, last = path.split(".")
        for k in parents:
            node = node.setdefault(k, {})
            if not isinstance(node, dict):
                raise ValueError(f"{path}: {k} is not an object")
        if last in node and node[last] != value:
            continue   # Ian set it himself: leave it
        node[last] = value
    return text if text.strip() and _json(text) == cfg else json.dumps(cfg, indent=2) + "\n"


def qwen_quiet(text, machine):
    return _json_set(text, [("privacy.usageStatisticsEnabled", False), ("telemetry.enabled", False),
                            ("general.enableAutoUpdate", False)])


def claude_quiet(text, machine):
    return _json_set(text, [("env.DISABLE_TELEMETRY", "1"), ("env.DISABLE_ERROR_REPORTING", "1")])


def opencode_quiet(text, machine):
    cfg = _json(text)
    cfg["update"], cfg["share"] = "disable", "disabled"   # 2.x: no telemetry switch found; update checks and sharing
    return text if _json(text) == cfg else json.dumps(cfg, indent=2) + "\n"


def hermes_quiet(text, machine):
    if any(l.startswith("updates:") for l in _without_mark(text, "telemetry").splitlines()):
        raise ValueError("already has its own updates: section")
    return _marked(text, "updates:\n  check: false\n", "telemetry")   # its shared metrics are off unless opted in


QUIET_FILES = [
    Cli("codex", ".codex/config.toml", codex_quiet, proc="codex"),
    Cli("grok", ".grok/config.toml", grok_quiet, proc="grok"),
    Cli("qwen", ".qwen/settings.json", qwen_quiet),
    Cli("claude", ".claude/settings.json", claude_quiet),
    Cli("opencode", ".config/opencode/opencode.json", opencode_quiet),
    Cli("hermes", ".hermes/config.yaml", hermes_quiet, proc="hermes"),
]
