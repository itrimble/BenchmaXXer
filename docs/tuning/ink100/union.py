#!/usr/bin/env python3
"""Expert union per layer visit from ink100 routing logs (lines "TOKENS id id ...", 48 lines per forward).

  union.py routes/k0.log routes/k3.log

k0 (no speculation): each forward is one token; reports the mean union of W consecutive tokens' experts at each layer
visit (what a verify of W rows would read). k3: verify forwards of 4 tokens; reports the union each one read.
"""
import statistics
import sys
from collections import defaultdict

VISITS = 48


def forwards(path):
    rows = [list(map(int, l.split())) for l in open(path) if l.strip()]
    out, cur = [], []
    for r in rows:
        cur.append(r)
        if len(cur) == VISITS:
            out.append(cur)
            cur = []
    return out


def k0(path):
    fw = [f for f in forwards(path) if all(v[0] == 1 for v in f)]
    print(f"{path}: {len(fw)} one-token forwards")
    for w in (1, 2, 3, 4, 5, 6, 8):
        u = []
        for s in range(0, len(fw) - w + 1):
            for v in range(VISITS):
                u.append(len({e for f in fw[s:s + w] for e in f[v][1:]}))
        rnd = 128 * (1 - (120 / 128) ** w)
        print(f"  window {w}: mean union {statistics.mean(u):.2f} experts per visit (independent routing would be {rnd:.1f})")


def verify(path):
    by = defaultdict(list)
    for f in forwards(path):
        t = f[0][0]
        if all(v[0] == t for v in f):
            by[t].append(statistics.mean(len(set(v[1:])) for v in f))
    for t, us in sorted(by.items()):
        print(f"{path}: {len(us)} forwards of {t} tokens, mean union {statistics.mean(us):.2f} experts per visit")


if __name__ == "__main__":
    k0(sys.argv[1])
    verify(sys.argv[2])
