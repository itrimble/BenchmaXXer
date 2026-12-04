"""Private, explicitly opened SSH terminals for the loopback dashboard."""
import base64
import fcntl
import os
import pty
import re
import secrets
import json
import struct
import subprocess
import termios
import threading

import fleet

MAX_BUFFER = 1024 * 1024
MAX_INPUT = 2048

PREVIEW = r'''import base64, json, os, stat, sys
path = base64.urlsafe_b64decode(sys.argv[1]).decode("utf-8")
path = os.path.expanduser(path)
fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
try:
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_size > 1048576:
        raise ValueError("Preview requires a regular file under 1 MiB")
    data = b""
    while len(data) <= 1048576:
        chunk = os.read(fd, min(65536, 1048577 - len(data)))
        if not chunk: break
        data += chunk
    if len(data) > 1048576: raise ValueError("File grew beyond 1 MiB")
    print(json.dumps({"data": base64.b64encode(data).decode("ascii")}))
finally:
    os.close(fd)
'''


def grok_models(host):
    """Read only valid lab model IDs and launch keys from this host's Grok configuration."""
    script = """import json, pathlib, tomllib
cfg = tomllib.loads((pathlib.Path.home()/'.grok/config.toml').read_text())
print(json.dumps({v['model']: k for k, v in cfg.get('model', {}).items()
                  if isinstance(v, dict) and v.get('base_url', '').rstrip('/') == 'http://127.0.0.1:18150/v1'
                  and isinstance(v.get('model'), str)}))"""
    rows = json.loads(fleet.ssh(host, "python3 -", stdin=script, timeout=8))
    safe = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}")
    return {model: key for model, key in rows.items() if safe.fullmatch(model) and safe.fullmatch(key)}


class Session:
    def __init__(self, host, cols, rows, program="shell", model=None):
        if program not in ("shell", "opencode", "claude", "grok", "deepseek", "minimax"):
            raise ValueError("Unknown terminal program.")
        if model is not None and (program not in ("opencode", "grok") or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", str(model))):
            raise ValueError("Invalid terminal model.")
        self.lock = threading.Lock()
        self.data = bytearray()
        self.offset = 0
        self.closed = False
        self.fd, slave = pty.openpty()
        try:
            self.resize(cols, rows)
            env = {**os.environ, "TERM": "xterm-256color", "COLORTERM": "truecolor"}
            argv = ["ssh", "-tt", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6",
                    "-o", "ControlMaster=no", "-o", "ControlPath=none", host]
            keys_env = ('set -a; for f in "$HOME/.config/agent-keys/"*.env; do [ -r "$f" ] && . "$f"; done; set +a; ')
            harness_map = {
                "opencode": "exec opencode",
                "claude": "exec claude",
                "grok": keys_env + "exec grok",
                "deepseek": "exec dsh dsh-tui",
                "minimax": "exec mise exec -- mcode",
            }
            if program == "opencode" and model:
                harness_map["opencode"] = f"LAB_MODEL={model} exec opencode-lab mini"
            if program == "grok" and model:
                key = grok_models(host).get(model)
                if not key:
                    raise ValueError("That model is not configured for Grok.")
                harness_map["grok"] = f"LAB_MODEL={key} exec grok-lab"
            harness = harness_map.get(program)
            if harness:
                argv.append('export PATH="$HOME/.local/share/mise/shims:$HOME/.local/bin:$PATH"; ' + harness)
            self.process = subprocess.Popen(
                argv,
                stdin=slave, stdout=slave, stderr=slave, env=env, start_new_session=True, close_fds=True)
        except Exception:
            os.close(self.fd)
            raise
        finally:
            os.close(slave)
        threading.Thread(target=self._read, daemon=True).start()

    def resize(self, cols, rows):
        cols, rows = int(cols), int(rows)
        if not (20 <= cols <= 500 and 5 <= rows <= 200):
            raise ValueError("Invalid terminal size.")
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def _read(self):
        try:
            while True:
                chunk = os.read(self.fd, 65536)
                if not chunk:
                    break
                with self.lock:
                    self.data.extend(chunk)
                    extra = max(0, len(self.data) - MAX_BUFFER)
                    if extra:
                        del self.data[:extra]
                        self.offset += extra
        except OSError:
            pass
        finally:
            with self.lock:
                self.closed = True
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.process.wait()

    def poll(self, cursor):
        cursor = int(cursor)
        with self.lock:
            end = self.offset + len(self.data)
            if cursor < 0 or cursor > end:
                raise ValueError("Invalid terminal cursor.")
            truncated = cursor < self.offset
            start = max(cursor, self.offset)
            data = bytes(self.data[start - self.offset:])
            return {"data": base64.b64encode(data).decode("ascii"), "cursor": end,
                    "truncated": truncated, "closed": self.closed}

    def write(self, data):
        if not isinstance(data, str) or len(data.encode("utf-8")) > MAX_INPUT:
            raise ValueError("Terminal input too large.")
        os.write(self.fd, data.encode("utf-8"))

    def close(self):
        self.process.terminate()


class Terminals:
    def __init__(self, hosts):
        self.hosts = set(hosts)
        self.sessions = {}
        self.lock = threading.Lock()

    def dispatch(self, action, payload):
        if action == "preview":
            host = fleet.check_name(payload.get("host"), "host")
            path = payload.get("path")
            if host not in self.hosts or not isinstance(path, str) or not path or len(path) > 1024 or "\x00" in path:
                raise ValueError("Invalid host or path.")
            encoded = base64.urlsafe_b64encode(path.encode()).decode()
            import shlex
            result = fleet.ssh(host, "python3 -c " + shlex.quote(PREVIEW) + " " + shlex.quote(encoded), timeout=15)
            return json.loads(result)
        if action == "open":
            host = fleet.check_name(payload.get("host"), "host")
            if host not in self.hosts:
                raise ValueError("Unknown host.")
            program = payload.get("program", "shell")
            model = payload.get("model")
            if program not in ("shell", "opencode", "claude", "grok", "deepseek", "minimax"):
                raise ValueError("Unknown terminal program.")
            if model is not None and (program not in ("opencode", "grok") or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", str(model))):
                raise ValueError("Invalid terminal model.")
            with self.lock:
                if len(self.sessions) >= 12:
                    raise ValueError("Terminal session limit reached.")
                session = Session(host, payload.get("cols"), payload.get("rows"), program, model)
                token = secrets.token_urlsafe(32)
                self.sessions[token] = session
            return {"session": token}
        token = payload.get("session")
        with self.lock:
            session = self.sessions.get(token) if isinstance(token, str) else None
        if session is None:
            raise ValueError("Unknown terminal session.")
        if action == "poll":
            return session.poll(payload.get("cursor", 0))
        if action == "input":
            session.write(payload.get("data"))
        elif action == "resize":
            session.resize(payload.get("cols"), payload.get("rows"))
        elif action == "close":
            session.close()
            with self.lock:
                self.sessions.pop(token, None)
        else:
            raise ValueError("Unknown terminal action.")
        return {"ok": True}
