#!/usr/bin/env python3
"""Prefill and time-to-first-token for one request at a time (29 Nov evening).

  prefill.py BASE MODEL OUT.json "1000 8000 32000" [REPS]

For each size: REPS cold requests (a different random first line each time, so the prefix cache cannot help; the
cache matches from the first token), each a user message of about SIZE tokens of real source code with a short
question, max_tokens 1, streamed. Then one warm follow-up per size: the same prompt plus ~200 new tokens, the way an
agent's next turn adds to a conversation. Reports server prompt_tokens, time to first token, and prompt tokens / TTFT.
"""
import glob
import json
import os
import random
import statistics
import sys
import time
import urllib.request

base, model, out = sys.argv[1:4]
sizes = [int(x) for x in sys.argv[4].split()]
reps = int(sys.argv[5]) if len(sys.argv) > 5 else 3
here = os.path.dirname(os.path.abspath(__file__))
src = "".join(open(p).read() for p in sorted(glob.glob(os.path.join(here, "harness", "*.py"))) +
              sorted(glob.glob(os.path.join(here, "*.py"))))


def post(path, body):
    req = urllib.request.Request(base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=1800)


def ntok(text):
    return len(json.load(post("/tokenize", {"model": model, "prompt": text, "add_special_tokens": False}))["tokens"])


def body_of(n_tokens):
    text = src
    while ntok(text[: len(text) // 2]) < n_tokens:
        text += src
    lo, hi = 0, len(text)
    while hi - lo > 200:
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if ntok(text[:mid]) < n_tokens else (lo, mid)
    return text[:lo]


def wrap(user):
    return ("<|message_system|><|content_text|>Thinking effort level: 0.2<|end_message|><|message_user|>"
            "<|content_text|>" + user + "<|end_message|><|message_model|><|content_thinking|>")


def ttft(prompt):
    body = {"model": model, "prompt": prompt, "max_tokens": 1, "temperature": 0, "stream": True,
            "stream_options": {"include_usage": True}, "skip_special_tokens": False}
    t0 = time.time(); tf = None; usage = None
    with post("/v1/completions", body) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                continue
            ev = json.loads(line[5:]); usage = ev.get("usage") or usage
            if tf is None and any(c.get("text") is not None for c in ev.get("choices") or []):
                tf = time.time()
    pt = usage["prompt_tokens"]; s = (tf or time.time()) - t0
    return {"prompt_tokens": pt, "ttft_s": round(s, 3), "prompt_tok_s": round(pt / s, 1)}


ttft(wrap("Say hi."))  # warm the engine
res = {"sizes": {}}
extra = "\n\nNow, separately: here is a follow-up. " + ("Please also explain how the retry logic handles a timeout, "
                                                       "which errors are retried, and what gets logged. " * 6)
for n in sizes:
    body = body_of(n)
    cold = []
    for i in range(reps):
        nonce = "# session %08x\n" % random.getrandbits(32)
        cold.append(ttft(wrap(nonce + body + "\n\nWhat does this code do? Answer briefly.")))
        print(n, "cold", json.dumps(cold[-1]), flush=True)
    last = wrap(nonce + body + "\n\nWhat does this code do? Answer briefly.")
    warm = ttft(last[: -len("<|end_message|><|message_model|><|content_thinking|>")] + extra +
                "<|end_message|><|message_model|><|content_thinking|>")
    print(n, "warm", json.dumps(warm), flush=True)
    res["sizes"][n] = {"cold": cold, "cold_ttft_med": statistics.median(c["ttft_s"] for c in cold),
                       "cold_prompt_tok_s_med": statistics.median(c["prompt_tok_s"] for c in cold), "warm_followup": warm}
json.dump(res, open(out, "w"), indent=1)
