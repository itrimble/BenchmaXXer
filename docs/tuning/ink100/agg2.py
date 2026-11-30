#!/usr/bin/env python3
"""Aggregate output across N concurrent coding requests, each carrying its own long real-code context.

  agg2.py BASE HARNESS_DIR MODEL OUT.json CTX_TOKENS "6 8" [ROUNDS] [TEMPERATURE]

Each stream gets a distinct context: source files from vocab/files.txt (no two streams or rounds share a file, so the
prefix cache cannot help), about CTX_TOKENS tokens (prompt_tokens from server usage is reported), then a coding task
about it; 384 output tokens, thinking off. Per level and round:
  wall_tok_s    total completion tokens / (last end - first start): includes every stream's prefill
  decode_tok_s  total completion tokens after the first / (last end - last first token), the window in which all
                streams are decoding (what a busy box sustains once contexts are cached)
plus per-stream decode speed, the most requests running and waiting at once (/metrics, sampled every 0.5 s), and
sanity flags: failed requests, finish reasons other than length, looping text.
"""
import json
import re
import statistics
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

base, here, model, out = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
ctx_tokens = int(sys.argv[5])
levels = [int(x) for x in sys.argv[6].split()]
rounds = int(sys.argv[7]) if len(sys.argv) > 7 else 2
temp = float(sys.argv[8]) if len(sys.argv) > 8 else 0.0
sys.path.insert(0, here)
import wt_bench  # noqa: E402

TASKS = [
    "Add a function to this file that validates its inputs and raises clear errors, with unit tests.",
    "Write a short refactoring of the longest function in this file into two smaller functions.",
    "Write unit tests for the most important function in this file.",
    "Add structured logging to the main entry point of this file.",
    "Write a docstring for every public function in this file that lacks one.",
    "Add a command-line interface to this file with argparse or the language's equivalent.",
    "Find one likely bug in this file and write the fixed version of that function.",
    "Add type annotations to the functions in this file that lack them.",
]
files = [l.strip().replace("/h/", "/home/ian/", 1) for l in open("/home/ian/bench-data/ink100-20261129/vocab/files.txt")]
files = [f for f in files if f.endswith((".py", ".ts", ".go", ".rs", ".swift", ".js", ".sh", ".c", ".cpp"))]
cursor = [0]
lock = threading.Lock()


def context():
    parts, size = [], 0
    with lock:
        while size < ctx_tokens * 3.2 and cursor[0] < len(files):
            f = files[cursor[0]]; cursor[0] += 1
            try:
                t = open(f, errors="ignore").read()
            except OSError:
                continue
            parts.append("// file: %s\n%s" % (f.rsplit("/", 1)[-1], t)); size += len(t)
    return "\n\n".join(parts)[: int(ctx_tokens * 3.2)]


def sample(stop, peak):
    while not stop.is_set():
        try:
            t = urllib.request.urlopen(base + "/metrics", timeout=5).read().decode()
            for k in ("running", "waiting"):
                v = sum(float(m) for m in re.findall(r"^vllm:num_requests_%s\{[^}]*\} ([0-9.e+]+)" % k, t, re.M))
                peak[k] = max(peak[k], v)
        except OSError:
            pass
        stop.wait(0.5)


cli = wt_bench.Client(base, model, {"chat_template_kwargs": {"enable_thinking": False}})
res = {"ctx_tokens": ctx_tokens, "temperature": temp, "levels": {}}
for n in levels:
    walls, decs, per, flags, prompt_toks, peaks = [], [], [], [], [], []
    for r in range(rounds):
        msgs = [[{"role": "user", "content": "```\n%s\n```\n\n%s Output only code." % (context(), TASKS[(r * n + i) % len(TASKS)])}]
                for i in range(n)]
        peak, stop = {"running": 0, "waiting": 0}, threading.Event()
        th = threading.Thread(target=sample, args=(stop, peak)); th.start()

        def one(m):
            try:
                return cli.chat(m, 384, temperature=temp)
            except Exception as e:  # a failed request is a flag, not a crash
                return {"error": str(e)}
        with ThreadPoolExecutor(n) as ex:
            rs = list(ex.map(one, msgs))
        stop.set(); th.join(); peaks.append(peak)
        ok = [x for x in rs if "error" not in x and x.get("completion_tokens")]
        flags += ["REQ_FAIL"] * (n - len(ok))
        flags += ["FINISH_%s" % x["finish"] for x in ok if x["finish"] != "length"]
        flags += ["LOOP" for x in ok if wt_bench.looping(x["text"])]
        if not ok:
            continue
        toks = sum(x["completion_tokens"] for x in ok)
        walls.append(toks / (max(x["t_end"] for x in ok) - min(x["t0"] for x in ok)))
        last_first = max(x["t0"] + x["ttft"] for x in ok)
        decs.append(sum(x["completion_tokens"] - 1 for x in ok) / (max(x["t_end"] for x in ok) - last_first))
        per += [x["decode"] for x in ok if x["decode"]]
        prompt_toks += [x["prompt_tokens"] for x in ok if x["prompt_tokens"]]
    res["levels"][n] = {
        "wall_tok_s": round(statistics.median(walls), 1) if walls else None, "wall_all": [round(a, 1) for a in walls],
        "decode_tok_s": round(statistics.median(decs), 1) if decs else None, "decode_all": [round(a, 1) for a in decs],
        "per_stream_decode_med": round(statistics.median(per), 1) if per else None,
        "prompt_tokens_med": int(statistics.median(prompt_toks)) if prompt_toks else None,
        "peak_running": max(p["running"] for p in peaks), "peak_waiting": max(p["waiting"] for p in peaks),
        "flags": sorted(set(flags)), "n_flags": len(flags)}
    print(n, json.dumps(res["levels"][n]), flush=True)
json.dump(res, open(out, "w"), indent=1)
