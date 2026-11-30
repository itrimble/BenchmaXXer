#!/usr/bin/env bash
# Install the websearch MCP server (tools/websearch_mcp.py) for daily use on a model host, and register it with
# OpenCode's global config in direct mode (the server calls Exa/Firecrawl/Brave/Serper itself with this host's keys).
#
#   bash scripts/websearch-install.sh [--provider exa|brave|serper] [--max-searches N] [--max-fetches N]
#                                     [--no-opencode] [--dry-run]
#
# What it does (user level, no sudo; run it on the host as the desktop user):
#   1. copies tools/websearch_mcp.py to ~/.local/share/websearch-mcp/websearch_mcp.py (mode 755) and runs --help;
#   2. checks that ~/.config/agent-keys/<provider>.env and firecrawl.env / exa.env exist and are not readable by
#      group or others (metadata only: it never opens or prints a key file);
#   3. backs up ~/.config/opencode/opencode.json (or .jsonc) to <file>.bak-websearch-<time>, then merges ONE entry,
#      "mcp": {"servers": {"websearch": {"type": "local", "command": ["python3", <path>, "--mode", "direct",
#      "--provider", P, ...], "codemode": false}}}, leaving every other key as it was. A plain-JSON file is merged
#      here; a .jsonc file (comments) is handed to `opencode mcp add --global` instead, which keeps the format but
#      cannot set codemode. Re-running replaces only that entry. OpenCode's own websearch/webfetch tools are left
#      alone (benchmark runs turn them off per run; daily use is your choice).
#   Check afterwards: `opencode mcp list` (PATH needs $HOME/.local/share/mise/shims). Undo: restore the backup.
#
# Other harnesses: any agent that speaks MCP over stdio can run the same server; register a local/stdio server named
# "websearch" with command `python3 ~/.local/share/websearch-mcp/websearch_mcp.py` and args `--mode direct
# [--provider exa]`; it needs no environment (keys come from ~/.config/agent-keys, WEBSEARCH_KEYS_DIR overrides).
#   Hermes Agent: add it under the MCP servers list of ~/.hermes/config.yaml (key name and format NOT checked here
#   against v0.23; read `hermes --help` / its docs first). pi and others: not checked; use their MCP config or an
#   MCP adapter if they have no MCP client. Benchmark runs do not use this install: they mount their own copy in
#   gated mode (runner/search.py).
set -euo pipefail

PROVIDER=exa MAX_S=100 MAX_F=200 OPENCODE=1 DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --provider) PROVIDER=$2; shift 2 ;;
    --max-searches) MAX_S=$2; shift 2 ;;
    --max-fetches) MAX_F=$2; shift 2 ;;
    --no-opencode) OPENCODE=0; shift ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) sed -n '2,32p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
case "$PROVIDER" in exa|brave|serper) ;; *) echo "--provider must be exa, brave or serper" >&2; exit 2 ;; esac
case "$MAX_S$MAX_F" in *[!0-9]*|'') echo "caps must be whole numbers" >&2; exit 2 ;; esac

SRC="$(cd "$(dirname "$0")/.." && pwd)/tools/websearch_mcp.py"
DEST_DIR="$HOME/.local/share/websearch-mcp"
DEST="$DEST_DIR/websearch_mcp.py"
KEYS="${WEBSEARCH_KEYS_DIR:-$HOME/.config/agent-keys}"
CONF_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
export PATH="$HOME/.local/share/mise/shims:$HOME/.local/bin:$PATH"
[ -f "$SRC" ] || { echo "missing $SRC" >&2; exit 1; }
run() { if [ "$DRY" = 1 ]; then echo "would run: $*"; else "$@"; fi; }

# 1. install
run mkdir -p "$DEST_DIR"
run install -m 755 "$SRC" "$DEST"
[ "$DRY" = 1 ] || python3 "$DEST" --help >/dev/null
echo "installed $DEST"

# 2. keys: existence and permissions only
python3 - "$KEYS" "$PROVIDER" <<'PY'
import os, stat, sys
folder, provider = sys.argv[1], sys.argv[2]
need = [provider] + ([] if provider == "exa" else ["firecrawl|exa"])
for item in need:
    found = [n for n in item.split("|") if os.path.exists(os.path.join(folder, n + ".env"))]
    if not found:
        print(f"warning: no {' or '.join(n + '.env' for n in item.split('|'))} in {folder}: that tool will fail")
for name in ("exa", "firecrawl", "brave", "serper"):
    path = os.path.join(folder, name + ".env")
    if os.path.exists(path) and os.stat(path).st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        print(f"warning: {path} is readable by group or others; chmod 600 it")
PY

[ "$OPENCODE" = 1 ] || exit 0

# 3. OpenCode global config
STAMP=$(date +%Y%m%d-%H%M%S)
CONF="$CONF_DIR/opencode.json"
[ -f "$CONF_DIR/opencode.jsonc" ] && CONF="$CONF_DIR/opencode.jsonc"
if [ -f "$CONF" ]; then
  run cp -p "$CONF" "$CONF.bak-websearch-$STAMP"
  echo "backed up $CONF to $CONF.bak-websearch-$STAMP"
fi
CMD=(python3 "$DEST" --mode direct --provider "$PROVIDER" --max-searches "$MAX_S" --max-fetches "$MAX_F")
if [ "$DRY" = 1 ]; then echo "would register in $CONF: ${CMD[*]}"; exit 0; fi
if python3 - "$CONF" "${CMD[@]}" <<'PY'
import json, os, sys, tempfile
path, command = sys.argv[1], sys.argv[2:]
if path.endswith(".jsonc"):
    sys.exit(3)
cfg = {"$schema": "https://opencode.ai/config.json"}
if os.path.exists(path):
    try:
        with open(path) as f:
            cfg = json.load(f)
    except ValueError:
        sys.exit(3)            # comments or trailing commas: let OpenCode merge it
    if not isinstance(cfg, dict):
        sys.exit(3)
mcp = cfg.setdefault("mcp", {})
if not isinstance(mcp, dict) or not isinstance(mcp.setdefault("servers", {}), dict):
    print("opencode config: 'mcp' is not in the V2 shape (mcp.servers); not touching it", file=sys.stderr)
    sys.exit(4)
other = sorted(k for k in mcp if k not in ("servers", "timeout"))
if other:
    print(f"note: mcp has keys outside mcp.servers ({', '.join(other)}); V2 ignores servers listed there")
mcp["servers"]["websearch"] = {"type": "local", "command": command, "codemode": False}
os.makedirs(os.path.dirname(path), exist_ok=True)
mode = os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o600
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".opencode.json.")
with os.fdopen(fd, "w") as f:
    json.dump(cfg, f, indent=2)
    f.write("\n")
os.chmod(tmp, mode)
os.replace(tmp, path)
print(f"registered websearch in {path}")
PY
then :
else
  code=$?
  [ "$code" = 3 ] || exit "$code"
  command -v opencode >/dev/null || { echo "$CONF is not plain JSON and opencode is not on PATH" >&2; exit 1; }
  opencode mcp add --global websearch -- "${CMD[@]}"
  echo "registered websearch with opencode mcp add (codemode left at OpenCode's default)"
fi
echo "check with: opencode mcp list"
