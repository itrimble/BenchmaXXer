"""Fakes for the web search self-tests: a fake provider HTTP server on 127.0.0.1, fake key files, the gate.

Nothing here calls a real provider or reads ~/.config/agent-keys.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

KEYS = {"exa": "exa-SECRETkey-0001", "firecrawl": "fc-SECRETkey-0002", "brave": "brave-SECRETkey-0003",
        "serper": "serper-SECRETkey-0004"}


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, obj):
        body = obj.encode() if isinstance(obj, str) else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def auth(self, provider, header, prefix=""):
        got = self.headers.get(header, "")
        if got != prefix + KEYS[provider]:
            self.reply(401, {"error": f"invalid key {got}"})
            return False
        return True

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        q = urllib.parse.parse_qs(url.query)
        self.server.calls.append(("GET", url.path, q))
        if url.path == "/brave/res/v1/web/search" and self.auth("brave", "X-Subscription-Token"):
            n = int(q["count"][0])
            self.reply(200, {"web": {"results": [{"title": f"<strong>Brave</strong> {i}", "url": f"https://8.8.4.{i}/b",
                                                  "description": f"about <strong>{q['q'][0]}</strong>",
                                                  "page_age": "2026-10-01T00:00:00"} for i in range(1, n + 1)]}})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        self.server.calls.append(("POST", self.path, body))
        if self.path == "/exa/search" and self.auth("exa", "x-api-key"):
            if body["query"] == "echo-key":
                return self.reply(401, {"error": f"bad key {self.headers.get('x-api-key')} for this team"})
            self.reply(200, {"results": [{"title": f"Result {i}", "url": f"https://8.8.8.{i}/page{i}",
                                          "publishedDate": f"2026-01-0{i}", "highlights": [f"hl {i}: {body['query']}"]}
                                         for i in range(1, body["numResults"] + 1)]})
        elif self.path == "/exa/contents" and self.auth("exa", "x-api-key"):
            self.reply(200, {"results": [{"url": body["urls"][0], "title": "Exa page", "text": "EXA TEXT " * 200}],
                             "statuses": [{"id": body["urls"][0], "status": "success"}]})
        elif self.path == "/firecrawl/v2/scrape" and self.auth("firecrawl", "Authorization", "Bearer "):
            if "fcfail" in body["url"]:
                return self.reply(500, {"success": False, "error": "boom"})
            self.reply(200, {"success": True, "data": {"markdown": "# Page\n" + "firecrawl words " * 5000,
                                                       "metadata": {"title": "FC page", "statusCode": 200}}})
        elif self.path == "/serper/search" and self.auth("serper", "X-API-KEY"):
            self.reply(200, {"organic": [{"title": f"Serper {i}", "link": f"https://8.8.8.{i}/s", "snippet": "snip",
                                          "date": "Mar 1, 2026", "position": i} for i in range(1, body["num"] + 1)]})


class FakeEnv:
    """Fake provider server + key folder + the WEBSEARCH_* variables pointing at them (set in os.environ)."""

    def __enter__(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        self.server.calls = []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.tmp = tempfile.TemporaryDirectory()
        self.keys = Path(self.tmp.name) / "keys"
        self.keys.mkdir()
        for name, key in KEYS.items():
            var = {"exa": "EXA_API_KEY", "firecrawl": "FIRECRAWL_API_KEY", "brave": "BRAVE_API_KEY"}.get(name, "TOKEN")
            (self.keys / f"{name}.env").write_text(f"# test key\nexport {var}='{key}'\n")
            os.chmod(self.keys / f"{name}.env", 0o600)
        port = self.server.server_address[1]
        self.env = {f"WEBSEARCH_TEST_BASE_{n.upper()}": f"http://127.0.0.1:{port}/{n}" for n in KEYS}
        self.env["WEBSEARCH_KEYS_DIR"] = str(self.keys)
        self.saved = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)
        return self

    def __exit__(self, *exc):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    @property
    def calls(self):
        return self.server.calls


def public(host, port, type=None):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", port))]


def assert_no_keys(test, text, where):
    for key in KEYS.values():
        test.assertNotIn(key, text, where)


def ask(path, obj, raw=None):
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(30)
    s.connect(path)
    s.sendall(raw if raw is not None else json.dumps(obj).encode() + b"\n")
    data = b""
    while not data.endswith(b"\n"):
        chunk = s.recv(65536)
        if not chunk:
            break
        data += chunk
    s.close()
    return json.loads(data)


class Gate:
    """runner/egress.py with only --search, in a short /tmp folder."""

    def __init__(self, state, *extra):
        self.dir = tempfile.mkdtemp(dir="/tmp", prefix="sg-")
        Path(state).mkdir(parents=True, exist_ok=True)
        self.log = Path(state) / "egress.log"
        self.proc = subprocess.Popen([sys.executable, str(ROOT / "runner/egress.py"), "--dir", self.dir, "--log",
                                      str(self.log), "--search", "exa", "--search-state", str(state), *extra])
        for _ in range(200):
            if os.path.exists(f"{self.dir}/ready"):
                break
            time.sleep(0.05)
        self.sock = f"{self.dir}/search.sock"

    def stop(self):
        self.proc.terminate()
        self.proc.wait()
        for name in ("ready", "search.sock"):
            try:
                os.unlink(f"{self.dir}/{name}")
            except OSError:
                pass
        os.rmdir(self.dir)
