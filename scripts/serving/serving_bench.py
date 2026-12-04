#!/usr/bin/env python3
"""Serving benchmark (4 Dec 2026): how a model serves coding work on one box against every box behind the lab router.
Run ON a box (standard library only; the dashboard's Serving tab reads the JSON it writes):

    python3 serving_bench.py OUT.json [--model halogen-qwen3.8-flash-next] [--direct URL] [--router URL]
                             [--levels 1,4,8,16] [--ttft 4096,16384,32768] [--jobs-runs 1] [--cloud]

1. Throughput: N short code requests at once (default 1, 4, 8, 16; add 32 for vLLM engines), one box (--direct, the
   model's own port on this box) against the router (--router, which balances across every box serving the model).
2. Time to first token at prompt lengths of about 4K, 16K and 32K tokens, one request at a time, through --direct. A
   fresh random tag starts every prompt so no prompt cache helps.
3. Task completion: the 8-job coding test (agentbench.py: hidden unit tests, up to 2 fix-up rounds, temperature 0,
   reasoning effort low) on one box and through the router, --jobs-runs times each.
4. Quality per tier (--cloud): the same 8 jobs on DeepSeek's API (deepseek-flash), key from
   ~/.config/agent-keys/deepseek.env. The key is passed in the environment and never written anywhere.
"""
import argparse, json, os, statistics, subprocess, sys, threading, time, urllib.request, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = open(os.path.join(HERE, "jobs.py")).read()   # realistic text to fill long prompts


def post(url, body, timeout=900):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


def throughput(url, model, n):
    out = []
    def one(i):
        body = {"model": model, "temperature": 0, "max_tokens": 400, "reasoning_effort": "low",
                "messages": [{"role": "user", "content": f"[{uuid.uuid4().hex[:8]}] Task {i}: write a Python module that "
                              "validates email addresses with a regex, plus five unit tests. Code only."}]}
        t = time.time()
        r = json.load(post(url, body))
        out.append(((r.get("usage") or {}).get("completion_tokens") or 0, time.time() - t))
    t0 = time.time()
    th = [threading.Thread(target=one, args=(i,)) for i in range(n)]
    [x.start() for x in th]; [x.join() for x in th]
    wall = time.time() - t0
    toks = sum(o[0] for o in out)
    return {"requests": n, "wall_s": round(wall, 1), "tokens": toks, "tok_s": round(toks / wall, 1) if wall else None}


def ttft(url, model, target_tokens):
    """Time to the first streamed token for a prompt of about target_tokens (4 characters a token, roughly)."""
    filler, need = [], target_tokens * 4
    while sum(len(f) for f in filler) < need:
        filler.append(CODE)
    prompt = f"[{uuid.uuid4().hex}] Here is some code:\n\n" + "".join(filler)[:need] + "\n\nIn one sentence, what does it do?"
    body = {"model": model, "temperature": 0, "max_tokens": 64, "stream": True, "reasoning_effort": "low",
            "stream_options": {"include_usage": True},
            "messages": [{"role": "user", "content": prompt}]}
    t0 = time.time()
    first, prompt_tokens = None, None
    with post(url, body, timeout=1800) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:") or line == "data: [DONE]":
                continue
            d = json.loads(line[5:])
            delta = ((d.get("choices") or [{}])[0].get("delta") or {})
            if first is None and (delta.get("content") or delta.get("reasoning_content") or delta.get("reasoning")):
                first = time.time() - t0
            if d.get("usage"):
                prompt_tokens = d["usage"].get("prompt_tokens")
    return {"target_tokens": target_tokens, "prompt_tokens": prompt_tokens, "ttft_s": round(first, 2) if first else None}


def jobs(url, label, out, env=None):
    p = subprocess.run([sys.executable, os.path.join(HERE, "agentbench.py"), url, label, out], cwd=HERE,
                       env=dict(os.environ, **(env or {})), capture_output=True, text=True, timeout=900)
    try:
        r = json.load(open(out))
    except (OSError, ValueError):
        return {"label": label, "error": (p.stderr or p.stdout)[-300:]}
    return {k: r.get(k) for k in ("label", "model", "wall_s", "passed", "jobs", "tokens", "effort", "sampling", "cloud")} | {
        "tok_s": round(r["tokens"] / r["wall_s"], 1) if r.get("wall_s") else None}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--model", default="halogen-qwen3.8-flash-next")
    ap.add_argument("--direct", default="http://127.0.0.1:18102/v1/chat/completions")
    ap.add_argument("--router", default="http://127.0.0.1:18150/v1/chat/completions")
    ap.add_argument("--levels", default="1,4,8,16")
    ap.add_argument("--ttft", default="4096,16384,32768")
    ap.add_argument("--jobs-runs", type=int, default=1)
    ap.add_argument("--cloud", action="store_true")
    a = ap.parse_args()
    started = time.time()
    try:
        catalog = json.load(urllib.request.urlopen(a.router.rsplit("/chat/", 1)[0] + "/models", timeout=60))["data"]
        entry = next((m for m in catalog if m["id"] == a.model), {})
    except (OSError, ValueError, KeyError):
        entry = {}
    res = {"kind": "serving-benchmark", "version": 1, "started": started, "model": a.model,
           "boxes": entry.get("hosts") or [], "recipe": entry.get("recipe"), "engine": entry.get("owned_by"),
           "throughput": {"one_box": [], "router": []}, "ttft": [], "jobs": [], "cloud": []}
    def save():
        res["finished"] = time.time()
        json.dump(res, open(a.out, "w"), indent=1)
    for n in [int(x) for x in a.levels.split(",") if x]:
        for key, url in (("one_box", a.direct), ("router", a.router)):
            r = throughput(url, a.model, n); r["path"] = key
            res["throughput"][key].append(r); print("throughput", key, r, flush=True); save()
    for t in [int(x) for x in a.ttft.split(",") if x]:
        r = ttft(a.direct, a.model, t); res["ttft"].append(r); print("ttft", r, flush=True); save()
    tmp = os.path.join(HERE, ".runs"); os.makedirs(tmp, exist_ok=True)
    for i in range(a.jobs_runs):
        for key, url in (("one_box", a.direct), ("router", a.router)):
            r = jobs(url, f"{key} run {i + 1}", os.path.join(tmp, f"{key}-{i + 1}.json"), {"MODEL": a.model})
            r["path"] = key; res["jobs"].append(r); print("jobs", r, flush=True); save()
    if a.cloud:
        env_file = os.path.expanduser("~/.config/agent-keys/deepseek.env")
        key = next((line.split("=", 1)[1].strip().strip('"') for line in open(env_file)
                    if line.startswith("DEEPSEEK_API_KEY=")), "") if os.path.exists(env_file) else ""
        if key:
            for i in range(a.jobs_runs):
                r = jobs("https://api.deepseek.com/v1/chat/completions", f"cloud run {i + 1}",
                         os.path.join(tmp, f"cloud-{i + 1}.json"), {"MODEL": "deepseek-flash", "CLOUD": "1", "API_KEY": key})
                r["path"] = "cloud"; res["cloud"].append(r); print("cloud", r, flush=True); save()
        else:
            res["cloud"].append({"error": "no DEEPSEEK_API_KEY in ~/.config/agent-keys/deepseek.env"})
    save()
    print("wrote", a.out)


if __name__ == "__main__":
    main()
