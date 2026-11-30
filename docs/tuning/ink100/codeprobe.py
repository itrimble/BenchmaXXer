#!/usr/bin/env python3
"""Code-OUTPUT probe (added 29 Nov evening, after finding the earlier probes measured mostly planning text).

Inkling ignores chat_template_kwargs.enable_thinking, so the earlier probes ran at the default effort 0.9 and their
384 tokens were mostly thinking. This probe skips planning the way a real coding turn ends: the chat template's own
prompt (checked token for token against /tokenize with messages), then an already-closed thinking block, then the
reply opened with a code fence. Every measured token is code.

  codeprobe.py single BASE MODEL OUT.jsonl TEMPERATURE [MAX_TOKENS]   each panel prompt once, sequentially,
                                                                      with draft steps / accepted tokens per request
  codeprobe.py agg    BASE MODEL OUT.json  "4 8" TEMPERATURE [ROUNDS] [MAX_TOKENS]
                                                                      N concurrent streams; aggregate = total
                                                                      completion tokens / wall from first start to
                                                                      last end (includes prefill and TTFT)
"""
import json
import re
import statistics
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

PANEL = [
    "Write a complete Python module implementing a thread-safe LRU cache class with get, put, delete and resize "
    "methods, type hints and docstrings, followed by pytest unit tests. Output only code.",
    "Write a bash script that backs up a directory to a timestamped tar.gz, keeps only the last 7 backups, logs to "
    "syslog and exits non-zero on any failure. Output only the script.",
    "Write a TypeScript function that parses an ISO 8601 duration such as P3DT4H5M into seconds, with JSDoc and five "
    "Jest tests covering edge cases. Output only code.",
    "Write a Go HTTP handler that accepts a JSON body with a list of integers, validates it, and returns their median "
    "and mode, with table-driven tests. Output only code.",
    "Write a Rust function that tokenizes a simple arithmetic expression (integers, + - * / and parentheses) into an "
    "enum, with unit tests for malformed input. Output only code.",
    "Write a SQL schema for a library (books, authors, loans, members) with constraints and indexes, then three queries: "
    "overdue loans, most borrowed authors this year, members with no loans. Output only SQL.",
    "Write a Python asyncio worker pool that processes jobs from a queue with retries, exponential backoff and a "
    "graceful shutdown on SIGTERM, with pytest tests. Output only code.",
    "Write a single-file HTML page with a canvas and JavaScript that runs a small Breakout-style game: paddle, ball, "
    "brick grid, score and lives, keyboard controls. Output only the HTML file.",
]
PLAN = "The request is clear. I will write the complete code directly."


def post(base, path, body, timeout=900):
    req = urllib.request.Request(base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


def prompt_for(base, model, user):
    head = ("<|message_system|><|content_text|>Thinking effort level: 0.2<|end_message|><|message_user|>"
            "<|content_text|>" + user + "<|end_message|>")
    chat = json.load(post(base, "/tokenize", {"model": model, "messages": [{"role": "user", "content": user}],
                                              "chat_template_kwargs": {"reasoning_effort": "low"}}))["tokens"]
    raw = json.load(post(base, "/tokenize", {"model": model, "prompt": head, "add_special_tokens": False}))["tokens"]
    assert raw == chat, "raw prompt does not match the chat template"
    return head + "<|message_model|><|content_thinking|>" + PLAN + "<|end_message|><|message_model|><|content_text|>```"


def metrics(base):
    t = urllib.request.urlopen(base + "/metrics", timeout=10).read().decode()
    return {k: sum(float(m) for m in re.findall(r"^vllm:spec_decode_num_%s(?:_total)?\{[^}]*\} ([0-9.e+]+)" % k, t, re.M))
            for k in ("drafts", "accepted_tokens")}


def stream(base, model, prompt, max_tokens, temp):
    body = {"model": model, "prompt": prompt, "max_tokens": max_tokens, "temperature": temp, "stream": True,
            "stream_options": {"include_usage": True}, "skip_special_tokens": False, "stop": ["<|end_message|>"]}
    t0 = time.time(); tf = tl = None; usage = None; n_text = 0
    with post(base, "/v1/completions", body) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                continue
            ev = json.loads(line[5:]); usage = ev.get("usage") or usage
            for ch in ev.get("choices") or []:
                if ch.get("text"):
                    tl = time.time(); tf = tf or tl; n_text += len(ch["text"])
    ct = usage["completion_tokens"] if usage else 0
    dec = (ct - 1) / (tl - tf) if tf and tl and tl > tf else None
    return {"t0": t0, "tf": tf, "t_end": tl or time.time(), "tokens": ct, "decode": dec, "chars": n_text}


def main():
    mode, base, model, out = sys.argv[1:5]
    if mode == "single":
        temp = float(sys.argv[5]); mt = int(sys.argv[6]) if len(sys.argv) > 6 else 512
        prompts = [prompt_for(base, model, p) for p in PANEL]
        stream(base, model, prompts[0], 32, 0.0)  # warm
        with open(out, "w") as f:
            for i, p in enumerate(prompts):
                m0 = metrics(base); r = stream(base, model, p, mt, temp); m1 = metrics(base)
                steps, acc = m1["drafts"] - m0["drafts"], m1["accepted_tokens"] - m0["accepted_tokens"]
                dur = (r["tokens"] - 1) / r["decode"] if r["decode"] else None
                row = {"prompt": i, "temperature": temp, "tokens": r["tokens"],
                       "tok_s": round(r["decode"], 1) if r["decode"] else None, "steps": steps,
                       "tokens_per_step": round((steps + acc) / steps, 3) if steps else None,
                       "ms_per_step": round(dur * 1000 / steps, 2) if steps and dur else None}
                f.write(json.dumps(row) + "\n"); f.flush(); print(json.dumps(row), flush=True)
    elif mode == "agg":
        levels = [int(x) for x in sys.argv[5].split()]; temp = float(sys.argv[6])
        rounds = int(sys.argv[7]) if len(sys.argv) > 7 else 3; mt = int(sys.argv[8]) if len(sys.argv) > 8 else 512
        prompts = [prompt_for(base, model, p) for p in PANEL]
        res = {"temperature": temp, "rounds": rounds, "max_tokens": mt, "levels": {}}
        for n in levels:
            aggs, per = [], []
            for rd in range(rounds):
                ps = [prompts[(rd * n + i) % len(prompts)] for i in range(n)]
                with ThreadPoolExecutor(n) as ex:
                    rs = list(ex.map(lambda p: stream(base, model, p, mt, temp), ps))
                aggs.append(sum(x["tokens"] for x in rs) / (max(x["t_end"] for x in rs) - min(x["t0"] for x in rs)))
                per += [x["decode"] for x in rs if x["decode"]]
            res["levels"][n] = {"aggregate_tok_s": round(statistics.median(aggs), 1), "all": [round(a, 1) for a in aggs],
                                "per_stream_decode_med": round(statistics.median(per), 1)}
            print(n, json.dumps(res["levels"][n]), flush=True)
        json.dump(res, open(out, "w"), indent=1)


if __name__ == "__main__":
    main()
