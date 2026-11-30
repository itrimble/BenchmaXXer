#!/usr/bin/env python3
"""Summarise the code-output sweep (29 Nov evening). Reads out-<box>/c-*.code-{t0,t1}.jsonl and .code-agg.json.

  codesummary.py DIR [DIR ...]      each DIR is one box's copy of out/, named out-strix1, out-strix2
Prints one row per run in run order: median single-stream code tok/s (greedy, T=1.0), tokens per step, ms per step,
and aggregate tok/s at each concurrency level.
"""
import glob
import json
import os
import statistics as st
import sys

print("box\trun\tt0_tok_s\tt0_tok_step\tt0_ms_step\tt1_tok_s\tt1_tok_step\tagg4\tagg8")
for d in sys.argv[1:]:
    box = os.path.basename(d.rstrip("/")).replace("out-", "")
    for f in sorted(glob.glob(os.path.join(d, "[a-z]-*.code-t0.jsonl")), key=lambda p: p.rsplit("-", 1)[-1]):
        tag = os.path.basename(f)[: -len(".code-t0.jsonl")]
        row = [box, tag]
        for t in ("t0", "t1"):
            p = os.path.join(d, f"{tag}.code-{t}.jsonl")
            r = [json.loads(x) for x in open(p)] if os.path.exists(p) else []
            if not r:
                row += ["-"] * (3 if t == "t0" else 2); continue
            row += [round(st.median(x["tok_s"] for x in r), 1), round(st.median(x["tokens_per_step"] for x in r), 2)]
            if t == "t0":
                row.append(round(st.median(x["ms_per_step"] for x in r), 1))
        p = os.path.join(d, f"{tag}.code-agg.json")
        a = json.load(open(p))["levels"] if os.path.exists(p) else {}
        row += [a.get(k, {}).get("aggregate_tok_s", "-") for k in ("4", "8")]
        print("\t".join(str(x) for x in row))
