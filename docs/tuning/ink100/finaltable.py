#!/usr/bin/env python3
"""Print tonight's code-output results straight from the result files (for the blog screenshot).
Single stream: median of 8 code prompts, greedy, 512 tokens. Totals: median of 3 rounds of N concurrent code streams.
All runs on strix2 except where noted; recipe = libstrix 0.1.0 upstream recipe."""
import json
import os
import statistics as st

D = os.path.expanduser("~/bench-data/ink100-20261129")
RUNS = [("Upstream recipe", "out-strix2/u-recipe-174304", []),
        ("Morning settings", "out-strix2/e-k3-171059", ["out-strix2/d-k3-164129"]),
        ("Tonight's settings", "out-strix2/f-k4b2x-175243", [])]
LEVELS = ["2", "4", "6", "8", "12", "16"]


def row(base, extra):
    one = st.median(json.loads(l)["tok_s"] for l in open(f"{D}/{base}.code-t0.jsonl"))
    lv = {}
    for b in [base] + extra:
        p = f"{D}/{b}.code-agg.json"
        if os.path.exists(p):
            for k, v in json.load(open(p))["levels"].items():
                lv.setdefault(k, v["aggregate_tok_s"])
    return one, lv


print("Inkling 2 Mini on libstrix, one Strix Halo box, code output (tok/s)\n")
print(f"{'':20}{'1 session':>10}" + "".join(f"{l + ' sess':>9}" for l in LEVELS) + "   (totals)")
for label, base, extra in RUNS:
    one, lv = row(base, extra)
    print(f"{label:20}{one:>10.1f}" + "".join(f"{lv[l]:>9.1f}" if l in lv else f"{'-':>9}" for l in LEVELS))
print("\nRecipe: 4 sequences, 2 guesses for 1 request, none for 2+.  Tonight: 16 sequences, 4 guesses for 1 request,")
print("2 for 2-16, draft vocabulary cut to 32,939 tokens.  Tools 19/20, code 10/10 each (recipe: morning run).")
