#!/usr/bin/env python3
"""Runs inside the harness container (standard library only), as the container's command after the image's
entrypoint has started the virtual display. Reads /run/bench-runner/run.json written by runner/run.py:

  1. starts relay.py (loopback 18080 -> egress proxy socket, 18081 -> model forward socket,
     8188 -> comfy socket when that socket was created, 18082 -> voice socket when
     that socket was created);
  2. copies the harness's login from the read-only /run/bench-cred/<n> mounts into its tmpfs config folders
     (umask 077), or loads one variable from an env file ("env:NAME" destinations);
  3. copies the run's non-secret config files into place;
  4. for OpenCode: feeds its own stdin (the one exported credential) to the CLI's import command;
  5. prints the CLI version, then runs the CLI in /work with the prompt, a wall-clock budget, and the process
     group killed at the deadline (SIGTERM, then SIGKILL after 20 s).
Status lines start with "__BENCH__ <nonce> " followed by JSON, so the runner can tell them from harness output.
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import time

CTL = "/run/bench-runner"
CRED = "/run/bench-cred"


def status(cfg, **fields):
    print(f"__BENCH__ {cfg['nonce']} {json.dumps(fields)}", flush=True)


def env_file_value(path, name):
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line.startswith("export "):
                line = line[7:].strip()
            key, sep, value = line.partition("=")
            if sep and key.strip() == name:
                return value.strip().strip("'\"")
    return None


def main():
    cfg = json.load(open(f"{CTL}/run.json"))
    os.umask(0o077)
    env = dict(os.environ)
    env.update(cfg["env"])
    relay = subprocess.Popen([sys.executable, f"{CTL}/relay.py", "18080=/run/bench-net/proxy.sock",
                              "18081=/run/bench-net/model.sock", "8188=/run/bench-net/comfy.sock",
                              "18082=/run/bench-net/voice.sock"],
                             stdin=subprocess.DEVNULL)
    for _ in range(100):
        if os.path.exists("/tmp/bench-relay.ready"):
            break
        time.sleep(0.05)
    for index, dest in cfg["creds"]:
        src = f"{CRED}/{index}"
        if dest.startswith("env:"):
            value = env_file_value(src, dest[4:])
            if value is None:
                status(cfg, error=f"credential file has no {dest[4:]}")
                sys.exit(3)
            env[dest[4:]] = value
        elif os.path.isdir(src):
            shutil.copytree(src, dest, dirs_exist_ok=True, copy_function=shutil.copyfile)
            try:
                os.chmod(dest, 0o700)
                for r, ds, fs in os.walk(dest):
                    rel_r = os.path.relpath(r, dest)
                    for d in ds:
                        os.chmod(os.path.join(r, d), 0o700)
                    for f in fs:
                        sp = os.path.join(src, rel_r, f) if rel_r != "." else os.path.join(src, f)
                        dp = os.path.join(r, f)
                        is_exec = os.path.exists(sp) and bool(os.stat(sp).st_mode & 0o111)
                        os.chmod(dp, 0o700 if is_exec else 0o600)
            except OSError:
                pass
        else:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copyfile(src, dest)
            try:
                is_exec = bool(os.stat(src).st_mode & 0o111)
                os.chmod(dest, 0o700 if is_exec else 0o600)
            except OSError:
                pass
    for name, dest in cfg["installs"]:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(f"{CTL}/{name}", dest)
    if cfg.get("cred_import"):
        code = subprocess.run(cfg["cred_import"], stdin=sys.stdin, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, env=env, cwd="/work").returncode
        status(cfg, cred_import_exit=code)
        if code:
            sys.exit(3)
    try:
        version = subprocess.run(cfg["version_cmd"], capture_output=True, text=True, env=env, timeout=60)
        status(cfg, version=(version.stdout or version.stderr).strip()[:200])
    except (OSError, subprocess.TimeoutExpired) as error:
        status(cfg, version=None, version_error=str(error)[:200])
    prompt = open(f"{CTL}/prompt.md", "rb").read()
    argv = [prompt.decode() if a == "{PROMPT_TEXT}" else a for a in cfg["argv"]]
    stdin = open(f"{CTL}/prompt.md", "rb") if cfg["prompt_on_stdin"] else subprocess.DEVNULL
    started = time.time()
    status(cfg, harness_started=started)
    proc = subprocess.Popen(argv, stdin=stdin, stdout=None, stderr=subprocess.STDOUT, env=env, cwd="/work",
                            start_new_session=True)
    timed_out = False
    try:
        code = proc.wait(timeout=cfg["budget_s"])
    except subprocess.TimeoutExpired:
        timed_out = True
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            code = proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            code = proc.wait()
    try:  # stray background processes the agent left behind
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        pass
    status(cfg, exit=code, timed_out=timed_out, seconds=round(time.time() - started, 1))
    relay.terminate()


if __name__ == "__main__":
    main()
