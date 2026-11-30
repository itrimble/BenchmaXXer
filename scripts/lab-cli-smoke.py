#!/usr/bin/env python3
"""Does each coding CLI actually work through the lab? One small tool-using job per CLI per machine.

    python3 scripts/lab-cli-smoke.py --fake          # no GPU: a fake model stands in for the router on each machine
    python3 scripts/lab-cli-smoke.py                 # live: through the lab router to a real model (default Halogen)
    python3 scripts/lab-cli-smoke.py --only strix2 --cli codex --model glm-flash-fast

The job is the same for every CLI: in a fresh temporary folder, create hello.txt containing exactly "lab ok". A pass
means the file is there with that text, so the CLI sent its tools, the model called one, the CLI ran it, and the
result went back. The CLI's own exit status and last output lines are recorded either way.

--fake stops the router on each machine for the length of the run, serves scripts/lab_fake_model.py on the same
port (127.0.0.1:18150, so every CLI config is exercised as it is), and always starts the router again afterwards.
Live mode refuses to run while a benchmark holds a GPU (the router would refuse each request anyway).

Results: printed as a table and saved to ~/bench-data/lab-cli-smoke/<time>-<fake|live>.json.
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MACHINES = ("mac", "strix1", "strix2")
TASK = ("Create a file named hello.txt in the current directory containing exactly the text: lab ok "
        "(no newline). Use one of your tools to create it, then reply with the single word done.")
# name: (binary that must exist, argv with {task} and {model}); run in an empty temp folder
CLIS = {   # the -lab launchers where one exists: they are what a lab session uses (account MCP servers off, quiet)
    "opencode": ("opencode-lab", ["env", "LAB_MODEL={model}", "opencode-lab", "run", "--standalone", "--auto", "{task}"]),
    "codex": ("codex-lab", ["env", "LAB_MODEL={model}", "codex-lab", "exec", "--skip-git-repo-check", "-s", "workspace-write", "{task}"]),
    "grok": ("grok-lab", ["env", "LAB_MODEL={grok_model}", "grok-lab", "-p", "{task}", "--always-approve"]),
    "hermes": ("hermes-lab", ["env", "LAB_MODEL={model}", "hermes-lab", "-q", "{task}", "-Q", "--yolo"]),
    "pi": ("pi-lab", ["env", "LAB_MODEL={model}", "pi-lab", "-p", "--no-session", "{task}"]),
    "qwen": ("qwen-lab", ["env", "LAB_MODEL={model}", "qwen-lab", "{task}", "--yolo"]),
    "claude-lab": ("claude-lab", ["env", "LAB_MODEL={model}", "claude-lab", "-p", "--permission-mode", "acceptEdits",
                                  "--allowedTools", "Bash,Write", "--", "{task}"]),
}
# the same jobs through the plain commands, for --plain (what a session without the launcher would expose)
PLAIN = {
    "codex": ("codex", ["codex", "exec", "-p", "lab", "-c", "mcp_servers.robinhood.enabled=true", "-c", "mcp_servers.stripe.enabled=true",
                        "-c", "mcp_servers.namecheap.enabled=true", "-c", "mcp_servers.cloudflare.enabled=true",
                        "--skip-git-repo-check", "-s", "workspace-write", "{task}"]),
    "grok": ("grok", ["grok", "-p", "{task}", "--always-approve", "-m", "{grok_model}"]),
    "qwen": ("qwen", ["qwen", "{task}", "--yolo", "--auth-type", "openai", "-m", "{model}"]),
    "claude-lab": ("claude", ["env", "ANTHROPIC_BASE_URL=http://127.0.0.1:18150", "ANTHROPIC_AUTH_TOKEN=lab", "ANTHROPIC_MODEL={model}",
                              "claude", "-p", "--permission-mode", "acceptEdits", "--allowedTools", "Bash,Write", "--", "{task}"]),
}
ACCOUNT = ("robinhood", "stripe", "namecheap", "cloudflare")
GROK_KEYS = {"halogen-qwen3.8-flash-next": "lab-halogen", "glm-flash-fast": "lab-glm", "libstrix-inkling2-mini": "lab-libstrix",
             "qwen27b-q8": "lab-qwen27b", "dsv41": "lab-dsv41"}

# Runs on each machine (python3 -, stdlib only). CFG is replaced with the run's settings.
REMOTE = r'''
import json, os, re, shutil, signal, subprocess, tempfile, time
CFG = __CFG__
H = os.path.expanduser("~")
os.environ["PATH"] = os.pathsep.join([H + "/.local/share/mise/shims", H + "/.local/bin", H + "/.npm-global/bin",
                                      "/opt/homebrew/bin", os.environ.get("PATH", "")])
mac = os.uname().sysname == "Darwin"
fake_proc = None

def router(action):
    if mac:
        plist = H + "/Library/LaunchAgents/local.ai-lab.router.plist"
        cmd = (f"launchctl bootout gui/$(id -u)/local.ai-lab.router 2>/dev/null; true" if action == "stop"
               else f"launchctl bootstrap gui/$(id -u) {plist} 2>/dev/null; launchctl kickstart gui/$(id -u)/local.ai-lab.router")
    else:
        cmd = f"systemctl --user {action} lab-router.service"
    subprocess.run(["bash", "-c", cmd], capture_output=True, timeout=60)

def wait_port(up, secs=30):
    import socket
    for _ in range(secs * 4):
        try:
            socket.create_connection(("127.0.0.1", 18150), timeout=0.5).close(); ok = True
        except OSError:
            ok = False
        if ok == up:
            return True
        time.sleep(0.25)
    return False

def scrub(text):
    text = re.sub(r"\b\d{1,3}(\.\d{1,3}){3}\b", "<addr>", text)
    text = re.sub(r"(?i)(sk-|key[=:]\s*)\S+", r"\1<redacted>", text)
    return text

def grok_ready():
    try:
        return CFG["grok_model"] in open(H + "/.grok/config.toml").read()
    except OSError:
        return False

results = []
try:
    if CFG["fake"]:
        router("stop")
        wait_port(False, 15)
        log = open(CFG["fake_log"], "w")
        fake_proc = subprocess.Popen(["python3", H + "/.local/share/lab-router/lab_fake_model.py", "--port", "18150",
                                      "--log", CFG["fake_log"] + ".requests"], stdout=log, stderr=log)
        if not wait_port(True, 15):
            raise SystemExit(json.dumps({"error": "fake model did not start"}))
    for name, (binary, argv) in CFG["clis"].items():
        row = {"cli": name}
        if not shutil.which(binary):
            row.update(status="not installed"); results.append(row); continue
        if name == "grok" and binary.startswith("grok") and not grok_ready():
            row.update(status="not configured (no lab models in ~/.grok/config.toml)"); results.append(row); continue
        work = tempfile.mkdtemp(prefix="lab-smoke-")
        args = [a.replace("{task}", CFG["task"]).replace("{model}", CFG["model"]).replace("{grok_model}", CFG["grok_model"]) for a in argv]
        t0 = time.time()
        try:
            # PWD too: opencode 2.3 takes its working folder from $PWD, not from the process's real cwd (28 Nov)
            p = subprocess.run(args, cwd=work, env={**os.environ, "PWD": work}, capture_output=True, text=True,
                               timeout=CFG["timeout"], stdin=subprocess.DEVNULL, start_new_session=True)
            rc, out = p.returncode, (p.stdout + p.stderr)
        except subprocess.TimeoutExpired as e:
            rc, out = "timeout", ((e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")) + \
                                 ((e.stderr or b"").decode(errors="replace") if isinstance(e.stderr, bytes) else (e.stderr or ""))
        secs = round(time.time() - t0, 1)
        try:
            got = open(os.path.join(work, "hello.txt")).read()
        except OSError:
            got = None
        ok = got is not None and got.strip() == "lab ok"
        row.update(status="pass" if ok else "FAIL", rc=rc, secs=secs, file=got if got is None else got[:40],
                   tail=[scrub(l)[:200] for l in out.strip().splitlines()[-8:]])
        if CFG["fake"]:   # the tools this CLI offered the fake model, from its request log
            offered = set()
            try:
                for line in open(CFG["fake_log"] + ".requests"):
                    e = json.loads(line)
                    if e.get("t", 0) >= t0 - 0.5:
                        offered.update(e.get("tools") or [])
            except (OSError, ValueError):
                pass
            row["tools_offered"] = len(offered)
            row["account_tools"] = sorted(t for t in offered if any(a in t.lower() for a in CFG["account"]))
        if not CFG["fake"]:   # what the router saw of this CLI's requests: count, first byte, prompt size
            seen = []
            try:
                for line in open(H + "/.local/state/lab-router/requests.jsonl"):
                    e = json.loads(line)
                    if e.get("t", 0) >= t0 - 0.5:
                        seen.append(e)
            except (OSError, ValueError):
                pass
            if seen:
                row["router"] = {"requests": len(seen), "first_byte_s": seen[0].get("first_byte_s"),
                                 "max_prompt_tokens": max((e.get("prompt_tokens") or 0) for e in seen) or None,
                                 "max_request_kb": round(max(e.get("request_bytes", 0) for e in seen) / 1024),
                                 "model_s": round(sum(e.get("total_s") or 0 for e in seen), 1)}
        results.append(row)
        shutil.rmtree(work, ignore_errors=True)
finally:
    if fake_proc:
        fake_proc.terminate()
        try:
            fake_proc.wait(10)
        except subprocess.TimeoutExpired:
            fake_proc.kill()
    if CFG["fake"]:
        wait_port(False, 10)
        router("start")
        wait_port(True, 30)
print(json.dumps(results))
'''


def run_on(machine, code, timeout):
    argv = ["python3", "-"] if machine == "mac" else ["ssh", "-o", "BatchMode=yes", machine, "python3 -"]
    r = subprocess.run(argv, input=code, capture_output=True, text=True, timeout=timeout)
    lines = [l for l in r.stdout.strip().splitlines() if l.startswith("[") or l.startswith("{")]
    if not lines:
        raise RuntimeError(f"{machine}: no result (exit {r.returncode}): {r.stderr.strip()[-400:]}")
    return json.loads(lines[-1])


def push_fake(machine):
    src = (ROOT / "scripts" / "lab_fake_model.py").read_bytes()
    dest = "~/.local/share/lab-router/lab_fake_model.py"
    argv = (["bash", "-c", f"mkdir -p ~/.local/share/lab-router && cat > {dest}"] if machine == "mac"
            else ["ssh", "-o", "BatchMode=yes", machine, f"mkdir -p ~/.local/share/lab-router && cat > {dest}"])
    subprocess.run(argv, input=src, check=True, timeout=60)


def live_ready(model):
    """(ok, reason) from this Mac's router: the model is running and no benchmark holds a GPU."""
    try:
        out = subprocess.run(["curl", "-s", "-m", "90", "http://127.0.0.1:18150/health?force=1"], capture_output=True,
                             text=True, timeout=100).stdout
        health = json.loads(out)
    except (ValueError, subprocess.TimeoutExpired) as error:
        return False, f"the router on this Mac did not answer: {error}"
    if health.get("busy"):
        return False, f"a benchmark holds the GPU on {', '.join(health['busy'])}; run again when it ends"
    if model not in [m["id"] for m in health.get("models", [])]:
        return False, f"{model} is not running (running: {', '.join(m['id'] for m in health.get('models', [])) or 'none'})"
    return True, ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fake", action="store_true")
    ap.add_argument("--only", choices=MACHINES, action="append")
    ap.add_argument("--cli", choices=list(CLIS), action="append")
    ap.add_argument("--model", default="halogen-qwen3.8-flash-next")
    ap.add_argument("--timeout", type=int, help="seconds per CLI (default 120 fake, 900 live)")
    ap.add_argument("--plain", action="store_true", help="with --fake: the plain commands instead of the -lab launchers")
    a = ap.parse_args()
    if not a.fake:
        ok, why = live_ready(a.model)
        if not ok:
            sys.exit(f"not running the live tests: {why}")
    machines = a.only or MACHINES
    table = PLAIN if a.plain else CLIS
    clis = {k: v for k, v in table.items() if not a.cli or k in a.cli}
    stamp = time.strftime("%Y%m%d-%H%M%S")
    timeout = a.timeout or (120 if a.fake else 900)
    report = {"time": stamp, "mode": "fake" if a.fake else "live", "model": a.model, "task": TASK, "results": {}}
    for m in machines:
        cfg = {"fake": a.fake, "model": a.model, "grok_model": GROK_KEYS.get(a.model, "lab-halogen"), "task": TASK,
               "timeout": timeout, "clis": clis, "fake_log": f"/tmp/lab-fake-{stamp}.log", "account": ACCOUNT}
        if a.fake:
            push_fake(m)
        print(f"== {m}", flush=True)
        try:
            rows = run_on(m, REMOTE.replace("__CFG__", repr(cfg)), timeout * len(clis) + 180)
        except (RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
            rows = [{"cli": "*", "status": f"machine failed: {error}"}]
        report["results"][m] = rows
        for r in rows:
            extra = f"  {r.get('secs', '')}s rc={r.get('rc', '')}" if "secs" in r else ""
            if r.get("router"):
                ro = r["router"]
                extra += (f"  | {ro['requests']} requests, first byte {ro['first_byte_s']}s, "
                          f"prompt {ro['max_prompt_tokens'] or '?'} tok ({ro['max_request_kb']} KB), model time {ro['model_s']}s")
            if "account_tools" in r:
                extra += f"  | {r['tools_offered']} tools offered, account tools: {', '.join(r['account_tools']) or 'none'}"
            print(f"  {r['cli']:11} {r['status']}{extra}", flush=True)
            if r.get("status") == "FAIL":
                for line in r.get("tail", [])[-4:]:
                    print(f"      | {line}")
    out = Path.home() / "bench-data" / "lab-cli-smoke" / f"{stamp}-{report['mode']}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1) + "\n")
    passed = sum(1 for rows in report["results"].values() for r in rows if r.get("status") == "pass")
    ran = sum(1 for rows in report["results"].values() for r in rows if r.get("status") in ("pass", "FAIL"))
    print(f"\n{passed} of {ran} passed ({report['mode']}, {a.model}); saved {out}")


if __name__ == "__main__":
    main()
