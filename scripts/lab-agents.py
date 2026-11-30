#!/usr/bin/env python3
"""Make the coding agents on the Mac and both Strix boxes aware of the lab, and able to use its models.

    python3 scripts/lab-agents.py status            # what each machine has: router, guide copies, lab providers
    python3 scripts/lab-agents.py router  [--apply] # lab_router.py as a service on 127.0.0.1:18150 everywhere
    python3 scripts/lab-agents.py peer-key [--apply] # strix1's router key, restricted on strix2 (its own key has a passphrase)
    python3 scripts/lab-agents.py mcp-prune [--apply] # macOS-only MCP servers out of the boxes' CLI configs
    python3 scripts/lab-agents.py telemetry [--apply] # telemetry, error reports, update checks off on the boxes
    python3 scripts/lab-agents.py guide   [--apply] # the lab_guide block into each agent's instructions file
    python3 scripts/lab-agents.py configs [--apply] # a `lab` provider in each CLI's config (scripts/lab_cli_configs.py)

Without --apply nothing changes: each step prints what it would do. With --apply, every file is backed up first to
~/.local/state/agent-config-backups/<time>/ on its machine (mode 600, never in a repo), and only the marked guide
block or the `lab` provider entry is added or replaced: other providers, MCP servers, logins and settings stay.
Auth files are never read, copied or printed.
"""
import argparse
import base64
import json
import shlex
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import lab_guide  # noqa: E402

MACHINES = ("mac", "strix1", "strix2")
ROUTER_FILES = ("lab_router.py", "probe_host.py", "lab_router_peer.sh", "lab_status.py")   # lab_watch checks these
ROUTER_DIR = ".local/share/lab-router"
PORT = 18150
GUIDE_FILES = lab_guide.GUIDE_FILES
STAMP = time.strftime("%Y%m%d-%H%M%S")

UNIT = f"""[Unit]
Description=lab-router: one OpenAI-compatible endpoint for the Strix lab's models (127.0.0.1:{PORT})
After=network-online.target

[Service]
ExecStart=/usr/bin/python3 %h/{ROUTER_DIR}/lab_router.py --port {PORT}
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
"""

PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<!-- lab-router (scripts/lab-agents.py router): routes coding agents on this Mac to the Strix lab's models.
     127.0.0.1:{port} only; reaches the boxes with ssh -W. Stop: launchctl bootout gui/$(id -u)/local.ai-lab.router -->
<plist version="1.0">
<dict>
  <key>Label</key><string>local.ai-lab.router</string>
  <key>ProgramArguments</key>
  <array><string>{python}</string><string>-u</string><string>{home}/{dir}/lab_router.py</string>
    <string>--port</string><string>{port}</string></array>
  <key>EnvironmentVariables</key>
  <dict><key>PATH</key><string>/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>20</integer>
  <key>StandardOutPath</key><string>{home}/Library/Logs/local-ai-lab-router.log</string>
  <key>StandardErrorPath</key><string>{home}/Library/Logs/local-ai-lab-router.log</string>
</dict>
</plist>
"""


def sh(machine, cmd, stdin=None, timeout=60, check=False):
    argv = ["bash", "-c", cmd] if machine == "mac" else ["ssh", "-o", "BatchMode=yes", machine, cmd]
    r = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError(f"{machine}: {cmd[:80]}... exit {r.returncode}: {r.stderr.strip()[:300]}")
    return r.stdout


def read_file(machine, rel):
    """(exists, text) for ~/rel on machine."""
    out = sh(machine, f'f="$HOME/{rel}"; if [ -f "$f" ]; then echo Y; base64 < "$f"; else echo N; fi')
    flag, _, body = out.partition("\n")
    return (flag.strip() == "Y", base64.b64decode(body).decode() if flag.strip() == "Y" else "")


def backup(machine, rel):
    sh(machine, f'f="$HOME/{rel}"; [ -f "$f" ] || exit 0; b="$HOME/.local/state/agent-config-backups/{STAMP}"; '
                f'mkdir -p "$b/$(dirname {shlex.quote(rel)})"; chmod 700 "$HOME/.local/state/agent-config-backups" "$b"; '
                f'cp -p "$f" "$b/{rel}"; chmod 600 "$b/{rel}"', check=True)


def write_file(machine, rel, text, mode="644"):
    """Write through a temp file and rename, so a reader never sees half a file."""
    data = base64.b64encode(text.encode()).decode()
    # an existing file keeps its mode (stat -c on Linux, -f on macOS); a new one gets `mode`
    sh(machine, f'f="$HOME/{rel}"; mkdir -p "$(dirname "$f")"; t="$f.lab-agents.$$"; '
                f'm=$( [ -f "$f" ] && (stat -c %a "$f" 2>/dev/null || stat -f %Lp "$f") || echo {mode}); '
                f'base64 -d > "$t" && chmod "$m" "$t" && mv "$t" "$f"', stdin=data, check=True)


def agent_home(rel):
    """The folder that shows an agent is installed: ~/.grok for ~/.grok/rules/x.md, ~/.config/opencode for its files."""
    parts = Path(rel).parts
    return str(Path(*parts[:2])) if parts[0] == ".config" else parts[0]


def dir_exists(machine, rel):
    return sh(machine, f'[ -d "$HOME/{rel}" ] && echo Y').strip() == "Y"


# ---- router ---------------------------------------------------------------------------------------------------

def start_router(m):
    """(Re)start machine m's router from the files in ~/ROUTER_DIR, as a LaunchAgent on the Mac or a user unit."""
    if m == "mac":
        python = sh(m, "command -v /opt/homebrew/bin/python3 || command -v python3").strip()
        write_file(m, "Library/LaunchAgents/local.ai-lab.router.plist",
                   PLIST.format(python=python, home=str(Path.home()), dir=ROUTER_DIR, port=PORT))
        sh(m, "launchctl bootout gui/$(id -u)/local.ai-lab.router 2>/dev/null; "
              "launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.ai-lab.router.plist", check=True)
    else:
        write_file(m, ".config/systemd/user/lab-router.service", UNIT)
        sh(m, "systemctl --user daemon-reload && systemctl --user enable lab-router.service >/dev/null 2>&1; "
              "systemctl --user restart lab-router.service", check=True)


def router_healthy(m):
    """The router answers /v1/models and reaches every box, within about a minute."""
    for _ in range(12):
        out = sh(m, f"curl -s -m 60 http://127.0.0.1:{PORT}/health || true")
        try:
            boxes = json.loads(out).get("boxes") or {}
            if boxes and all(b.get("online") for b in boxes.values()):
                return True
        except ValueError:
            pass
        time.sleep(5)
    return False


def router(apply):
    """Staged install (scripts/lab_rollout.py): peers first, verified over each router's own path, then routers."""
    import lab_rollout as lr
    files = {name: (ROOT / name).read_text() for name in ROUTER_FILES}
    verbs = lr.router_verbs(files["lab_router.py"])
    missing = lr.missing_verbs(files["lab_router.py"], files["lab_router_peer.sh"])
    print(f"0. the new router calls peer commands: {', '.join(verbs)}")
    if missing:
        sys.exit(f"   stop: the new lab_router_peer.sh does not answer {', '.join(missing)}")
    if not apply:
        print("2. (dry run) checking those commands against the peer scripts installed now:")
        bad = [r for r in lr.verify(sh, MACHINES, verbs) if not r[3]]
        print(f"   {'all pass: the installed peers already serve the new router' if not bad else f'{len(bad)} fail: --apply installs the peers first'}")
        return
    print("1. peer scripts to the boxes (the running routers keep working)")
    for m in MACHINES:
        for name in lr.PEER_FILES if m in lr.BOXES else ("lab_status.py",):
            write_file(m, f"{ROUTER_DIR}/{name}", files[name])
        write_file(m, ".local/bin/lab-status", f'#!/bin/sh\nexec python3 "$HOME/{ROUTER_DIR}/lab_status.py" "$@"\n', mode="755")
    print("2. checking every command from every router's own path")
    bad = [r for r in lr.verify(sh, MACHINES, verbs) if not r[3]]
    if bad:
        sys.exit(f"   stop: {len(bad)} check(s) failed; routers not changed")
    print(f"   {len(MACHINES) * len(lr.BOXES) * len(verbs)} checks pass")
    print("3. routers, one machine at a time")
    for m in MACHINES:
        sh(m, f'cd ~/{ROUTER_DIR} && [ -f lab_router.py ] && cp -p lab_router.py lab_router.py.prev || true')
        write_file(m, f"{ROUTER_DIR}/lab_router.py", files["lab_router.py"])
        start_router(m)
        if router_healthy(m):
            print(f"   {m}: router updated and healthy")
            continue
        sh(m, f'cd ~/{ROUTER_DIR} && [ -f lab_router.py.prev ] && cp -p lab_router.py.prev lab_router.py || true')
        start_router(m)
        sys.exit(f"   stop: {m}'s new router was not healthy; the previous one is back "
                 f"({'healthy' if router_healthy(m) else 'NOT healthy either: check it by hand'})")


# ---- peer key ------------------------------------------------------------------------------------------------

MODEL_PORTS = list(range(18083, 18100)) + [18100, 18102, 18130]   # fleet.PORTS, StrixFold, Halogen, libstrix


def peer_line(pub):
    """The authorized_keys entry for a router key: it may run only lab_router_peer.sh (probe or state) and open only
    the model ports on 127.0.0.1. restrict turns off everything else (shell, pty, agent and X11 forwarding);
    port-forwarding turns local and remote forwarding back on, so permitlisten allows only 127.0.0.1:1, a port an unprivileged sshd session cannot bind: no -R listener."""
    opens = ",".join(f'permitopen="127.0.0.1:{p}"' for p in MODEL_PORTS)
    return (f'command="sh $HOME/{ROUTER_DIR}/lab_router_peer.sh",restrict,port-forwarding,permitlisten="127.0.0.1:1",'
            f'{opens} {pub.strip()}')


def peer_key(apply, src="strix1", dst="strix2"):
    rel = ".ssh/lab-router_ed25519"
    have = sh(src, f'[ -f "$HOME/{rel}" ] && echo Y').strip() == "Y"
    if not apply:
        print(f"{src}: {'has' if have else 'would create'} ~/{rel} (no passphrase, only for lab-router)")
        print(f"{dst}: would add it to ~/.ssh/authorized_keys restricted to lab_router_peer.sh and ports {MODEL_PORTS[0]}-{MODEL_PORTS[-1]}")
        return
    if not have:
        sh(src, f'ssh-keygen -q -t ed25519 -N "" -C "lab-router@{src}" -f "$HOME/{rel}"', check=True)
    pub = sh(src, f'cat "$HOME/{rel}.pub"', check=True).strip()
    home = sh(dst, 'printf %s "$HOME"', check=True)
    line = peer_line(pub).replace("$HOME", home)
    body = pub.split()[1]
    _exists, keys = read_file(dst, ".ssh/authorized_keys")
    kept = [k for k in keys.splitlines() if body not in k]
    if line in keys.splitlines():
        print(f"{dst}: router key already authorized (restricted)")
    else:
        backup(dst, ".ssh/authorized_keys")
        write_file(dst, ".ssh/authorized_keys", "\n".join(kept + [line]) + "\n", mode="600")
        print(f"{dst}: router key from {src} authorized, restricted to lab_router_peer.sh and the model ports")


# ---- guide ----------------------------------------------------------------------------------------------------

def guide(apply, block=None):
    if block is None:
        import lab_map
        data = lab_map.build(force=True)
        missing = lab_guide.complete(data)
        if missing and apply:
            sys.exit(f"not writing: {', '.join(missing)} did not answer the scan, so the guide would misplace models")
        block = lab_guide.block(data)
    want = lab_guide.digest(block)
    for m in MACHINES:
        for agent, rel in GUIDE_FILES.items():
            if not dir_exists(m, agent_home(rel)):
                continue
            exists, text = read_file(m, rel)
            have = lab_guide.current(text)
            if have and lab_guide.digest(have) == want:
                print(f"{m:7} {agent:9} ~/{rel}: current")
                continue
            state = "out of date" if have else ("no guide block" if exists else "file missing")
            if not apply:
                print(f"{m:7} {agent:9} ~/{rel}: {state} (would {'replace the block' if have else 'add the block'})")
                continue
            backup(m, rel)
            write_file(m, rel, lab_guide.splice(text, block))
            print(f"{m:7} {agent:9} ~/{rel}: {state} -> written")
    repo = ROOT / "AGENTS.md"
    text = repo.read_text()
    have = lab_guide.current(text)
    if not (have and lab_guide.digest(have) == want):
        print(f"repo    AGENTS.md: {'out of date' if have else 'no guide block'}" + ("" if apply else " (would update)"))
        if apply:
            repo.write_text(lab_guide.splice(text, block))


def guide_staleness(block):
    """[(machine, agent, state)] for every installed agent whose copy is not current. For lab_watch."""
    want, out = lab_guide.digest(block), []
    for m in MACHINES:
        for agent, rel in GUIDE_FILES.items():
            if not dir_exists(m, agent_home(rel)):
                continue
            have = lab_guide.current(read_file(m, rel)[1])
            if not (have and lab_guide.digest(have) == want):
                out.append((m, agent, "out of date" if have else "missing"))
    return out


# ---- configs ---------------------------------------------------------------------------------------------------

def configs(apply):
    import lab_cli_configs
    for m in MACHINES:
        for cli in lab_cli_configs.CLIS:
            if not dir_exists(m, str(Path(cli.path).parent)):
                continue
            exists, text = read_file(m, cli.path)
            try:
                new = cli.add(text if exists else "", m, read_file(m, cli.base)[1]) if cli.base else cli.add(text if exists else "", m)
            except ValueError as error:
                print(f"{m:7} {cli.name:9} ~/{cli.path}: skipped ({error})")
                continue
            if new == text:
                print(f"{m:7} {cli.name:9} ~/{cli.path}: lab provider current")
                continue
            running = cli.proc and sh(m, f"pgrep -x {shlex.quote(cli.proc)} >/dev/null && echo Y").strip() == "Y"
            if running:
                print(f"{m:7} {cli.name:9} ~/{cli.path}: {cli.proc} is running and may rewrite it; skipped (run again after quitting it)")
                continue
            if not apply:
                print(f"{m:7} {cli.name:9} ~/{cli.path}: would add the lab provider")
                continue
            backup(m, cli.path)
            write_file(m, cli.path, new, mode="600")
            print(f"{m:7} {cli.name:9} ~/{cli.path}: lab provider written")


def wrappers(apply):
    import lab_cli_configs
    for m in MACHINES:
        if apply:   # the helper every launcher asks at start-up which MCP servers act on accounts
            write_file(m, ".local/bin/lab-account-mcp", lab_cli_configs.HELPER, mode="755")
        for name, (cli, text) in lab_cli_configs.WRAPPERS.items():
            path = sh(m, f'export PATH="$HOME/.local/share/mise/shims:$HOME/.local/bin:/opt/homebrew/bin:$PATH"; command -v {cli}').strip()
            if not path:
                continue
            exists, have = read_file(m, f".local/bin/{name}")
            if have == text:
                print(f"{m:7} {name:11} current")
            elif exists and "scripts/lab-agents.py" not in have:
                print(f"{m:7} {name:11} skipped: ~/.local/bin/{name} exists and is not ours")
            elif apply:
                write_file(m, f".local/bin/{name}", text, mode="755")
                print(f"{m:7} {name:11} written")
            else:
                print(f"{m:7} {name:11} would write ~/.local/bin/{name}")


def mcp_prune(apply, machines=("strix1", "strix2")):
    """Remove the macOS-only MCP servers from the boxes' CLI configs (never the Mac's)."""
    import lab_cli_configs as lc
    for m in machines:
        for cli, (rel, kind, where) in lc.MCP_FILES.items():
            exists, text = read_file(m, rel)
            if not exists:
                continue
            try:
                new, removed = (lc.prune_toml(text, where, lc.MAC_ONLY_MCP) if kind == "toml"
                                else lc.prune_json(text, where, lc.MAC_ONLY_MCP))
            except ValueError as error:
                print(f"{m:7} {cli:9} ~/{rel}: skipped ({error})")
                continue
            if not removed:
                print(f"{m:7} {cli:9} ~/{rel}: no macOS-only servers")
                continue
            running = sh(m, f"pgrep -x {cli} >/dev/null && echo Y").strip() == "Y"
            if running:
                print(f"{m:7} {cli:9} ~/{rel}: {cli} is running; skipped")
            elif not apply:
                print(f"{m:7} {cli:9} ~/{rel}: would remove {', '.join(removed)}")
            else:
                backup(m, rel)
                write_file(m, rel, new)
                print(f"{m:7} {cli:9} ~/{rel}: removed {', '.join(removed)}")


def telemetry(apply, machines=("strix1", "strix2")):
    """Telemetry, error reports and update checks off in each CLI's own settings on the lab boxes. On the Mac only
    lab sessions are quiet (the -lab launchers and the Codex lab profile); cloud sessions there are unchanged."""
    import lab_cli_configs as lc
    for m in machines:
        for cli in lc.QUIET_FILES:
            if not dir_exists(m, agent_home(cli.path)):
                continue
            exists, text = read_file(m, cli.path)
            try:
                new = cli.add(text if exists else "", m)
            except ValueError as error:
                print(f"{m:7} {cli.name:9} ~/{cli.path}: skipped ({error})")
                continue
            if new == text:
                print(f"{m:7} {cli.name:9} ~/{cli.path}: telemetry already off")
                continue
            if cli.proc and sh(m, f"pgrep -x {shlex.quote(cli.proc)} >/dev/null && echo Y").strip() == "Y":
                print(f"{m:7} {cli.name:9} ~/{cli.path}: {cli.proc} is running; skipped")
                continue
            if not apply:
                print(f"{m:7} {cli.name:9} ~/{cli.path}: would turn telemetry off")
                continue
            backup(m, cli.path)
            write_file(m, cli.path, new)
            print(f"{m:7} {cli.name:9} ~/{cli.path}: telemetry off")


def status():
    router(False)
    guide(False)
    configs(False)
    wrappers(False)


def main():
    global MACHINES
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("status", "router", "peer-key", "guide", "configs", "mcp-prune", "telemetry"))
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--only", choices=MACHINES, action="append", help="limit to these machines")
    a = ap.parse_args()
    if a.only:
        MACHINES = tuple(a.only)
    {"status": status, "router": lambda: router(a.apply), "peer-key": lambda: peer_key(a.apply), "mcp-prune": lambda: mcp_prune(a.apply), "telemetry": lambda: telemetry(a.apply), "guide": lambda: guide(a.apply),
     "configs": lambda: (configs(a.apply), wrappers(a.apply))}[a.step]()


if __name__ == "__main__":
    main()
