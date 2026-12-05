#!/usr/bin/env python3
"""Screening report (4 Dec 2026): python3 screen_report.py ~/bench-data/screen/PRESET-screenMMDDHHMM[g]
Prints the quick test per box and the four v3 tasks next to Halogen's own v3 results on the same tasks."""
import json, os, re, sys

RUNS = os.path.expanduser("~/bench-data/runs")
# Halogen Qwen3.8 Flash-Next, v3 receipts (greedy, opencode v2.4.1, 1-hour cap), read on the Mac on 4 Dec 2026.
HALOGEN = {"kanban-board": (70.0, 70, 16), "cpp-pinball": (80.0, 80, 19), "sand-machine": (63.6, 70, 19),
           "last-shift-fps": (49.0, 50, 25)}


def main(d):
    d = os.path.expanduser(d.rstrip("/"))
    preset, tag = os.path.basename(d).rsplit("-", 1)
    print(f"Screening {preset} ({'greedy' if tag.endswith('g') else 'card settings'}), {tag}\n")
    quick = [json.load(open(os.path.join(d, f))) for f in sorted(os.listdir(d)) if f.startswith("quick-")]
    print("8-job quick test (greedy, 16,000-token replies; Halogen: 8/8 in 102-108 s on one box):")
    for q in quick:
        note = f"; failed {', '.join(q['failed'])}" if q.get("failed") else ""
        note += f"; hit the reply cap: {', '.join(q['hit_cap'])}" if q.get("hit_cap") else ""
        print(f"  {q['host']}: {q['passed']}/{q['jobs']} in {q['wall_s']:.0f} s, {q['tokens']:,} tokens, {q['tok_s']} tok/s{note}")
    if not quick:
        print("  not finished yet")
    print("\nv3 tasks (1-hour cap)               this model              Halogen v3")
    pat = re.compile(rf"^{re.escape(tag)}-{re.escape(preset)}-(.+)-opencode-local-{re.escape(preset)}-r\d+$")
    got = {}
    for name in sorted(os.listdir(RUNS)):
        m = pat.match(name)
        if m and os.path.exists(f"{RUNS}/{name}/receipt.json"):
            r = json.load(open(f"{RUNS}/{name}/receipt.json"))
            ss, t = r.get("score_summary") or {}, r.get("timing") or {}
            got[m.group(1)] = (ss.get("scripted"), ss.get("of"), (t.get("wall_s") or 0) / 60, t.get("dnf_reason"))
    close = 0
    for task, (hs, hof, hmin) in HALOGEN.items():
        if task in got:
            s, of, mins, dnf = got[task]
            mine = f"{s}/{of} in {mins:.0f} min" + (" (timed out)" if dnf and "timed out" in dnf else "")
            close += s is not None and of and hof and s / of >= hs / hof - 0.1
        else:
            mine = "running or queued"
        print(f"  {task:<34}{mine:<24}{hs:g}/{hof} in {hmin} min")
    done = len(got)
    print(f"\n{done} of 4 tasks scored; {close} within 10 points of Halogen.")
    if done == 4:
        print("Rule of thumb, not a verdict: a full overnight suite is worth it when 3 or more tasks land within 10 "
              "points of Halogen and the quick test passes 6 or more of 8 on both boxes.")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else sys.exit(__doc__))
