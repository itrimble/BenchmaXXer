#!/usr/bin/env python3
"""Code-only acceptance probe: the wt_bench code prompts once each (greedy, thinking off, 384 tokens) through
wt_bench's own streaming client, with draft steps and accepted tokens from /metrics deltas per request.

  probe.py BASE HARNESS_DIR [TEMPERATURE]
"""
import json
import re
import sys
import urllib.request

base, here = sys.argv[1], sys.argv[2]
temp = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
sys.path.insert(0, here)
import wt_bench  # noqa: E402


def metrics():
    t = urllib.request.urlopen(base + "/metrics", timeout=10).read().decode()
    out = {}
    for k in ("drafts", "accepted_tokens"):
        out[k] = sum(float(m) for m in re.findall(
            r"^vllm:spec_decode_num_%s(?:_total)?\{[^}]*\} ([0-9.e+]+)" % k, t, re.M))
    return out


cli = wt_bench.Client(base, "ink100", {"chat_template_kwargs": {"enable_thinking": False}})
for i, p in enumerate(wt_bench.CODE):
    m0 = metrics()
    r = cli.chat([{"role": "user", "content": p}], 384, temperature=temp)
    m1 = metrics()
    steps, acc = m1["drafts"] - m0["drafts"], m1["accepted_tokens"] - m0["accepted_tokens"]
    dec, ct = r["decode"], r["completion_tokens"]
    dur = (ct - 1) / dec if dec else None
    print(json.dumps({"prompt": i, "temperature": temp, "tok_s": round(dec, 1) if dec else None, "tokens": ct,
                      "steps": steps, "tokens_per_step": round((steps + acc) / steps, 3) if steps else None,
                      "ms_per_step": round(dur * 1000 / steps, 2) if steps and dur else None}), flush=True)
