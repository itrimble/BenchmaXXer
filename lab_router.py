#!/usr/bin/env python3
"""lab-router: one stable OpenAI-compatible endpoint for everyday coding against whatever the lab is serving.

Listens on 127.0.0.1:18150 only. GET /v1/models lists the models running right now on strix1 and strix2 (llama.cpp
presets, Halogen, libstrix, StrixFold), as probe_host.py sees them. POST /v1/chat/completions, /v1/responses and
/v1/messages (OpenAI Chat, OpenAI Responses for Codex, Anthropic Messages) go to the server for the requested model: on this box over loopback, on
the other box through `ssh -W 127.0.0.1:PORT HOST`, the same dial the runner's egress gate uses. Nothing listens on
any address but 127.0.0.1, and the router never loads or unloads a model: if the model is not running it says so.

Benchmarks come first. While a benchmark runs anywhere (a runner or matrix holds a box's GPU lock, or a bench-run
container is up), a request is refused with 503 unless the box serving the model is in coding mode ("regular",
set in the dashboard's Machine Mode dialog, which also pauses that box's benchmarks). The response streams back
byte for byte; there is no read timeout, because a long agent turn can think for minutes.

  python3 lab_router.py [--port 18150] [--hosts strix1 strix2]   (installed copy: needs lab_router_peer.sh and
                                                                 probe_host.py beside it on every box)
"""
import argparse
import json
import re
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOOPBACK = "127.0.0.1"
PORT = 18150
CACHE_S = 15
IDLE_OWNERS = ("", "strixfold")   # StrixFold holds both locks while it serves; its runs show up as bench containers
# every engine here (llama.cpp b12779, Halogen 0.21, libstrix/vLLM, StrixFold) serves Chat Completions, Responses and
# Anthropic Messages, so the router passes each through unchanged; nothing is translated.
ROUTES = ("/v1/chat/completions", "/v1/completions", "/v1/embeddings", "/v1/responses", "/v1/responses/input_tokens",
          "/v1/messages", "/v1/messages/count_tokens")
CONTROL = Path.home() / ".cache" / "lab-router"
# ServerAlive: a connection whose other end stopped answering is dropped after about a minute instead of hanging,
# so a request (and any lock its connection holds on a box) cannot outlive a dead network path.
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ControlMaster=auto",
       "-o", f"ControlPath={CONTROL}/%C", "-o", "ControlPersist=300",
       "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4"]
PEER = "sh ~/.local/share/lab-router/lab_router_peer.sh"   # probe | state; see lab_router_peer.sh
# strix1's own key has a passphrase, so its router uses a key of its own, restricted on strix2 to lab_router_peer.sh
# and to the model ports (scripts/lab-agents.py peer-key). Elsewhere the machine's usual key is used.
KEY = Path.home() / ".ssh" / "lab-router_ed25519"


def ssh_base():
    return SSH + (["-i", str(KEY), "-o", "IdentitiesOnly=yes"] if KEY.exists() else [])


def local_name():
    return socket.gethostname().split(".")[0].lower()


def run_on(host, cmd, stdin=None, timeout=30):
    """A shell command on `host`; on this machine itself without SSH."""
    argv = ["bash", "-c", cmd] if host == local_name() else ssh_base() + [host, cmd]
    r = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout)
    if r.returncode == 255 or (r.returncode and not r.stdout.strip()):   # 255: ssh itself failed (no key, no route)
        last = (r.stderr.strip().splitlines() or ["exit %d" % r.returncode])[-1]
        last = re.sub(r"\S*@?\b\d{1,3}(\.\d{1,3}){3}\b:?|\[?[0-9a-f]*:[0-9a-f:]+%?\w*\]?:", "", last).strip()  # no addresses
        raise OSError(f"{host}: {last[:160]}")
    return r.stdout


def parse_state(text):
    """{"lock": owner, "lock_raw", "model_host": from the lock (None: unknown), "bench": [containers]} from the peer."""
    state = {"lock": "", "lock_raw": "", "model_host": None, "bench": []}
    for line in text.splitlines():
        if line.startswith("LOCK "):
            raw = line[5:].strip()
            state["lock_raw"] = raw
            try:
                body = json.loads(raw) if raw.startswith("{") else {}
                state["lock"] = str(body.get("owner") or "")
                mh = body.get("model_host")
                state["model_host"] = mh if isinstance(mh, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,31}", mh) else None
            except ValueError:
                state["lock"] = "unknown"
        elif line.startswith("BENCH "):
            state["bench"] = line[6:].split()
    return state


def models_from_probe(host, probe):
    """[{id, host, port, ctx, engine}] for every running server in one probe_host.py report."""
    out = []
    for s in probe.get("servers") or []:
        if s.get("state") == "running" and s.get("port"):
            out.append({"id": str(s.get("model")), "host": host, "port": int(s["port"]), "ctx": s.get("ctx"), "engine": "llama.cpp"})
    for s in probe.get("extra_servers") or []:
        if s.get("state") == "running" and s.get("port"):
            out.append({"id": str(s.get("model")), "host": host, "port": int(s["port"]), "ctx": s.get("ctx"),
                        "engine": (s.get("engine") or {}).get("name") or "server"})
    return out


class Fleet:
    """Running models and box state, refreshed at most every CACHE_S seconds."""

    def __init__(self, hosts):
        self.hosts = hosts
        self.lock = threading.Lock()
        self.ts, self.data = 0.0, {"models": [], "boxes": {}}

    def snapshot(self, force=False):
        with self.lock:
            if not force and time.time() - self.ts < CACHE_S:
                return self.data
            models, boxes = [], {}
            for host in self.hosts:
                try:
                    probe = json.loads(run_on(host, f"{PEER} probe", timeout=40))
                    state = parse_state(run_on(host, f"{PEER} state", timeout=20))
                    boxes[host] = {"online": True, "mode": probe.get("mode") or "", **state}
                    models += models_from_probe(host, probe)
                except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                    boxes[host] = {"online": False, "error": f"{type(error).__name__}: {error}"[:200]}
            self.ts, self.data = time.time(), {"models": models, "boxes": boxes}
            return self.data


def benchmark_busy(boxes):
    """Hosts where a benchmark container runs or automated work (a runner, a matrix, a timing script) holds the GPU."""
    return [host for host, box in boxes.items() if box.get("bench") or (box.get("lock") or "") not in IDLE_OWNERS]


def boxes_in_use(boxes):
    """The boxes running benchmarks are using: each busy box, plus the box its lock says serves the model. A lock
    that does not say (a matrix, an older runner, a timing script) may be dialing any box, so it counts as all."""
    used = set()
    for host in benchmark_busy(boxes):
        used.add(host)
        mh = boxes[host].get("model_host")
        if mh:
            used.add(mh)
        else:
            used.update(boxes)
    return used


def pick(data, model):
    """(target or None, error text). Exact id, then a unique prefix (e.g. "halogen" for halogen-qwen3.8-flash-next)."""
    models = data["models"]
    hits = [m for m in models if m["id"] == model] or [m for m in models if m["id"].startswith(model or "\0")]
    if not hits:
        running = ", ".join(sorted({m["id"] for m in models})) or "none"
        down = [h for h, b in data["boxes"].items() if not b.get("online")]
        unseen = f"; this router cannot reach {', '.join(down)} ({data['boxes'][down[0]].get('error', '')})" if down else ""
        return None, f"model {model!r} is not running on the lab (running now: {running}{unseen}); load it in the dashboard"
    if len(hits) > 1 and len({m["id"] for m in hits}) > 1:
        return None, f"model {model!r} is ambiguous: {', '.join(sorted({m['id'] for m in hits}))}"
    target = hits[0]
    busy = benchmark_busy(data["boxes"])
    if target["host"] in boxes_in_use(data["boxes"]) and data["boxes"].get(target["host"], {}).get("mode") != "regular":
        return None, (f"benchmarks are running on {', '.join(busy)} and using {target['host']}; switch {target['host']} "
                      f"to coding mode in the dashboard (Machine Mode) to use {target['id']} now")
    return target, ""


def open_upstream(target):
    """A (send, recv, close) triple to the model server: TCP on this box, ssh -W to the other."""
    if target["host"] == local_name():
        sock = socket.create_connection((LOOPBACK, target["port"]), timeout=20)
        sock.settimeout(None)
        return sock.sendall, lambda: sock.recv(65536), sock.close
    proc = subprocess.Popen(ssh_base() + ["-W", f"{LOOPBACK}:{int(target['port'])}", target["host"]],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)

    def send(data):
        proc.stdin.write(data)
        proc.stdin.flush()

    def close():
        for f in (proc.stdin, proc.stdout):
            try:
                f.close()
            except OSError:
                pass
        proc.terminate()
    return send, lambda: proc.stdout.read(65536), close   # unbuffered pipe: read() returns what has arrived


# ---- what is in flight, and a log of every request (time to first token, total time, prompt size) -------------

LOG_PATH = Path.home() / ".local" / "state" / "lab-router" / "requests.jsonl"
LOG_MAX = 20 * 2**20   # rotated to requests.jsonl.1 past 20 MiB
CLIENTS = ("codex", "opencode", "claude", "grok", "hermes", "qwen", "pi", "crush", "curl", "python")


def client_of(headers):
    """The coding tool behind a request, from its User-Agent (codex_exec/0.172, opencode/2.4.2, claude-cli/...)."""
    ua = (headers.get("User-Agent") or "").lower()
    return next((c for c in CLIENTS if c in ua), (ua.split("/")[0].split(" ")[0] or "unknown")[:24])


class Flights:
    """Requests this router is forwarding right now, per model. A second session's request is not refused (a CLI's own
    side requests run in parallel with its main turn, so refusing would break them); it is shown here, in
    `lab-status`, and its wait is logged as queued_behind."""

    def __init__(self):
        self.lock, self.now, self.seq = threading.Lock(), {}, 0

    def start(self, model, host, client, path):
        with self.lock:
            self.seq += 1
            ahead = [f for f in self.now.values() if f["model"] == model]
            self.now[self.seq] = {"model": model, "host": host, "client": client, "path": path, "since": time.time()}
            return self.seq, ahead

    def end(self, key):
        with self.lock:
            self.now.pop(key, None)

    def snapshot(self):
        with self.lock:
            return [dict(f, age_s=round(time.time() - f["since"], 1)) for f in self.now.values()]


USAGE = re.compile(rb'"(prompt_tokens|input_tokens|completion_tokens|output_tokens)"\s*:\s*(\d+)')


def usage_of(tail):
    """Token counts the model server reported, from the last bytes of its reply (the final stream chunk or the body)."""
    got = {}
    for key, num in USAGE.findall(tail):
        name = {"input_tokens": "prompt_tokens", "output_tokens": "completion_tokens"}.get(key.decode(), key.decode())
        got[name] = int(num)   # the last report wins: Anthropic streams send input tokens first, output tokens last
    return got


def log_request(entry):
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > LOG_MAX:
            LOG_PATH.replace(LOG_PATH.with_suffix(".jsonl.1"))
        with open(LOG_PATH, "a") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass   # the log never stops a request


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "lab-router"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

    def _json(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _error(self, code, text):
        self._json(code, {"error": {"message": text, "type": "lab_router", "code": code}})

    def _foreign(self):
        """A browser page must not reach the router: refuse a Host that is not this loopback port (DNS rebinding)
        and any request that carries an Origin (CLIs send none). Returns the refusal text, or ""."""
        port = self.server.server_address[1]
        if (self.headers.get("Host") or "") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return "Host must be 127.0.0.1 or localhost on this port"
        if self.headers.get("Origin"):
            return "requests from web pages are refused"
        return ""

    def do_GET(self):
        if (why := self._foreign()):
            return self._error(403, why)
        path = self.path.split("?", 1)[0]
        if path == "/v1/models":
            data = self.server.fleet.snapshot()
            items = [{"id": m["id"], "object": "model", "owned_by": f"{m['host']} ({m['engine']})",
                      "context_length": m["ctx"]} for m in data["models"]]
            return self._json(200, {"object": "list", "data": items})
        if path == "/health":
            data = self.server.fleet.snapshot("force" in self.path)
            return self._json(200, {"boxes": data["boxes"], "models": data["models"], "busy": benchmark_busy(data["boxes"]),
                                    "in_use": sorted(boxes_in_use(data["boxes"])), "in_flight": self.server.flights.snapshot()})
        self._error(404, "lab-router serves GET /v1/models, GET /health and POST " + ", ".join(ROUTES))

    def do_POST(self):
        if (why := self._foreign()):
            return self._error(403, why)
        if not (self.headers.get("Content-Type") or "").lower().startswith("application/json"):
            return self._error(415, "Content-Type must be application/json")
        path = self.path.split("?", 1)[0]
        if path not in ROUTES:
            return self._error(404, f"{path} is not served here: " + ", ".join(ROUTES))
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return self._error(400, "request body is not JSON")
        target, problem = pick(self.server.fleet.snapshot(), str(payload.get("model") or ""))
        if not target:
            return self._error(503 if "benchmarks" in problem else 404, problem)
        payload["model"] = target["id"]
        body = json.dumps(payload).encode()
        head = [f"POST {path} HTTP/1.1", f"Host: {LOOPBACK}:{target['port']}", "Content-Type: application/json",
                f"Content-Length: {len(body)}", "Connection: close"]
        for name in ("Accept", "anthropic-version", "anthropic-beta", "OpenAI-Beta"):
            if self.headers.get(name):
                head.append(f"{name}: {self.headers[name]}")
        client = client_of(self.headers)
        key, ahead = self.server.flights.start(target["id"], target["host"], client, path)
        t0, first, status, tail, sent = time.time(), None, None, b"", 0
        try:
            try:
                send, recv, close = open_upstream(target)
            except OSError as error:
                status = 502
                return self._error(502, f"cannot reach {target['id']} on {target['host']}: {error}")
            try:
                send(("\r\n".join(head) + "\r\n\r\n").encode() + body)
                self.close_connection = True
                while True:   # the upstream response, status line and all, byte for byte (streams stay streams)
                    chunk = recv()
                    if not chunk:
                        break
                    if first is None:
                        first = time.time()
                        m = re.match(rb"HTTP/1\.[01] (\d{3})", chunk)
                        status = int(m.group(1)) if m else None
                    self.wfile.write(chunk)
                    self.wfile.flush()
                    sent += len(chunk)
                    tail = (tail + chunk)[-16384:]
            except (BrokenPipeError, ConnectionResetError):
                status = status or 499
            finally:
                close()
        finally:
            self.server.flights.end(key)
            log_request({"t": round(t0, 1), "client": client, "model": target["id"], "host": target["host"], "path": path,
                         "stream": bool(payload.get("stream")), "request_bytes": len(body), "status": status,
                         "first_byte_s": round(first - t0, 2) if first else None, "total_s": round(time.time() - t0, 2),
                         "reply_bytes": sent, "queued_behind": [f["client"] for f in ahead], **usage_of(tail)})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--hosts", nargs="+", default=["strix1", "strix2"])
    a = ap.parse_args()
    CONTROL.mkdir(parents=True, exist_ok=True)
    CONTROL.chmod(0o700)
    server = ThreadingHTTPServer((LOOPBACK, a.port), Handler)
    server.daemon_threads = True
    server.fleet = Fleet(a.hosts)
    server.flights = Flights()
    sys.stderr.write(f"lab-router on http://{LOOPBACK}:{a.port}/v1 for {', '.join(a.hosts)}\n")
    server.serve_forever()


if __name__ == "__main__":
    main()
