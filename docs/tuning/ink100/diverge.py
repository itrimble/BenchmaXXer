#!/usr/bin/env python3
"""Greedy outputs of the wt_bench panel (3 code + 3 prose, thinking off, 384 tokens) with the top-2 logprobs of every
generated token, saved as JSON.

  diverge.py run BASE HARNESS_DIR OUT.json
  diverge.py compare REF.json CAND.json

compare prints each prompt's first divergence against the reference run and the reference's top-1 minus top-2
logprob margin at that token: a near-tie means kernel numerics (different row counts per batch), a wide margin a bug.
"""
import json
import sys
import urllib.request


def run(base, here, out, model="ink100"):
    sys.path.insert(0, here)
    import wt_bench
    prompts = [("code%d" % i, x) for i, x in enumerate(wt_bench.CODE)]
    prompts += [("prose%d" % i, x) for i, x in enumerate(wt_bench.PROSE)]
    res = {}
    for name, p in prompts:
        body = {"model": model, "messages": [{"role": "user", "content": p}], "max_tokens": 384, "temperature": 0,
                "logprobs": True, "top_logprobs": 2, "chat_template_kwargs": {"enable_thinking": False}}
        req = urllib.request.Request(base + "/v1/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        r = json.load(urllib.request.urlopen(req, timeout=900))
        lp = r["choices"][0]["logprobs"]["content"]
        res[name] = [[t["token"], t["logprob"], [[a["token"], a["logprob"]] for a in t["top_logprobs"]]] for t in lp]
    json.dump(res, open(out, "w"))


def runconc(base, here, out, model="ink100", extra="2"):
    """The same six prompts sent at once, plus `extra` filler streams, so verify batches mix requests."""
    from concurrent.futures import ThreadPoolExecutor
    sys.path.insert(0, here)
    import wt_bench
    prompts = [("code%d" % i, x) for i, x in enumerate(wt_bench.CODE)]
    prompts += [("prose%d" % i, x) for i, x in enumerate(wt_bench.PROSE)]
    prompts += [("filler%d" % i, "Write a Python script that prints the first %d prime numbers, with tests." % (50 + i))
                for i in range(int(extra))]

    def one(item):
        name, p = item
        body = {"model": model, "messages": [{"role": "user", "content": p}], "max_tokens": 384, "temperature": 0,
                "logprobs": True, "top_logprobs": 2, "chat_template_kwargs": {"enable_thinking": False}}
        req = urllib.request.Request(base + "/v1/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        r = json.load(urllib.request.urlopen(req, timeout=900))
        lp = r["choices"][0]["logprobs"]["content"]
        return name, [[t["token"], t["logprob"], [[a["token"], a["logprob"]] for a in t["top_logprobs"]]] for t in lp]
    with ThreadPoolExecutor(len(prompts)) as ex:
        res = dict(ex.map(one, prompts))
    json.dump({k: v for k, v in res.items() if not k.startswith("filler")}, open(out, "w"))


def margin(top):
    return top[0][1] - top[1][1] if len(top) > 1 else None


def compare(ref, cand):
    a, b = json.load(open(ref)), json.load(open(cand))
    for k in a:
        x, y = a[k], b[k]
        n = min(len(x), len(y))
        i = next((i for i in range(n) if x[i][0] != y[i][0]), None)
        if i is None:
            print(k, "identical over", n, "tokens")
            continue
        m, mc = margin(x[i][2]), margin(y[i][2])
        print("%s: first divergence at token %d, ref %r vs cand %r; ref margin %s nats, cand margin %s" % (
            k, i, x[i][0], y[i][0], "%.3f" % m if m is not None else "?", "%.3f" % mc if mc is not None else "?"))


if __name__ == "__main__":
    {"run": run, "runconc": runconc, "compare": compare}[sys.argv[1]](*sys.argv[2:])
