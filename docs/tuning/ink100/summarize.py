#!/usr/bin/env python3
"""Summarise every ink100 run in out/ into results.tsv (one row per run; blank cells were not measured)."""
import glob, json, os, statistics as st
rows = []
for f in sorted(glob.glob("out/*.json"), key=os.path.getmtime):
    b = os.path.basename(f)
    if b.endswith((".quality.json", ".div.json", ".divconc.json", ".prof-reply.json")) or ".agg" in b:
        continue
    r = json.load(open(f)); tag = b[:-5]
    probe = [json.loads(l) for l in open("out/%s.probe.jsonl" % tag) if l.startswith("{")] if os.path.exists("out/%s.probe.jsonl" % tag) else []
    rows.append({"run": tag, "code_mean": round(st.mean(r["decode_code_all"]), 1), "code_med": r["decode_code_med"],
                 "prose_mean": round(st.mean(r["decode_prose_all"]), 1),
                 "probe_tok_s": " ".join(str(p["tok_s"]) for p in probe),
                 "probe_tokens_per_step": " ".join(str(p["tokens_per_step"]) for p in probe),
                 "probe_ms_per_step": " ".join(str(p["ms_per_step"]) for p in probe),
                 "c4_aggregate": r.get("c4_aggregate", "")})
for f in sorted(glob.glob("out/*.agg*.json"), key=os.path.getmtime):
    r = json.load(open(f))
    for n, v in r["levels"].items():
        rows.append({"run": os.path.basename(f)[:-5] + "@%s" % n,
                     "agg_tok_s": v.get("aggregate_tok_s", v.get("decode_tok_s")), "agg_wall_tok_s": v.get("wall_tok_s", ""),
                     "per_stream": v.get("per_stream_decode_med"), "ctx_tokens": r.get("ctx_tokens", ""),
                     "temperature": r.get("temperature", "")})
cols = ["run", "code_mean", "code_med", "prose_mean", "probe_tok_s", "probe_tokens_per_step", "probe_ms_per_step",
        "c4_aggregate", "agg_tok_s", "agg_wall_tok_s", "per_stream", "ctx_tokens", "temperature"]
with open("results.tsv", "w") as o:
    o.write("\t".join(cols) + "\n")
    for r in rows:
        o.write("\t".join(str(r.get(c, "")) for c in cols) + "\n")
print(len(rows), "rows")
