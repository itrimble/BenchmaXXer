#!/usr/bin/env python3
"""Egress gate for one benchmark run. Runs on the model host (standard library only), outside the container.

The harness container has --network=none: no interfaces except its own loopback, no DNS, no route anywhere. Its only
way out is Unix sockets in a per-run folder that is bind-mounted into the container:

  proxy.sock  an HTTP CONNECT proxy that admits only TLS (port 443) to the allowlisted host names of that harness's
              provider (exact names, or ".suffix" for subdomains). Names are resolved here, on the host, and a name
              that resolves to a loopback, private, link-local or otherwise non-global address is refused, so the
              allowlist cannot be turned against the LAN, the tailnet or the host's own services. Plain HTTP,
              other ports and other names get 403.
  model.sock  a raw TCP forward to exactly one host-loopback port: the llama-server the run asked for
              (127.0.0.1:18083-18099, StrixFold 18100, Halogen 18102, libstrix 18130). Nothing else on the host is reachable. When
              --stream-log is given, a passive non-blocking tap copies OpenAI-compatible SSE response deltas
              (reasoning_content, content, tool_calls) into a bounded JSONL file without mutating or delaying the
              forwarded bytes. With --model-host NAME, and only when NAME is a different machine, the forward is
              `ssh -W 127.0.0.1:PORT NAME` (no remote shell, no listen, no address other than 127.0.0.1). The same
              machine stays a direct loopback connect.
  comfy.sock  (optional, --comfy-port 8188) a raw TCP forward to 127.0.0.1:8188 only. No other port is accepted.
              ComfyUI is never dialed through --model-host.

  search.sock (optional, --search PROVIDER) the run's search gateway (runner/searchgate.py): web_search and web_fetch
              calls from the in-container MCP server, answered with this host's provider keys under per-run caps.
              The container connects to it directly (no relay); the keys never leave this process.

Inside the container runner/relay.py exposes proxy.sock and model.sock as 127.0.0.1:18080 (proxy) and
127.0.0.1:18081 (model), and comfy.sock as 127.0.0.1:8188 when that socket exists. Every connection is logged
(time, kind, host:port, verdict), never payloads (except the opt-in local model SSE tap); search calls are
logged as "web_search <quoted query> <verdict>" / "web_fetch <url> <verdict>", never page text.

Usage: egress.py --dir SOCKDIR [--allow NAME ...] [--model-port PORT] [--model-host NAME] [--comfy-port 8188]
                 [--log FILE] [--stream-log FILE] [--max-seconds N]
                 [--search exa|brave|serper --search-state DIR [--search-max-searches N] [--search-max-fetches N]
                  [--search-shared-cache DIR] [--search-replay-only] [--search-keys DIR]]
"""
import argparse
import ipaddress
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time

try:   # on the host egress.py runs as ctl/egress.py with scrub.py beside it; in the repo it is runner.egress
    import scrub as _scrub_mod
except ImportError:
    try:
        from runner import scrub as _scrub_mod
    except ImportError:
        _scrub_mod = None

MODEL_PORTS = set(range(18083, 18100)) | {18100, 18102, 18130}  # llama-server 18083-18099, StrixFold 18100, Halogen 18102, libstrix 18130
MODEL_PORTS_TEXT = "model port outside 18083-18099, 18100 (StrixFold), 18102 (Halogen), 18130 (libstrix)"
COMFY_PORT = 8188
HEAD_MAX = 8192
STREAM_MAX_DEFAULT = 20 * 1024 * 1024  # 20 MiB hard cap on passive local token stream log
COALESCE_CHARS = 256
COALESCE_S = 0.15
LOOPBACK = "127.0.0.1"
# Same shape as fleet.NAME. This file stays standard-library only, so it does not import fleet.
NAME = re.compile(r"^[a-z0-9][a-z0-9.-]{0,40}$")


def log(fh, kind, target, verdict, limit=120):
    target = "".join(c if " " < c <= "~" else "?" for c in str(target))[:limit]
    verdict = "".join(c if " " <= c <= "~" else "?" for c in str(verdict))[:120]
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {kind} {target} {verdict}\n"
    with LOG_LOCK:
        fh.write(line)
        fh.flush()


LOG_LOCK = threading.Lock()


def _scrub(text):
    if _scrub_mod is not None:
        return _scrub_mod.scrub(text)
    return text


class StreamSink:
    """Bounded, thread-safe JSONL writer for coalesced local-model SSE token deltas."""

    def __init__(self, path, max_bytes=STREAM_MAX_DEFAULT):
        self.path = path
        self.max_bytes = max(1024, int(max_bytes))
        self.lock = threading.Lock()
        self.written = 0
        self.capped = False
        self.req_seq = 0
        try:
            self.fh = open(path, "a", encoding="utf-8", buffering=1)
            self.written = os.fstat(self.fh.fileno()).st_size
        except OSError:
            self.fh = None

    def next_req(self):
        with self.lock:
            self.req_seq += 1
            return self.req_seq

    def emit(self, obj):
        if self.fh is None or self.capped:
            return
        try:
            if isinstance(obj.get("d"), str):
                obj["d"] = _scrub(obj["d"])
            line = json.dumps(obj, ensure_ascii=False) + "\n"
            raw_len = len(line.encode("utf-8"))
            with self.lock:
                if self.capped:
                    return
                if self.written + raw_len > self.max_bytes:
                    self.capped = True
                    note = json.dumps({"t": round(time.time(), 3), "k": "capped", "max_bytes": self.max_bytes}) + "\n"
                    self.fh.write(note)
                    self.fh.flush()
                    return
                self.fh.write(line)
                self.fh.flush()
                self.written += raw_len
        except OSError:
            pass

    def close(self):
        with self.lock:
            if self.fh is not None:
                try:
                    self.fh.close()
                except OSError:
                    pass
                self.fh = None


class SseTap:
    """Passive parser for one HTTP/1.1 upstream -> client TCP stream from llama-server.

    Handles HTTP/1.1 keep-alive (multiple sequential responses), Transfer-Encoding: chunked, and Content-Length /
    EOF-delimited SSE responses. Never raises; callers always forward wire bytes before feeding copies here.
    """

    def __init__(self, sink):
        self.sink = sink
        self.req_id = sink.next_req()
        self.state = "headers"
        self.buf = b""
        self.chunked = False
        self.content_length = None
        self.body_remaining = None
        self.is_sse = False
        self.sse_buf = b""
        self.chunk_need = None  # None: reading chunk size line; int >= 0: reading chunk payload bytes
        self.pending_kind = None
        self.pending_tool = None
        self.pending_text = []
        self.pending_len = 0
        self.pending_at = 0.0

    def _flush_pending(self, force=False):
        if not self.pending_text:
            return
        if not force and self.pending_len < COALESCE_CHARS and (time.monotonic() - self.pending_at) < COALESCE_S:
            return
        obj = {"t": round(time.time(), 3), "req": self.req_id, "k": self.pending_kind, "d": "".join(self.pending_text)}
        if self.pending_tool:
            obj["tool"] = self.pending_tool
        self.sink.emit(obj)
        self.pending_text.clear()
        self.pending_len = 0
        self.pending_at = 0.0

    def _queue(self, kind, text, tool=None):
        if not text:
            return
        if self.pending_text and (self.pending_kind != kind or self.pending_tool != tool):
            self._flush_pending(force=True)
        if not self.pending_text:
            self.pending_kind = kind
            self.pending_tool = tool
            self.pending_at = time.monotonic()
        self.pending_text.append(text)
        self.pending_len += len(text)
        if "\n" in text or self.pending_len >= COALESCE_CHARS:
            self._flush_pending(force=True)

    def _on_sse_line(self, raw_line):
        line = raw_line.rstrip(b"\r").decode("utf-8", "replace")
        if not line.startswith("data:"):
            return
        payload = line[5:].strip()
        if not payload:
            return
        if payload == "[DONE]":
            self._flush_pending(force=True)
            self.sink.emit({"t": round(time.time(), 3), "req": self.req_id, "k": "done"})
            return
        try:
            obj = json.loads(payload)
        except ValueError:
            return
        if not isinstance(obj, dict):
            return
        choices = obj.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            delta = choices[0].get("delta")
            if isinstance(delta, dict):
                rc = delta.get("reasoning_content") or delta.get("reasoning")   # vLLM names it "reasoning"
                if isinstance(rc, str) and rc:
                    self._queue("think", rc)
                ct = delta.get("content")
                if isinstance(ct, str) and ct:
                    self._queue("text", ct)
                tcs = delta.get("tool_calls")
                if isinstance(tcs, list):
                    for tc in tcs:
                        if not isinstance(tc, dict):
                            continue
                        fn = tc.get("function") if isinstance(tc.get("function"), dict) else {}
                        name = fn.get("name") if isinstance(fn.get("name"), str) else None
                        args = fn.get("arguments") if isinstance(fn.get("arguments"), str) else ""
                        if name:
                            self._flush_pending(force=True)
                            self.sink.emit({"t": round(time.time(), 3), "req": self.req_id, "k": "tool_start", "tool": name[:80]})
                        if args:
                            self._queue("tool", args, tool=name[:80] if name else self.pending_tool)
            finish = choices[0].get("finish_reason")
            if isinstance(finish, str) and finish:
                self._flush_pending(force=True)
                ev = {"t": round(time.time(), 3), "req": self.req_id, "k": "finish", "reason": finish[:40]}
                timings = obj.get("timings")
                if isinstance(timings, dict):
                    for tk in ("prompt_per_second", "predicted_per_second", "prompt_n", "predicted_n"):
                        val = timings.get(tk)
                        if isinstance(val, (int, float)) and not isinstance(val, bool):
                            ev[tk] = round(val, 2) if isinstance(val, float) else val
                self.sink.emit(ev)
        elif isinstance(obj.get("timings"), dict):
            self._flush_pending(force=True)
            timings = obj["timings"]
            ev = {"t": round(time.time(), 3), "req": self.req_id, "k": "timings"}
            for tk in ("prompt_per_second", "predicted_per_second", "prompt_n", "predicted_n"):
                val = timings.get(tk)
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    ev[tk] = round(val, 2) if isinstance(val, float) else val
            self.sink.emit(ev)

    def _feed_body(self, data):
        if not self.is_sse or not data:
            return
        self.sse_buf += data
        while b"\n" in self.sse_buf:
            line, self.sse_buf = self.sse_buf.split(b"\n", 1)
            self._on_sse_line(line)
        self._flush_pending(force=False)

    def _reset_for_next_response(self):
        if self.is_sse:
            self._flush_pending(force=True)
            self.req_id = self.sink.next_req()
        self.state = "headers"
        self.chunked = False
        self.content_length = None
        self.body_remaining = None
        self.is_sse = False
        self.sse_buf = b""
        self.chunk_need = None

    def feed(self, data):
        if not data:
            return
        try:
            self.buf += data
            while self.buf:
                if self.state == "headers":
                    sep = self.buf.find(b"\r\n\r\n")
                    if sep < 0:
                        if len(self.buf) > 32768:
                            self.buf = b""
                        return
                    head = self.buf[:sep].decode("latin-1", "replace")
                    self.buf = self.buf[sep + 4:]
                    self.chunked = False
                    self.content_length = None
                    self.is_sse = False
                    for hline in head.split("\r\n")[1:]:
                        k, _, v = hline.partition(":")
                        kl, vl = k.strip().lower(), v.strip().lower()
                        if kl == "transfer-encoding" and "chunked" in vl:
                            self.chunked = True
                        elif kl == "content-length" and vl.isdigit():
                            self.content_length = int(vl)
                        elif kl == "content-type" and "text/event-stream" in vl:
                            self.is_sse = True
                    if self.chunked:
                        self.state = "chunked"
                        self.chunk_need = None
                    elif self.content_length is not None:
                        if self.content_length == 0:
                            self._reset_for_next_response()
                            continue
                        self.body_remaining = self.content_length
                        self.state = "fixed"
                    else:
                        self.state = "eof"
                elif self.state == "chunked":
                    if self.chunk_need is None:
                        nl = self.buf.find(b"\r\n")
                        if nl < 0:
                            return
                        size_str = self.buf[:nl].split(b";", 1)[0].strip()
                        self.buf = self.buf[nl + 2:]
                        try:
                            size = int(size_str, 16)
                        except ValueError:
                            self.state = "eof"
                            return
                        if size == 0:
                            self.state = "trailers"
                        else:
                            self.chunk_need = size
                    elif self.chunk_need > 0:
                        take = min(self.chunk_need, len(self.buf))
                        piece = self.buf[:take]
                        self.buf = self.buf[take:]
                        self.chunk_need -= take
                        self._feed_body(piece)
                    else:  # consume trailing \r\n after chunk payload
                        if len(self.buf) < 2:
                            return
                        self.buf = self.buf[2:]
                        self.chunk_need = None
                elif self.state == "trailers":
                    if self.buf.startswith(b"\r\n"):
                        self.buf = self.buf[2:]
                        self._reset_for_next_response()
                        continue
                    end = self.buf.find(b"\r\n\r\n")
                    if end < 0:
                        return
                    self.buf = self.buf[end + 4:]
                    self._reset_for_next_response()
                elif self.state == "fixed":
                    take = min(self.body_remaining, len(self.buf))
                    piece = self.buf[:take]
                    self.buf = self.buf[take:]
                    self.body_remaining -= take
                    self._feed_body(piece)
                    if self.body_remaining <= 0:
                        self._reset_for_next_response()
                else:  # eof-delimited
                    piece, self.buf = self.buf, b""
                    self._feed_body(piece)
        except Exception:
            pass

    def close(self):
        try:
            if self.sse_buf:
                self._on_sse_line(self.sse_buf)
                self.sse_buf = b""
            self._flush_pending(force=True)
        except Exception:
            pass


def allowed(name, allow):
    name = name.lower().rstrip(".")
    for rule in allow:
        rule = rule.lower()
        if rule.startswith("."):
            if name.endswith(rule) and len(name) > len(rule):
                return True
        elif name == rule:
            return True
    return False


def pipe(a, b, on_b_to_a=None, on_done=None):
    def one(src, dst, tap=None):
        try:
            while True:
                data = src.recv(65536)
                if not data:
                    break
                dst.sendall(data)
                if tap is not None:
                    try:
                        tap(data)
                    except Exception:
                        pass
        except OSError:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_WR)
            except OSError:
                pass
    t = threading.Thread(target=one, args=(b, a, on_b_to_a), daemon=True)
    t.start()
    one(a, b, None)
    t.join()
    if on_done is not None:
        try:
            on_done()
        except Exception:
            pass
    for s in (a, b):
        try:
            s.close()
        except OSError:
            pass


def read_head(conn):
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = conn.recv(4096)
        if not chunk:
            break
        data += chunk
        if len(data) > HEAD_MAX or not (data.startswith(b"CONNECT ") or b"CONNECT ".startswith(data)):
            break  # not a CONNECT request (e.g. raw TLS or plain HTTP): answer at once instead of waiting
    return data


def connect_global(host, port):
    """Connect to host:port only through addresses that are globally routable."""
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    last = None
    for family, socktype, proto, _, addr in infos:
        ip = ipaddress.ip_address(addr[0])
        if not ip.is_global:
            last = OSError(f"{host} resolves to non-global {ip}")
            continue
        s = socket.socket(family, socktype, proto)
        s.settimeout(20)
        try:
            s.connect(addr)
            s.settimeout(None)
            return s
        except OSError as error:
            last = error
            s.close()
    raise last or OSError(f"cannot resolve {host}")


def handle_proxy(conn, allow, fh):
    try:
        conn.settimeout(30)
        head = read_head(conn)
        first = head.split(b"\r\n", 1)[0].decode("latin-1", "replace")
        parts = first.split()
        if len(parts) != 3 or parts[0] != "CONNECT":
            log(fh, "proxy", first[:60] or "(no request line)", "denied:not-connect")
            conn.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return conn.close()
        host, _, port = parts[1].rpartition(":")
        host = host.strip("[]")
        if port != "443" or not allowed(host, allow):
            log(fh, "proxy", parts[1], "denied:not-allowlisted")
            conn.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return conn.close()
        try:
            upstream = connect_global(host, 443)
        except OSError as error:
            log(fh, "proxy", parts[1], f"failed:{type(error).__name__}")
            conn.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return conn.close()
        log(fh, "proxy", parts[1], "allowed")
        conn.settimeout(None)
        conn.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
        rest = head.split(b"\r\n\r\n", 1)[1] if b"\r\n\r\n" in head else b""
        if rest:
            upstream.sendall(rest)
        pipe(conn, upstream)
    except OSError:
        try:
            conn.close()
        except OSError:
            pass


def check_model_host(value):
    if not isinstance(value, str) or not NAME.match(value):
        raise ValueError("Invalid host.")
    return value


def local_host_name():
    return socket.gethostname().split(".")[0].lower()


def default_control_dir():
    raw = os.environ.get("BENCH_SSH_CONTROL")
    if raw:
        return os.path.expanduser(raw)
    return os.path.join(os.path.expanduser("~"), ".ssh", "bench-cm")


def ssh_w_argv(port, host, control):
    """ssh -W to 127.0.0.1:port on an SSH alias. No remote command, no listen, no other address."""
    host = check_model_host(host)
    if port not in MODEL_PORTS:
        raise ValueError(MODEL_PORTS_TEXT)
    target = f"{LOOPBACK}:{int(port)}"
    return ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "-o", "ControlMaster=auto",
            "-o", f"ControlPath={control}/%C", "-o", "ControlPersist=300", "-W", target, host]


def model_dial(port, model_host, local_name, control=None):
    """('tcp', '127.0.0.1', port) on this machine, or ('ssh-w', argv) to another host's loopback.

    An empty model host and a host equal to local_name are the direct connect. ssh -W is not used
    to dial this machine, and the -W target is never anything but 127.0.0.1.
    """
    if port not in MODEL_PORTS:
        raise ValueError(MODEL_PORTS_TEXT)
    if not model_host or model_host == local_name:
        return ("tcp", LOOPBACK, port)
    argv = ssh_w_argv(port, model_host, control or default_control_dir())
    forwarded = argv[argv.index("-W") + 1]
    if not forwarded.startswith(f"{LOOPBACK}:"):
        raise ValueError("model dial must target 127.0.0.1")
    return ("ssh-w", argv)


def dial_plan(kind, port, model_host, local_name, control=None):
    """ComfyUI stays on this host's 127.0.0.1:8188 even when the model is on the other machine."""
    if kind == "comfy":
        if port != COMFY_PORT:
            raise ValueError("comfy port must be 8188")
        return ("tcp", LOOPBACK, port)
    if kind != "model":
        raise ValueError(f"unknown forward {kind}")
    return model_dial(port, model_host, local_name, control)


def model_log_target(port, model_host, local_name):
    """Log text for a model forward. The host is an alias. No address other than 127.0.0.1."""
    if port not in MODEL_PORTS:
        raise ValueError(MODEL_PORTS_TEXT)
    if model_host and model_host != local_name:
        return f"{LOOPBACK}:{int(port)} via {check_model_host(model_host)}"
    return f"{LOOPBACK}:{int(port)}"


def handle_forward(conn, port, fh, kind, sink=None):
    try:
        upstream = socket.create_connection((LOOPBACK, port), timeout=20)
        upstream.settimeout(None)
    except OSError as error:
        log(fh, kind, f"{LOOPBACK}:{port}", f"failed:{type(error).__name__}")
        return conn.close()
    log(fh, kind, f"{LOOPBACK}:{port}", "allowed")
    tap = SseTap(sink) if (sink is not None and kind == "model") else None
    pipe(conn, upstream, on_b_to_a=(tap.feed if tap else None), on_done=(tap.close if tap else None))


def pipe_process(conn, proc, on_out=None, on_done=None):
    """Copy bytes between a socket and an ssh -W process. stderr is not part of the stream. on_out sees the model's
    bytes (the SSE tap) after they are forwarded; on_done runs once the stream ends. Neither can stop the copy."""
    def sock_to_proc():
        try:
            while True:
                data = conn.recv(65536)
                if not data:
                    break
                proc.stdin.write(data)
                proc.stdin.flush()
        except (OSError, ValueError):
            pass
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass

    def proc_to_sock():
        try:
            while True:
                data = proc.stdout.read1(65536) if hasattr(proc.stdout, "read1") else proc.stdout.read(65536)
                if not data:
                    break
                conn.sendall(data)
                if on_out is not None:
                    try:
                        on_out(data)
                    except Exception:
                        pass
        except OSError:
            pass
        finally:
            try:
                conn.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    thread = threading.Thread(target=proc_to_sock, daemon=True)
    thread.start()
    sock_to_proc()
    thread.join()
    try:
        conn.close()
    except OSError:
        pass
    if on_done is not None:
        try:
            on_done()
        except Exception:
            pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def handle_model(conn, port, model_host, local_name, fh, sink=None):
    target = f"{LOOPBACK}:{port}"
    try:
        target = model_log_target(port, model_host, local_name)
        plan = model_dial(port, model_host, local_name)
    except ValueError as error:
        log(fh, "model", target, f"denied:{error}")
        return conn.close()
    if plan[0] == "tcp":
        return handle_forward(conn, port, fh, "model", sink)
    argv = plan[1]
    control = default_control_dir()
    try:
        os.makedirs(control, mode=0o700, exist_ok=True)
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError as error:
        log(fh, "model", target, f"failed:{type(error).__name__}")
        return conn.close()
    log(fh, "model", target, "allowed")
    tap = SseTap(sink) if sink is not None else None
    pipe_process(conn, proc, on_out=(tap.feed if tap else None), on_done=(tap.close if tap else None))


def serve(path, handler):
    if os.path.exists(path):
        os.unlink(path)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    old = os.umask(0o077)
    try:
        srv.bind(path)
    finally:
        os.umask(old)
    srv.listen(64)

    def loop():
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            threading.Thread(target=handler, args=(conn,), daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()
    return srv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--allow", action="append", default=[])
    ap.add_argument("--model-port", type=int)
    ap.add_argument("--model-host", help="dial this SSH alias's 127.0.0.1 model port with ssh -W")
    ap.add_argument("--comfy-port", type=int)
    ap.add_argument("--log", default="-")
    ap.add_argument("--stream-log", default=None)
    ap.add_argument("--stream-max-bytes", type=int, default=STREAM_MAX_DEFAULT)
    ap.add_argument("--max-seconds", type=int, default=24 * 3600)
    ap.add_argument("--search", choices=("exa", "brave", "serper"), help="also serve search.sock with this provider")
    ap.add_argument("--search-state", help="run folder for the gateway's stats.json and cache/")
    ap.add_argument("--search-max-searches", type=int, default=40)
    ap.add_argument("--search-max-fetches", type=int, default=80)
    ap.add_argument("--search-shared-cache")
    ap.add_argument("--search-replay-only", action="store_true")
    ap.add_argument("--search-keys", help="key folder (default ~/.config/agent-keys)")
    a = ap.parse_args()
    if a.search and not a.search_state:
        sys.exit("--search needs --search-state")
    if a.model_port is not None and a.model_port not in MODEL_PORTS:
        sys.exit(MODEL_PORTS_TEXT)
    if a.comfy_port is not None and a.comfy_port != COMFY_PORT:
        sys.exit("comfy port must be 8188")
    model_host = None
    if a.model_host is not None:
        try:
            model_host = check_model_host(a.model_host)
        except ValueError:
            sys.exit("Invalid host.")
        if a.model_port is None:
            sys.exit("--model-host needs --model-port")
    here = local_host_name()
    if a.model_port:
        try:
            model_dial(a.model_port, model_host, here)
        except ValueError as error:
            sys.exit(str(error))
    if a.comfy_port:
        try:
            dial_plan("comfy", a.comfy_port, model_host, here)
        except ValueError as error:
            sys.exit(str(error))
    fh = sys.stdout if a.log == "-" else open(a.log, "a")
    sink = StreamSink(a.stream_log, a.stream_max_bytes) if a.stream_log else None
    start_dir = os.getcwd()
    # Bind by bare name from inside the socket folder: an AF_UNIX path is limited to 108 bytes, and the per-run
    # folder carries the run id (a long matrix id overflowed it on 2026-11-25: "AF_UNIX path too long").
    os.chdir(a.dir)
    if a.allow:
        serve("proxy.sock", lambda c: handle_proxy(c, a.allow, fh))
    if a.model_port:
        serve("model.sock", lambda c: handle_model(c, a.model_port, model_host, here, fh, sink))
    if a.comfy_port:
        serve("comfy.sock", lambda c: handle_forward(c, a.comfy_port, fh, "comfy"))
    if a.search:
        import searchgate  # noqa: E402  (next to this file: ctl/ on the host, runner/ in the repository)
        gate = searchgate.Gateway(a.search, os.path.abspath(os.path.join(start_dir, a.search_state)),
                                  a.search_max_searches, a.search_max_fetches,
                                  a.search_shared_cache and os.path.abspath(os.path.join(start_dir, a.search_shared_cache)),
                                  a.search_replay_only, keys=a.search_keys and os.path.join(start_dir, a.search_keys),
                                  log=lambda kind, target, verdict: log(fh, kind, target, verdict, limit=300))
        serve("search.sock", gate.handle)
        missing = gate.stats["missing_keys"]
        log(fh, "search", a.search, f"caps={a.search_max_searches}/{a.search_max_fetches}"
            + (" replay-only" if a.search_replay_only else "") + (f" missing-keys:{'+'.join(missing)}" if missing else ""))
    log(fh, "gate", "start", f"allow={','.join(a.allow) or '-'} model_port={a.model_port or '-'} "
        f"model_host={model_host or '-'} comfy_port={a.comfy_port or '-'} search={a.search or '-'}")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with open("ready", "w") as f:
        f.write(str(os.getpid()))
    time.sleep(a.max_seconds)


if __name__ == "__main__":
    main()
