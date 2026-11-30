#!/usr/bin/env python3
"""Remove anything that looks like a credential from harness output. Standard library only: it is also copied to the
model host and run there, between the container and the SSH stream, so secrets are cut before they leave the host.

Two layers:
- patterns: well-known key and token shapes (Anthropic, OpenAI, xAI, Google, GitHub, Z.ai, JWTs, bearer headers,
  private keys, "api_key": "..." style fields);
- exact values: with --exact-from FILE (repeatable), every token-like run of 20+ characters found in those files
  (the harness's own credential files, read in-process and never printed) is replaced wherever it appears.

CLI:
  scrub.py [--exact-from FILE ...] < in > out      filter a stream line by line (lines capped at 1 MiB)
  scrub.py --scan DIR [--exact-from FILE ...]      print JSON {"hits": n, "paths": [...]} for files under DIR that
                                                   contain an exact credential value (never the values themselves)
"""
import argparse
import json
import os
import re
import stat
import sys

MASK = "[REDACTED]"
LINE_CAP = 1 << 20
PATTERNS = [re.compile(p) for p in (
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----",
    r"sk-ant-[A-Za-z0-9_\-]{16,}",
    r"sk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_\-]{20,}",
    r"xai-[A-Za-z0-9_\-]{20,}",
    r"AIza[0-9A-Za-z_\-]{30,}",
    r"ya29\.[0-9A-Za-z_\-]{20,}",
    r"1//0[0-9A-Za-z_\-]{30,}",                       # Google refresh tokens
    r"gh[pousr]_[A-Za-z0-9]{30,}",
    r"github_pat_[A-Za-z0-9_]{30,}",
    r"\b[0-9a-f]{32}\.[A-Za-z0-9]{16}\b",             # Z.ai / Zhipu API keys
    r"eyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}",   # JWTs
    r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{16,}",
    r"(?i)(\"?(?:api[_-]?key|apikey|access[_-]?token|refresh[_-]?token|id[_-]?token|secret|password|"
    r"client[_-]?secret|authorization|x-api-key)\"?\s*[:=]\s*\"?)([^\s\"',}]{12,})",
)]
TOKEN = re.compile(r"[A-Za-z0-9._~+/=\-]{20,}")


def _files(paths):
    """The given files, and every regular file under the given folders (a login can be a folder, e.g. MiniMax)."""
    for path in paths or ():
        if os.path.isdir(path):
            for dirpath, _, names in os.walk(path):
                for name in sorted(names)[:200]:
                    yield os.path.join(dirpath, name)
        else:
            yield path


def exact_values(paths):
    values = set()
    for path in _files(paths):
        try:
            with open(path, "rb") as f:
                text = f.read(1 << 20).decode("utf-8", "replace")
        except OSError:
            continue
        for match in TOKEN.findall(text):
            # keep only secret-looking runs: letters and digits mixed (skips words, camelCase keys, dates, versions)
            if re.search(r"[0-9]", match) and re.search(r"[A-Za-z]", match) and not re.fullmatch(r"[0-9.:TZ+\-]+", match):
                values.add(match)
    return sorted(values, key=len, reverse=True)


def scrub(text, exact=()):
    for value in exact:
        if value in text:
            text = text.replace(value, MASK)
    for pattern in PATTERNS:
        if pattern.groups >= 2:
            text = pattern.sub(lambda m: m.group(1) + MASK, text)
        else:
            text = pattern.sub(MASK, text)
    return text


def scan(root, exact):
    """Files under root (no symlinks followed, size-capped) that contain an exact credential value."""
    hits = []
    if not exact:
        return hits
    raw = [v.encode() for v in exact]
    for dirpath, dirnames, filenames in os.walk(root):
        for name in filenames:
            path = os.path.join(dirpath, name)
            try:
                st = os.lstat(path)
                if not stat.S_ISREG(st.st_mode) or st.st_size > 256 << 20:
                    continue
                with open(path, "rb") as f:
                    data = f.read()
            except OSError:
                continue
            if any(v in data for v in raw):
                hits.append(os.path.relpath(path, root))
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exact-from", action="append", default=[])
    ap.add_argument("--scan")
    a = ap.parse_args()
    exact = exact_values(a.exact_from)
    if a.scan:
        hits = scan(a.scan, exact)
        print(json.dumps({"hits": len(hits), "paths": hits[:50]}))
        return
    stdin = sys.stdin.buffer
    out = sys.stdout
    while True:
        line = stdin.readline(LINE_CAP)
        if not line:
            break
        if not line.endswith(b"\n"):  # over the cap: drop the rest of the line
            while True:
                rest = stdin.readline(LINE_CAP)
                if not rest or rest.endswith(b"\n"):
                    break
            line = line + b" [line truncated]\n"
        out.write(scrub(line.decode("utf-8", "replace"), exact))
        out.flush()


if __name__ == "__main__":
    main()
