"""Run scripts on a model host (over the shared SSH connection fleet.py uses, or locally on the host itself), move
files with tar, and hold the host's GPU lock (convention documented in runner/state.py)."""
import io
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import fleet  # noqa: E402  (check_name and the SSH control socket; fleet.py is not modified here)

SSH_DROP = re.compile(rb"Connection (closed|reset|timed out)|kex_exchange_identification|Broken pipe")
LOCK_SCRIPT = r'''
L="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/bench-gpu.lock"
exec 9<>"$L" || exit 70
if ! flock -n 9; then printf 'BUSY %s\n' "$(head -c 600 "$L" | tr '\n' ' ')"; exit 75; fi
printf '%s\n' "$BODY" | sed "s/\"host_pid\": 0/\"host_pid\": $$/" > "$L"
echo LOCKED
cat > /dev/null
: > "$L"
'''


class Host:
    def __init__(self, name):
        self.name = fleet.check_name(name, "host")
        self.local = self.name == socket.gethostname().split(".")[0].lower()

    def argv(self, script):
        if self.local:
            return ["bash", "-c", script]
        fleet.CONTROL.mkdir(mode=0o700, exist_ok=True)
        return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ControlMaster=auto",
                "-o", f"ControlPath={fleet.CONTROL}/%C", "-o", "ControlPersist=300", "-o", "ServerAliveInterval=15",
                "-o", "ServerAliveCountMax=8", self.name, "bash -c " + shlex.quote(script)]

    def run(self, script, input=None, timeout=120, check=True, retries=4):
        """Run a script and capture its output. SSH connection drops (exit 255 with "Connection closed/reset",
        seen on strix2 under load) are retried; only use this for idempotent scripts."""
        for attempt in range(retries + 1):
            result = subprocess.run(self.argv(script), input=input, capture_output=True, timeout=timeout)
            if not (result.returncode == 255 and not self.local and SSH_DROP.search(result.stderr or b"")):
                break
            time.sleep(3 * (attempt + 1))
        if check and result.returncode:
            detail = (result.stderr or result.stdout).decode("utf-8", "replace").strip().splitlines()
            raise OSError(f"{self.name}: " + " ".join(detail[-6:] or [f"exit {result.returncode}"]))
        return result

    def text(self, script, **kw):
        return self.run(script, **kw).stdout.decode("utf-8", "replace")

    def popen(self, script, stdin=subprocess.DEVNULL):
        return subprocess.Popen(self.argv(script), stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                start_new_session=True)

    def push(self, files, remote_dir, timeout=300):
        """files: {relative path: bytes or local Path}. Extracted under remote_dir (a shell word, may use $HOME)."""
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            for rel, data in sorted(files.items()):
                src_path = data if isinstance(data, Path) else None
                if src_path is not None:
                    data = src_path.read_bytes()
                info = tarfile.TarInfo(rel)
                info.size, info.mtime = len(data), int(time.time())
                is_exec = rel.endswith((".sh", ".py")) or (src_path is not None and os.access(src_path, os.X_OK))
                info.mode = 0o755 if is_exec else 0o644
                tar.addfile(info, io.BytesIO(data))
        self.run(f'mkdir -p {remote_dir} && tar -xzf - -C {remote_dir}', input=buf.getvalue(), timeout=timeout)

    def pull_tar(self, remote_dir, local_file, timeout=1800):
        with open(local_file, "wb") as out:
            proc = subprocess.run(self.argv(f"tar -C {remote_dir} -czf - ."), stdout=out,
                                  stderr=subprocess.PIPE, timeout=timeout)
        if proc.returncode:
            raise OSError(f"{self.name}: tar failed: {proc.stderr.decode('utf-8', 'replace')[-300:]}")


class GpuLock:
    """Holds $XDG_RUNTIME_DIR/bench-gpu.lock on a host through a long-lived shell (see runner/state.py)."""

    def __init__(self, host, run_id, model_host=None):
        """model_host: the box whose model server the work dials, written into the lock so lab_router can let coding
        traffic reach the other box. None (a matrix, which may dial either box) means "assume both"."""
        self.host, self.run_id, self.model_host, self.proc = host, run_id, model_host, None

    def try_acquire(self):
        """True when locked; otherwise returns the holder's description (str)."""
        body = json.dumps({"owner": "runner", "run_id": self.run_id, "pid": os.getpid(), "host_pid": 0,
                           "controller": socket.gethostname(), "started": time.time(), "model_host": self.model_host})
        script = f"BODY={shlex.quote(body)}\n" + LOCK_SCRIPT
        proc = subprocess.Popen(self.host.argv(script), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, start_new_session=True)
        line = proc.stdout.readline().decode("utf-8", "replace").strip()
        if line == "LOCKED":
            self.proc = proc
            return True
        proc.stdin.close()
        proc.wait(timeout=30)
        if line.startswith("BUSY"):
            return line[5:].strip() or "another process (no body)"
        err = proc.stderr.read().decode("utf-8", "replace").strip()
        if proc.returncode == 255 and SSH_DROP.search(err.encode()):
            return f"SSH to {self.host.name} dropped ({err[-80:]}); retrying"
        raise OSError(f"{self.host.name}: cannot take the GPU lock: {line or err or proc.returncode}")

    def release(self):
        if self.proc:
            try:
                self.proc.stdin.close()
                self.proc.wait(timeout=30)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.kill()
            self.proc = None
