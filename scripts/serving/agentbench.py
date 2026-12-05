"""Two-box agent test (4 Dec 2026): 8 independent coding jobs at once, each a spec -> code -> hidden unittest loop with
up to 2 fix-up rounds, temperature 0, 10-minute hard limit. Standard library only.

    python3 agentbench.py URL LABEL OUT.json
URL is an OpenAI chat-completions endpoint (Halogen directly, or the lab router). A fresh nonce at the start of every
conversation keeps prompt caches from an earlier run out of play."""
import json, os, re, subprocess, sys, tempfile, threading, time, urllib.request, uuid
from jobs import JOBS

URL, LABEL, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
MODEL = os.environ.get("MODEL", "halogen-qwen3.8-flash-next")
EFFORT = os.environ.get("EFFORT", "low")
SAMPLING = os.environ.get("SAMPLING", "greedy")
CLOUD = os.environ.get("CLOUD") == "1"   # greedy (temperature 0) or card   # Halogen's template default is xhigh: ~5,400 thinking tokens a round
HERE = os.path.dirname(os.path.abspath(__file__))
LIMIT_S, ROUNDS = 600, 3
# Reply cap per round. 6,000 matches every result so far; the screening tier uses 16,000 because a model that thinks
# past the cap writes no code at all (Flint, 4 Dec 2026: 3 of 8 jobs failed at exactly 3 x 6,000 tokens).
MAX_TOKENS = int(os.environ.get("MAX_TOKENS", "6000"))
NONCE = uuid.uuid4().hex[:12]
SYSTEM = ("You are a careful Python engineer. Reply with exactly one fenced ```python code block that contains the "
          "complete file, and nothing else.")
T0 = time.time()
lock, events = threading.Lock(), []


def chat(messages, job, rnd):
    body = {"model": MODEL, "messages": messages, "temperature": 0, "max_tokens": MAX_TOKENS, "reasoning_effort": EFFORT}
    if CLOUD:   # a cloud API: only the portable fields (no reasoning_effort, top_k)
        body = {"model": MODEL, "messages": messages, "temperature": 0, "max_tokens": MAX_TOKENS}
    elif SAMPLING == "card":   # the model card's thinking-mode settings (Qwen3.8 Flash-Next: 1.0 / 0.95 / 20)
        body.update(temperature=1.0, top_p=0.95, top_k=20)
    start = time.time()
    headers = {"Content-Type": "application/json"}
    if os.environ.get("API_KEY"):   # cloud tier only; never printed or written to the results
        headers["Authorization"] = "Bearer " + os.environ["API_KEY"]
    req = urllib.request.Request(URL, json.dumps(body).encode(), headers)
    r = json.load(urllib.request.urlopen(req, timeout=LIMIT_S))
    end = time.time()
    usage = r.get("usage") or {}
    ev = {"job": job, "round": rnd, "start": round(start - T0, 2), "end": round(end - T0, 2), "t_end": round(end, 2),
          "completion_tokens": usage.get("completion_tokens"), "prompt_tokens": usage.get("prompt_tokens")}
    with lock:
        events.append(ev)
    return r["choices"][0]["message"].get("content") or "", usage.get("completion_tokens") or 0


def extract(text):
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
    return max(blocks, key=len) if blocks else text.strip().strip("`")


def run_tests(name, code):
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, f"{name}.py"), "w").write(code)
        open(os.path.join(d, f"test_{name}.py"), "w").write(open(os.path.join(HERE, "tests", f"test_{name}.py")).read())
        try:
            p = subprocess.run([sys.executable, "-E", "-s", "-m", "unittest", "-q", f"test_{name}"], cwd=d,
                               capture_output=True, text=True, timeout=30)
            return p.returncode == 0, (p.stdout + p.stderr)[-1500:]
        except subprocess.TimeoutExpired:
            return False, "tests timed out after 30 s"


def job(name, spec, results):
    msgs = [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"[run {NONCE}]\n{spec}\nReturn only the code for {name}.py."}]
    toks, rec = 0, {"job": name, "pass": False, "rounds": 0}
    results[name] = rec   # visible even if the 10-minute limit cuts the job off
    try:
        for rnd in range(ROUNDS):
            text, n = chat(msgs, name, rnd)
            toks += n
            code = extract(text)
            ok, out = run_tests(name, code)
            rec.update(rounds=rnd + 1, tokens=toks)
            if ok:
                rec.update({"pass": True, "done_s": round(time.time() - T0, 1)})
                break
            msgs += [{"role": "assistant", "content": text},
                     {"role": "user", "content": f"The hidden tests failed:\n{out}\nFix it and return the whole file."}]
        rec.setdefault("done_s", round(time.time() - T0, 1))
    except Exception as e:  # noqa: BLE001  (a timeout or HTTP error counts as a failed job, with the reason kept)
        rec.update(error=str(e)[:200], done_s=round(time.time() - T0, 1), tokens=toks)
    results[name] = rec


results = {}
threads = [threading.Thread(target=job, args=(n, s, results), daemon=True) for n, s in JOBS.items()]
[t.start() for t in threads]
for t in threads:
    t.join(max(0, LIMIT_S - (time.time() - T0)))
wall = time.time() - T0
for n in JOBS:
    results.setdefault(n, {"job": n, "pass": False, "error": "still running at the 10-minute limit"})
summary = {"label": LABEL, "url": URL, "model": MODEL, "effort": None if CLOUD else EFFORT, "sampling": SAMPLING, "cloud": CLOUD, "max_tokens": MAX_TOKENS, "rounds": ROUNDS, "nonce": NONCE, "started": T0, "wall_s": round(wall, 1),
           "passed": sum(r["pass"] for r in results.values()), "jobs": len(JOBS),
           "tokens": sum(r.get("tokens", 0) for r in results.values()), "results": results, "events": events}
json.dump(summary, open(OUT, "w"), indent=1)
print(f"{LABEL}: wall {wall:.0f} s, passed {summary['passed']}/{len(JOBS)}, {summary['tokens']} completion tokens")
for r in sorted(results.values(), key=lambda r: r.get("done_s", 1e9)):
    print(f"  {r['job']:<10} {'PASS' if r['pass'] else 'FAIL'}  rounds {r.get('rounds', '?')}  done {r.get('done_s', '?')} s"
          + (f"  ({r['error']})" if r.get("error") else ""))
