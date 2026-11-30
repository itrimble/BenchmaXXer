#!/usr/bin/env python3
"""wt_bench.py: speed + gate harness for one OpenAI-compatible server (Halogen, StrixFold, llama-server). Stdlib only.

Adapted from sybil-solutions/inference-optimisation-skill scripts/bench.py (MIT, (c) sybil-solutions): the same rules
(token counts from server usage, never stream chunks; a fixed prompt panel; medians; unique cold prompts for prefill;
needles for long context; loop flag), plus what this tuning needs: code and prose decode reported separately (draft
acceptance differs about 2x between them), sha256 of every greedy output for greedy-equivalence against the control,
a warm-turn prefix-cache check, and the GPU's power, edge temperature and clock per phase from wt_sampler.py.

  wt_bench.py run --base http://127.0.0.1:18102 --model ID --name NAME --engine halogen|strixfold|llamacpp
                  --out-dir DIR [--reps 2] [--prefill 2000,8000,32000] [--needle 32000] [--cache-check 16000]
                  [--conc 0] [--config-json FILE] [--no-sampler]
  wt_bench.py stats RUN.json SAMPLER.csv LABEL     # add another box's per-phase power/temp to a finished run
  wt_bench.py show LEDGER.jsonl

Decode: greedy, thinking off, max_tokens 384, 3 code + 3 prose prompts x --reps (default 2 -> 6 samples of each kind).
tok/s = (completion_tokens - 1) / (t_last_delta - t_first_delta). Prompts are fixed (no nonce) so a config's outputs
can be compared byte for byte with the control's (greedy-equivalence). Prefill: prompt_tokens / TTFT on a unique cold
prompt (nonce first). Results: DIR/NAME.json and one line appended to DIR/ledger.jsonl.
"""
import argparse, hashlib, json, os, random, socket, statistics, string, subprocess, sys, time, urllib.request, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = [
    "Write a complete Python module implementing a thread-safe LRU cache class with get, put, delete and resize "
    "methods, type hints and docstrings, followed by pytest unit tests. Output only code.",
    "Write a bash script that backs up a directory to a timestamped tar.gz, keeps only the last 7 backups, logs to "
    "syslog and exits non-zero on any failure. Output only the script.",
    "Write a TypeScript function that parses an ISO 8601 duration such as P3DT4H5M into seconds, with JSDoc and five "
    "Jest tests covering edge cases. Output only code.",
]
PROSE = [
    "Write a long, flowing essay about the history of lighthouses: their construction, the keepers who lived in them, "
    "and how automation changed coastal life. Use full paragraphs, no lists.",
    "Explain to a new homeowner, in plain paragraphs, how a heat pump works, when it is cheaper to run than a gas "
    "furnace, and what to ask an installer.",
    "Write a short story of about 500 words about a night-shift baker in a small mountain town who finds a letter "
    "hidden in a sack of flour.",
]
WORDS = ("time year people way day man thing woman life child world school state family student group country "
         "problem hand part place case week company system program question work government number night point "
         "home water room mother area money story fact month lot right study book eye job word business issue side "
         "kind head house service friend father power hour game line end member law car city community name "
         "president team minute idea kid body information back parent face others level office door health person "
         "art war history party result change morning reason research girl guy moment air teacher force education "
         "river mountain garden window bridge engine signal market winter summer letter music paper energy plant "
         "station island forest metal glass stone silver copper ocean valley harbor lantern canvas pocket ribbon").split()
NO_THINK = {"chat_template_kwargs": {"enable_thinking": False}}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


class Client:
    def __init__(self, base, model, extra=None):
        self.base, self.model, self.extra = base.rstrip("/"), model, dict(extra or {})

    def models(self):
        with urllib.request.urlopen(self.base + "/v1/models", timeout=10) as r:
            return json.load(r)

    def chat(self, messages, max_tokens, temperature=0.0, extra=None, timeout=3600):
        body = {"model": self.model, "messages": messages, "max_tokens": max_tokens, "stream": True,
                "stream_options": {"include_usage": True}, "temperature": temperature}
        body.update(self.extra)
        body.update(extra or {})
        req = urllib.request.Request(self.base + "/v1/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        t0 = time.time(); tf = tl = None; text, reasoning = [], []; usage = timings = None; finish = None
        with urllib.request.urlopen(req, timeout=timeout) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                ev = json.loads(data)
                if ev.get("usage"):
                    usage = ev["usage"]
                if ev.get("timings"):
                    timings = ev["timings"]
                for ch in ev.get("choices") or []:
                    finish = ch.get("finish_reason") or finish
                    d = ch.get("delta") or {}
                    c, rc = d.get("content") or "", d.get("reasoning_content") or d.get("reasoning") or ""
                    if c or rc or d.get("tool_calls"):
                        now = time.time(); tf = tf or now; tl = now
                    text.append(c); reasoning.append(rc)
        t_end = time.time()
        ct = (usage or {}).get("completion_tokens"); pt = (usage or {}).get("prompt_tokens")
        dec = (ct - 1) / (tl - tf) if ct and ct > 1 and tf and tl and tl > tf else None
        det = (usage or {}).get("prompt_tokens_details") or {}
        return {"t0": t0, "t_end": t_end, "ttft": (tf - t0) if tf else None, "decode": dec, "completion_tokens": ct,
                "prompt_tokens": pt, "cached_tokens": det.get("cached_tokens"), "finish": finish,
                "text": "".join(text), "reasoning": "".join(reasoning), "timings": timings}


def looping(text, n=8, thresh=0.5):
    w = text.split()
    grams = [tuple(w[i:i + n]) for i in range(max(0, len(w) - n))]
    return len(grams) > 50 and 1 - len(set(grams)) / len(grams) > thresh


def filler(n_words, rng):
    return " ".join(rng.choice(WORDS) for _ in range(n_words))


def needle_doc(tokens, seed, needles=3):
    rng = random.Random(seed)
    n_words = int(tokens * 0.97)
    words = filler(n_words, rng).split()
    codes = ["".join(rng.choices(string.ascii_uppercase + string.digits, k=8)) for _ in range(needles)]
    for i, c in enumerate(reversed(codes)):  # insert deepest first so earlier positions do not shift
        k = needles - i
        words.insert(int(n_words * k / (needles + 1)), f". The secret code number {k} is {c}. ")
    head = f"Document id {uuid.uuid4().hex}.\n"
    q = ("\n\nList every secret code number and its value that appears in the document above, one per line as "
         "'N: CODE'. Answer only with the codes.")
    return head + " ".join(words) + q, codes


class Sampler:
    def __init__(self, path):
        self.path, self.p = path, None

    def start(self):
        self.p = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "wt_sampler.py"), self.path, "1"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop(self):
        if self.p:
            self.p.terminate(); self.p.wait(10)


def phase_stats(csv_path, windows):
    """Per phase: median GPU power, max/median edge temp, median sclk, max CPU Tctl, max GTT."""
    rows = []
    try:
        for i, line in enumerate(open(csv_path)):
            if i == 0:
                hdr = line.strip().split(","); continue
            v = line.strip().split(",")
            rows.append({h: (float(x) if x else None) for h, x in zip(hdr, v)})
    except OSError:
        return {}
    out = {}
    for ph, spans in windows.items():
        sel = [r for r in rows if any(a <= r["epoch"] <= b for a, b in spans)]
        col = lambda k: [r[k] for r in sel if r.get(k) is not None]
        if not sel:
            continue
        p, t, s, c, g = col("gpu_power_w"), col("gpu_edge_c"), col("gpu_sclk_mhz"), col("cpu_tctl_c"), col("gtt_used_gib")
        out[ph] = {"n": len(sel), "power_w_med": round(statistics.median(p), 1) if p else None,
                   "power_w_max": round(max(p), 1) if p else None,
                   "edge_c_med": round(statistics.median(t), 1) if t else None, "edge_c_max": max(t) if t else None,
                   "sclk_mhz_med": round(statistics.median(s)) if s else None,
                   "cpu_tctl_c_max": max(c) if c else None, "gtt_gib_max": round(max(g), 2) if g else None}
    return out


def run(a):
    extra = dict(NO_THINK)
    if a.extra_json:
        extra.update(json.loads(a.extra_json))
    cl = Client(a.base, a.model, extra)
    os.makedirs(a.out_dir, exist_ok=True)
    res = {"name": a.name, "engine": a.engine, "host": socket.gethostname(), "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "base": a.base, "model": a.model, "sampling": "greedy (temperature 0), thinking off", "request_extra": extra}
    if a.config_json:
        res["config"] = json.load(open(a.config_json))
    flags, windows = [], {}
    win = lambda ph, r: windows.setdefault(ph, []).append((r["t0"], r["t_end"]))
    csv = os.path.join(a.out_dir, a.name + ".sampler.csv")
    smp = Sampler(csv)
    if not a.no_sampler:
        smp.start()
    try:
        res["models"] = cl.models().get("data", [{}])[0].get("id")
        cl.chat([{"role": "user", "content": "Say hello."}], 16)  # warm-up, not measured
        r = cl.chat([{"role": "user", "content": f"[{uuid.uuid4().hex[:8]}] Reply with the single word: ready"}], 8)
        res["ttft_short_ms"] = round(r["ttft"] * 1000, 1) if r["ttft"] else None
        if not a.no_decode:
            dec = {"code": [], "prose": []}; outs = {}
            for rep in range(a.reps):
                for kind, panel in (("code", CODE), ("prose", PROSE)):
                    for i, p in enumerate(panel):
                        r = cl.chat([{"role": "user", "content": p}], a.max_tokens)
                        win("decode", r)
                        if r["decode"]:
                            dec[kind].append(round(r["decode"], 2))
                        key = f"{kind}{i}"
                        h = sha(r["reasoning"] + "\x00" + r["text"])
                        if rep == 0:
                            outs[key] = {"sha256": h, "tokens": r["completion_tokens"], "head": r["text"][:120]}
                        elif outs[key]["sha256"] != h:
                            # a note, not a flag: with a resume-anywhere prompt cache (Halogen's default) a repeat
                            # prompt resumes from a cached state, and that answer may legitimately differ. The
                            # greedy-equivalence gate compares rep 0 against the control's rep 0.
                            outs[key]["rep_mismatch"] = True; res.setdefault("notes", []).append(f"REP_DIFF {key}")
                        if looping(r["text"]):
                            flags.append("LOOP")
                        if r.get("timings") and "timings_sample" not in res:
                            res["timings_sample"] = r["timings"]
                    log(f"rep {rep} {kind}", dec[kind][-len(panel):])
            for kind in dec:
                v = dec[kind]
                res[f"decode_{kind}_med"] = round(statistics.median(v), 2) if v else None
                res[f"decode_{kind}_all"] = v
            allv = dec["code"] + dec["prose"]
            res["decode_all_med"] = round(statistics.median(allv), 2) if allv else None
            res["outputs"] = outs
            log("decode code", res["decode_code_med"], "prose", res["decode_prose_med"])
        rng = random.Random(f"{a.name}-{time.time_ns()}")
        for L in [int(x) for x in a.prefill.split(",") if x]:
            vals = []
            for k in range(a.prefill_reps):
                prompt = (f"Document id {uuid.uuid4().hex}.\n{filler(int(L * 0.97), rng)}\n\n"
                          "Reply with one word: the first word of the document after the id.")
                r = cl.chat([{"role": "user", "content": prompt}], 2)
                win("prefill", r)
                if r["prompt_tokens"] and r["ttft"]:
                    vals.append({"tokens": r["prompt_tokens"], "ttft_s": round(r["ttft"], 3),
                                 "tok_s": round(r["prompt_tokens"] / r["ttft"], 1), "cached": r["cached_tokens"]})
            res[f"prefill_{L}"] = {"runs": vals, "tok_s_med": round(statistics.median([v["tok_s"] for v in vals]), 1) if vals else None}
            log(f"prefill ~{L}", res[f"prefill_{L}"]["tok_s_med"], [v["tokens"] for v in vals])
        if a.cache_check:
            doc = f"Document id {uuid.uuid4().hex}.\n" + filler(a.cache_check, rng)
            turns = []
            for q in ("Reply with one word: the first word of the document after the id.",
                      "Reply with one word: the last word of the document."):
                r = cl.chat([{"role": "user", "content": doc}, {"role": "user", "content": q}], 8)
                win("prefill", r)
                turns.append({"prompt_tokens": r["prompt_tokens"], "ttft_s": round(r["ttft"], 3) if r["ttft"] else None,
                              "cached_tokens": r["cached_tokens"]})
            res["cache_check"] = {"doc_tokens": a.cache_check, "cold": turns[0], "warm": turns[1]}
            log("cache check", res["cache_check"])
        for L in [int(x) for x in (a.needle or "").split(",") if x]:
            prompt, codes = needle_doc(L, seed=L)
            r = cl.chat([{"role": "user", "content": prompt}], 200)
            win("needle", r)
            got = sum(c in (r["text"] + r["reasoning"]) for c in codes)
            res[f"needle_{L}"] = {"prompt_tokens": r["prompt_tokens"], "ttft_s": round(r["ttft"], 1) if r["ttft"] else None,
                                  "prefill_tok_s": round(r["prompt_tokens"] / r["ttft"], 1) if r["prompt_tokens"] and r["ttft"] else None,
                                  "found": f"{got}/{len(codes)}", "answer": r["text"][:200]}
            log(f"needle ~{L}", res[f"needle_{L}"])
            if got < len(codes):
                flags.append(f"NEEDLE_MISS_{L}")
        if a.conc and a.conc > 1:
            from concurrent.futures import ThreadPoolExecutor
            panel = CODE + PROSE
            with ThreadPoolExecutor(a.conc) as ex:
                rs = list(ex.map(lambda i: cl.chat([{"role": "user", "content": panel[i % len(panel)]}], a.max_tokens), range(a.conc)))
            for r in rs:
                win("conc", r)
            toks = sum(x["completion_tokens"] or 0 for x in rs)
            wall = max(x["t_end"] for x in rs) - min(x["t0"] for x in rs)
            res[f"c{a.conc}_aggregate"] = round(toks / wall, 2)
            log(f"c{a.conc} aggregate", res[f"c{a.conc}_aggregate"])
        res["ok"] = True
    except Exception as e:
        res.update(ok=False, error=repr(e)); flags.append("REQ_FAIL"); log("ERROR", repr(e))
    finally:
        smp.stop()
    res["windows"] = windows
    res["power"] = {"local": phase_stats(csv, windows)} if not a.no_sampler else {}
    res["flags"] = sorted(set(flags))
    json.dump(res, open(os.path.join(a.out_dir, a.name + ".json"), "w"), indent=1)
    slim = {k: v for k, v in res.items() if k not in ("windows", "outputs")}
    slim["output_sha256"] = {k: v["sha256"][:16] for k, v in res.get("outputs", {}).items()}
    with open(os.path.join(a.out_dir, "ledger.jsonl"), "a") as f:
        f.write(json.dumps(slim) + "\n")
    print(json.dumps(slim, indent=1))
    return res


def stats(path, csv, label):
    d = json.load(open(path))
    d.setdefault("power", {})[label] = phase_stats(csv, {k: [tuple(x) for x in v] for k, v in d["windows"].items()})
    json.dump(d, open(path, "w"), indent=1)
    print(json.dumps(d["power"], indent=1))


def show(path):
    rows = [json.loads(l) for l in open(path) if l.strip()]
    keys = ["decode_code_med", "decode_prose_med", "prefill_2000", "prefill_8000", "prefill_32000", "ttft_short_ms"]
    print("name".ljust(34) + "".join(k.replace("decode_", "").replace("_med", "")[:12].rjust(13) for k in keys) + "  flags")
    for d in rows:
        cells = []
        for k in keys:
            v = d.get(k)
            cells.append(str(v.get("tok_s_med") if isinstance(v, dict) else v)[:12].rjust(13))
        print(d.get("name", "?")[:34].ljust(34) + "".join(cells) + "  " + ",".join(d.get("flags", [])))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "stats":
        stats(*sys.argv[2:5]); sys.exit()
    if len(sys.argv) > 1 and sys.argv[1] == "show":
        show(sys.argv[2]); sys.exit()
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run"])
    ap.add_argument("--base", required=True); ap.add_argument("--model", required=True)
    ap.add_argument("--name", required=True); ap.add_argument("--engine", required=True)
    ap.add_argument("--out-dir", required=True); ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--max-tokens", type=int, default=384)
    ap.add_argument("--prefill", default="2000,8000,32000"); ap.add_argument("--prefill-reps", type=int, default=1)
    ap.add_argument("--needle", default=""); ap.add_argument("--cache-check", type=int, default=0)
    ap.add_argument("--conc", type=int, default=0); ap.add_argument("--config-json")
    ap.add_argument("--extra-json"); ap.add_argument("--no-sampler", action="store_true")
    ap.add_argument("--no-decode", action="store_true")
    run(ap.parse_args())
