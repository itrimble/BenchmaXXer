#!/usr/bin/env python3
"""IOMMU A/B on strix2: Halogen prefill and decode through its own API (stdlib only).
Each prefill prompt starts with a unique nonce so the prompt cache cannot serve it. Rates are Halogen's own
`timings` (prompt_per_second, predicted_per_second). Usage: halogen_ab.py LABEL [REPS=3] > out.json"""
import json, os, sys, time, urllib.request, uuid, glob
URL = "http://127.0.0.1:18102/v1/chat/completions"
label, reps = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 3
corpus = open(os.path.expanduser("~/bench-ab-corpus.txt")).read()
def call(msgs, max_tokens):
    body = {"model": "halogen-qwen3.8-flash-next", "messages": msgs, "max_tokens": max_tokens,
            "temperature": 0, "reasoning_effort": "none"}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    t0 = time.time(); d = json.load(urllib.request.urlopen(req, timeout=1800)); wall = time.time() - t0
    t = d.get("timings") or {}
    return {"wall_s": round(wall, 2), "prompt_n": t.get("prompt_n"), "cache_n": t.get("cache_n"),
            "pp_tps": t.get("prompt_per_second"), "predicted_n": t.get("predicted_n"), "tg_tps": t.get("predicted_per_second"),
            "draft_n": t.get("draft_n"), "draft_accepted": t.get("draft_n_accepted")}
out = {"label": label, "cmdline": open("/proc/cmdline").read().split(), "started": time.strftime("%FT%T%z"), "cells": []}
out["cmdline"] = [a for a in out["cmdline"] if "iommu" in a or a.startswith("ttm.")]
for chars in (8000, 32000, 128000):   # roughly 2K, 8K, 32K tokens
    for r in range(reps):
        msg = f"[{uuid.uuid4()}]\n" + corpus[:chars] + "\n\nReply with one word: done."
        out["cells"].append({"cell": f"prefill-{chars // 4 // 1000}k", "rep": r, **call([{"role": "user", "content": msg}], 8)})
for name, prompt in (("decode-code", "Write a complete Python module implementing an LRU cache class with get, put, "
                      "delete and resize methods, full docstrings and unit tests. Code only."),
                     ("decode-prose", "Write a 400-word essay about the history of the railway in Britain.")):
    for r in range(reps):
        out["cells"].append({"cell": name, "rep": r, **call([{"role": "user", "content": prompt}], 512)})
json.dump(out, sys.stdout, indent=1)
