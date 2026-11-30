#!/usr/bin/env python3
"""Aggregate output throughput across N concurrent coding requests, the way parallel sessions or subagents load a box.

  agg.py BASE HARNESS_DIR OUT.json "1 2 4 8" [ROUNDS] [TEMPERATURE]

For each N: ROUNDS rounds (default 3); a round starts N streams at once, each a different code prompt (the wt_bench
code panel plus three more, rotated per round so no two streams in a round share a prompt), 384 tokens, thinking off.
Aggregate = total completion tokens (server usage counts) / (last stream's end - first stream's start), so it includes
every stream's prefill and time to first token. Also reports the median per-stream decode speed. Median over rounds.
"""
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor

base, here, out = sys.argv[1], sys.argv[2], sys.argv[3]
levels = [int(x) for x in sys.argv[4].split()]
rounds = int(sys.argv[5]) if len(sys.argv) > 5 else 3
temp = float(sys.argv[6]) if len(sys.argv) > 6 else 0.0
sys.path.insert(0, here)
import wt_bench  # noqa: E402

PANEL = wt_bench.CODE + [
    "Write a Go HTTP handler that accepts a JSON body with a list of integers, validates it, and returns their median "
    "and mode, with table-driven tests. Output only code.",
    "Write a Rust function that tokenizes a simple arithmetic expression (integers, + - * / and parentheses) into an "
    "enum, with unit tests for malformed input. Output only code.",
    "Write a SQL schema for a library (books, authors, loans, members) with constraints and indexes, then three queries: "
    "overdue loans, most borrowed authors this year, members with no loans. Output only SQL.",
    "Write a Python asyncio worker pool that processes jobs from a queue with retries, exponential backoff and a "
    "graceful shutdown on SIGTERM, with pytest tests. Output only code.",
    "Write a React component in TypeScript for a sortable, filterable table of users with pagination, plus a test with "
    "React Testing Library. Output only code.",
]
cli = wt_bench.Client(base, "ink100", {"chat_template_kwargs": {"enable_thinking": False}})
res = {"temperature": temp, "rounds": rounds, "levels": {}}
for n in levels:
    aggs, per = [], []
    for r in range(rounds):
        prompts = [PANEL[(r * n + i) % len(PANEL)] for i in range(n)]
        t0 = time.time()
        with ThreadPoolExecutor(n) as ex:
            rs = list(ex.map(lambda p: cli.chat([{"role": "user", "content": p}], 384, temperature=temp), prompts))
        t1 = max(x["t_end"] for x in rs)
        toks = sum(x["completion_tokens"] or 0 for x in rs)
        aggs.append(toks / (t1 - min(x["t0"] for x in rs)))
        per += [x["decode"] for x in rs if x["decode"]]
    res["levels"][n] = {"aggregate_tok_s": round(statistics.median(aggs), 1), "all": [round(a, 1) for a in aggs],
                        "per_stream_decode_med": round(statistics.median(per), 1)}
    print(n, json.dumps(res["levels"][n]), flush=True)
json.dump(res, open(out, "w"), indent=1)
