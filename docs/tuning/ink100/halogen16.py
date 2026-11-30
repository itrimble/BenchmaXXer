#!/usr/bin/env python3
"""The art16 apps on Halogen (Qwen3.8 Flash-Next, strix2) for a head-to-head with tuned Inkling (29 Nov evening).

  halogen16.py BASE MODEL OUTDIR [PLAN] [CODEMAX] [ONLY]

Same 16 prompts and lead as art16.py, all started at once, temperature 0.7, through Halogen's chat API with
reasoning_effort "low" and max_thinking_tokens=PLAN (Halogen closes the thinking itself when the budget runs out).
max_tokens = PLAN + CODEMAX. Halogen serves 4 requests at a time, so the rest queue inside the server; that wait is
part of each app's wall time. Code = the first fenced block of the reply. Writes OUTDIR/NN-slug/{plan.md,index.html,
stats.json} and OUTDIR/summary.json.
"""
import json
import os
import re
import sys
import threading
import time
import urllib.request

# The same prompts as art16.py, read from its source as literals (ast.literal_eval parses literals only, no code),
# so the two runs cannot drift apart. art16.py itself is not imported: it starts a run at import.
import ast
here = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(here, "art16.py")).read()
APPS = ast.literal_eval(src[src.index("APPS = [") + len("APPS = "): src.index("][:N]") + 1])
LEAD = ast.literal_eval(re.search(r"LEAD = (\(.*?\))\n", src, re.S).group(1))
BASE, MODEL, OUT = sys.argv[1:4]
PLAN = int(sys.argv[4]) if len(sys.argv) > 4 else 2048
CODEMAX = int(sys.argv[5]) if len(sys.argv) > 5 else 12000
ONLY = [int(x) for x in sys.argv[6].split(",")] if len(sys.argv) > 6 else None


def one(i, slug, desc, results, t_go):
    d = os.path.join(OUT, f"{i:02d}-{slug}"); os.makedirs(d, exist_ok=True)
    body = {"model": MODEL, "messages": [{"role": "user", "content": LEAD + desc}], "stream": True,
            "stream_options": {"include_usage": True}, "temperature": 0.7, "max_tokens": PLAN + CODEMAX,
            "reasoning_effort": "low", "max_thinking_tokens": PLAN}
    req = urllib.request.Request(BASE + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    t0 = time.time(); t_r0 = t_r1 = t_c0 = t_c1 = None; reasoning, content = [], []; usage = finish = None
    with urllib.request.urlopen(req, timeout=7200) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                continue
            ev = json.loads(line[5:]); usage = ev.get("usage") or usage
            for ch in ev.get("choices") or []:
                finish = ch.get("finish_reason") or finish
                dl = ch.get("delta") or {}
                now = time.time()
                if dl.get("reasoning_content"):
                    t_r1 = now; t_r0 = t_r0 or now; reasoning.append(dl["reasoning_content"])
                if dl.get("content"):
                    t_c1 = now; t_c0 = t_c0 or now; content.append(dl["content"])
    text = "".join(content)
    m = re.search(r"```[a-zA-Z]*\n(.*?)(```|$)", text, re.S)
    html = m.group(1) if m else text
    open(os.path.join(d, "plan.md"), "w").write("".join(reasoning))
    open(os.path.join(d, "index.html"), "w").write(html)
    ct = (usage or {}).get("completion_tokens", 0)
    rt = ((usage or {}).get("completion_tokens_details") or {}).get("reasoning_tokens", 0) or 0
    code_tok = ct - rt
    st = {"i": i, "slug": slug, "finish": finish, "plan_tokens": rt, "code_tokens": code_tok,
          "queue_and_prefill_s": round(((t_r0 or t_c0 or t0) - t0), 1),
          "plan_s": round((t_r1 or 0) - (t_r0 or 0), 1) if t_r0 else 0,
          "code_s": round((t_c1 or 0) - (t_c0 or 0), 1) if t_c0 else 0,
          "code_tok_s": round((code_tok - 1) / (t_c1 - t_c0), 1) if t_c0 and t_c1 and t_c1 > t_c0 else None,
          "closed_block": bool(m and m.group(2) == "```"), "html_lines": html.count("\n"),
          "done_s": round(time.time() - t_go, 1), "wall_s": round(time.time() - t0, 1)}
    json.dump(st, open(os.path.join(d, "stats.json"), "w"), indent=1)
    results.append(st)
    print(json.dumps({k: st[k] for k in ("i", "slug", "done_s", "plan_tokens", "code_tokens", "code_tok_s",
                                         "html_lines", "closed_block", "finish")}), flush=True)


os.makedirs(OUT, exist_ok=True)
idx = ONLY if ONLY is not None else list(range(len(APPS)))
results, threads = [], []
t_go = time.time()
for i in idx:
    th = threading.Thread(target=one, args=(i, *APPS[i], results, t_go)); th.start(); threads.append(th)
    time.sleep(0.05)
for th in threads:
    th.join()
wall = time.time() - t_go
tot = sum(r["plan_tokens"] + r["code_tokens"] for r in results)
summary = {"n": len(results), "plan_cap": PLAN, "code_cap": CODEMAX, "temperature": 0.7, "wall_s": round(wall, 1),
           "total_tokens": tot, "total_tok_s": round(tot / wall, 1),
           "code_tokens": sum(r["code_tokens"] for r in results), "results": sorted(results, key=lambda r: r["i"])}
json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"), indent=1)
print("SUMMARY", json.dumps({k: summary[k] for k in ("n", "wall_s", "total_tokens", "total_tok_s", "code_tokens")}), flush=True)
