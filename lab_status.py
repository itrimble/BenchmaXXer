#!/usr/bin/env python3
"""lab-status: what the Strix lab is doing right now, from this machine's lab router (127.0.0.1:18150).

Shows each box (benchmark lock, which box its model is on, coding mode), the models running, which boxes coding
traffic would be refused on, what this router is forwarding at this moment (tool, model, for how long), and its
last few requests with time to first byte, total time and prompt size. Installed as ~/.local/bin/lab-status by
scripts/lab-agents.py router.

    lab-status            lab-status --last 20
"""
import argparse
import json
import time
import urllib.request
from pathlib import Path

LOG = Path.home() / ".local" / "state" / "lab-router" / "requests.jsonl"


def health():
    req = urllib.request.Request("http://127.0.0.1:18150/health", headers={"Host": "127.0.0.1:18150"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.load(r)


def last(n):
    try:
        lines = LOG.read_text().splitlines()[-n:]
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--last", type=int, default=6)
    a = ap.parse_args()
    try:
        h = health()
    except OSError as error:
        raise SystemExit(f"the lab router on this machine is not answering: {error}")
    print("Boxes")
    for name, b in h["boxes"].items():
        if not b.get("online"):
            print(f"  {name:7} unreachable: {b.get('error', '')}")
            continue
        lock = b.get("lock") or "free"
        where = f" (model on {b['model_host']})" if b.get("model_host") else (" (model box unknown)" if lock != "free" else "")
        bench = f", {len(b['bench'])} benchmark container(s)" if b.get("bench") else ""
        mode = " · coding mode" if b.get("mode") == "regular" else ""
        print(f"  {name:7} GPU lock: {lock}{where}{bench}{mode}")
    print("Models running")
    for m in h["models"] or [{"id": "none", "host": "", "engine": "", "ctx": None}]:
        print(f"  {m['id']:30} {m['host']:7} {m['engine']}")
    used = h.get("in_use") or []
    print(f"Coding refused on: {', '.join(used) if used else 'nothing (benchmarks are not using any box)'}")
    flights = h.get("in_flight") or []
    print("In flight through this router" + ("" if flights else ": nothing"))
    for f in flights:
        print(f"  {f['client']:9} -> {f['model']} on {f['host']} for {f['age_s']:.0f} s ({f['path']})")
    rows = last(a.last)
    if rows:
        print("Recent requests")
        for r in rows:
            when = time.strftime("%H:%M:%S", time.localtime(r["t"]))
            fb = f"{r['first_byte_s']:.1f}s" if r.get("first_byte_s") is not None else "—"
            toks = f"{r['prompt_tokens']:,} prompt tok" if r.get("prompt_tokens") else f"{r['request_bytes']:,} B sent"
            behind = f", waited behind {', '.join(r['queued_behind'])}" if r.get("queued_behind") else ""
            print(f"  {when} {r['client']:9} {r['model'][:26]:26} first byte {fb:>6}  total {r['total_s']:.1f}s  "
                  f"{toks}  status {r.get('status')}{behind}")


if __name__ == "__main__":
    main()
