"""Search gateway for one benchmark run (standard library only). Runs on the model host inside runner/egress.py
(`--search PROVIDER`), outside the container, and holds the provider keys; the container never sees them.

search.sock (next to proxy.sock and model.sock) takes one JSON line per connection,
    {"tool": "web_search", "args": {"query": str, "num_results": int}}
    {"tool": "web_fetch",  "args": {"url": str, "max_chars": int}}
and answers one JSON line: {"ok": true, "result": {...}} or {"ok": false, "error": str, "kind": str}
(kind: bad_request | refused | cap | provider | config | replay_miss). Requests come from the in-container MCP server
(tools/websearch_mcp.py --mode gated) but are treated as hostile: the model has a shell and can write to the socket
itself. So everything is enforced here: the provider is fixed by the runner, a request carries no provider, base URL
or header; num_results and max_chars are clamped; the per-run caps hold; web_fetch URLs pass the URL policy
(websearch_mcp.check_url: resolved here, refused if any address is not public). The only hosts this process contacts
are the provider APIs.

State lives in the run folder (--search-state DIR), so caps survive resumed segments (egress.py restarts per segment):
  DIR/stats.json   counts, rewritten atomically after every call (reloaded at start)
  DIR/cache/<sha256>.json  one normalised result per distinct request (key: tool + provider + clamped arguments);
                   with --shared-cache SHARED, also SHARED/<sha256>.json, read when the run's own cache misses
  --replay-only    never call a provider: answer from the caches or fail with kind replay_miss
Every call is logged as one line of the run's network log: tool, URL-quoted query or URL, verdict and result count or
characters, never page text and never a key. Verdicts: ok:<source> cached ok:replay refused:<why> cap:<n> error:<kind>.
"""
import hashlib
import json
import os
import sys
import tempfile
import threading
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
for _d in (HERE, os.path.join(HERE, "..", "tools")):   # ctl/ on the host, tools/ in the repository
    if os.path.exists(os.path.join(_d, "websearch_mcp.py")):
        sys.path.insert(0, _d)
        break
import websearch_mcp as ws  # noqa: E402

REQUEST_MAX = 16384
TOOL_KIND = {"web_search": "searches", "web_fetch": "fetches"}


def atomic_json(path, data):
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def empty_stats(provider, caps):
    return {"provider": provider, "caps": dict(caps), "searches": 0, "fetches": 0,
            "cache_hits": {"searches": 0, "fetches": 0}, "cap_hits": {"searches": 0, "fetches": 0},
            "refused_urls": 0, "bad_requests": 0, "errors": 0, "fetch_fallbacks": 0, "replay_misses": 0}


class Gateway:
    def __init__(self, provider, state_dir, max_searches=40, max_fetches=80, shared_cache=None, replay_only=False,
                 log=None, keys=None, resolve=None, backend=None):
        self.provider = provider
        self.caps = {"searches": int(max_searches), "fetches": int(max_fetches)}
        self.state_dir, self.shared, self.replay_only = state_dir, shared_cache, replay_only
        self.cache = os.path.join(state_dir, "cache")
        os.makedirs(self.cache, exist_ok=True)
        if shared_cache:
            os.makedirs(shared_cache, exist_ok=True)
        self.stats_path = os.path.join(state_dir, "stats.json")
        self.log = log or (lambda *a: None)
        self.resolve = resolve
        self.backend = backend or ws.Backend(provider, keys)
        self.lock = threading.Lock()
        self.stats = empty_stats(provider, self.caps)
        try:
            with open(self.stats_path) as f:
                old = json.load(f)
            for key in ("searches", "fetches", "refused_urls", "bad_requests", "errors", "fetch_fallbacks",
                        "replay_misses"):
                self.stats[key] = int(old.get(key, 0))
            for key in ("cache_hits", "cap_hits"):
                self.stats[key].update({k: int(v) for k, v in (old.get(key) or {}).items() if k in TOOL_KIND.values()})
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        self.stats["replay_only"] = bool(replay_only)
        self.stats["missing_keys"] = [] if replay_only else self.backend.missing()
        self.save()

    def save(self):
        atomic_json(self.stats_path, self.stats)

    def bump(self, key, sub=None):
        with self.lock:
            if sub:
                self.stats[key][sub] += 1
            else:
                self.stats[key] += 1
            self.save()

    # ---- cache ------------------------------------------------------------------------------------------------------
    def key(self, tool, args):
        ident = {"tool": tool, "args": args, "provider": self.provider if tool == "web_search" else "fetch"}
        return hashlib.sha256(json.dumps(ident, sort_keys=True).encode()).hexdigest()

    def cache_get(self, key):
        for folder in filter(None, (self.cache, self.shared)):
            try:
                with open(os.path.join(folder, key + ".json")) as f:
                    return json.load(f)["result"]
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return None

    def cache_put(self, key, tool, args, result):
        entry = {"tool": tool, "args": args, "result": result}
        for folder in filter(None, (self.cache, self.shared)):
            try:
                atomic_json(os.path.join(folder, key + ".json"), entry)
            except OSError:
                pass

    # ---- one request ------------------------------------------------------------------------------------------------
    def call(self, request):
        """dict request -> dict reply (never raises for bad input)."""
        tool = request.get("tool") if isinstance(request, dict) else None
        args = request.get("args") if isinstance(request, dict) else None
        args = args if isinstance(args, dict) else {}
        kind = TOOL_KIND.get(tool)
        target = "-"
        try:
            if kind is None:
                raise ws.ToolError("unknown tool", "bad_request")
            if tool == "web_search":
                clean = {"query": ws.clean_query(args.get("query")), "num_results": ws.clamp_results(args.get("num_results"))}
                target = urllib.parse.quote(clean["query"], safe="")
            else:
                target = urllib.parse.quote(str(args.get("url"))[:300], safe=":/?&=#%+,;~@")
                clean = {"url": ws.check_url(args.get("url"), self.resolve), "max_chars": ws.clamp_chars(args.get("max_chars"))}
            with self.lock:
                if self.stats[kind] >= self.caps[kind]:
                    self.stats["cap_hits"][kind] += 1
                    self.save()
                    raise ws.ToolError(f"{tool} limit for this run reached ({self.caps[kind]})", "cap")
                self.stats[kind] += 1
                self.save()
            key = self.key(tool, clean)
            result = self.cache_get(key)
            if result is not None:
                self.bump("cache_hits", kind)
                verdict = "cached"
            elif self.replay_only:
                self.bump("replay_misses")
                raise ws.ToolError("not in the replay cache (this run replays earlier results only)", "replay_miss")
            else:
                if tool == "web_search":
                    result = self.backend.search(clean["query"], clean["num_results"])
                else:
                    result = self.backend.fetch(clean["url"], clean["max_chars"])
                    if result.get("fallback"):
                        self.bump("fetch_fallbacks")
                self.cache_put(key, tool, clean, result)
                verdict = "ok:" + (result.get("source") or result.get("provider") or "?")
            size = f"results={len(result['results'])}" if tool == "web_search" else f"chars={len(result['text'])}"
            self.log(tool, target, f"{verdict} {size}")
            return {"ok": True, "result": result}
        except ws.ToolError as error:
            if error.kind == "refused":
                self.bump("refused_urls")
                verdict = "refused:" + str(error).replace(" ", "-")[:60]
            elif error.kind == "cap":
                verdict = f"cap:{self.caps[kind]}"
            elif error.kind == "bad_request":
                self.bump("bad_requests")
                verdict = "error:bad-request"
            elif error.kind == "replay_miss":
                verdict = "error:replay-miss"
            else:
                self.bump("errors")
                verdict = f"error:{error.kind}"
            self.log(tool if kind else "search", target, verdict)
            return {"ok": False, "error": str(error), "kind": error.kind}
        except Exception as error:  # a bug must not kill the gateway thread silently
            self.bump("errors")
            self.log(tool if kind else "search", target, f"error:internal-{type(error).__name__}")
            return {"ok": False, "error": "internal gateway error", "kind": "error"}

    def handle(self, conn):
        try:
            conn.settimeout(30)
            data = b""
            while b"\n" not in data and len(data) <= REQUEST_MAX:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                data += chunk
            if len(data) > REQUEST_MAX:
                reply = {"ok": False, "error": "request too large", "kind": "bad_request"}
                self.bump("bad_requests")
            else:
                try:
                    request = json.loads(data.split(b"\n", 1)[0])
                except ValueError:
                    request = None
                conn.settimeout(None)
                reply = self.call(request)
            conn.settimeout(60)
            conn.sendall(json.dumps(reply).encode() + b"\n")
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass
