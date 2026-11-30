#!/usr/bin/env python3
"""The 14:28 pinball prompt (prompt.txt) on one engine, for the Inkling-vs-Halogen pinball comparison (29 Nov night).

  both.py inkling|halogen BASE MODEL OUTDIR [PLAN] [CODEMAX]

Same budget for both: plan (thinking) up to PLAN tokens, then the code up to CODEMAX, temperature 0.7.
inkling: raw two-phase prompt like gen2.py (effort low; checked against /tokenize); a plan that hits the cap is closed
with one sentence. halogen: chat API, reasoning_effort low, max_thinking_tokens=PLAN (Halogen closes it itself).
Writes OUTDIR/{plan.md,index.html,stats.json}.
"""
import json, os, re, sys, time, urllib.request
ENG, B, M, OUT = sys.argv[1:5]
PLAN = int(sys.argv[5]) if len(sys.argv) > 5 else 4096
CODEMAX = int(sys.argv[6]) if len(sys.argv) > 6 else 20000
os.makedirs(OUT, exist_ok=True)
user = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompt.txt")).read()

def post(path, body):
    req = urllib.request.Request(B + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=7200)

def sse(r):
    for raw in r:
        line = raw.decode("utf-8", "replace").strip()
        if line.startswith("data:") and line[5:].strip() != "[DONE]":
            yield json.loads(line[5:])

t_go = time.time()
if ENG == "inkling":
    head = ("<|message_system|><|content_text|>Thinking effort level: 0.2<|end_message|><|message_user|>"
            "<|content_text|>" + user + "<|end_message|>")
    chat = json.load(post("/tokenize", {"model": M, "messages": [{"role": "user", "content": user}],
                                        "chat_template_kwargs": {"reasoning_effort": "low"}}))["tokens"]
    raw = json.load(post("/tokenize", {"model": M, "prompt": head, "add_special_tokens": False}))["tokens"]
    assert raw == chat, "raw prompt does not match the chat template"
    def stream(prompt, mx):
        body = {"model": M, "prompt": prompt, "max_tokens": mx, "stream": True, "temperature": 0.7,
                "stream_options": {"include_usage": True}, "skip_special_tokens": False, "stop": ["<|end_message|>"]}
        t0 = time.time(); tf = tl = None; out = []; usage = finish = None
        for ev in sse(post("/v1/completions", body)):
            usage = ev.get("usage") or usage
            for ch in ev.get("choices") or []:
                finish = ch.get("finish_reason") or finish
                if ch.get("text"):
                    tl = time.time(); tf = tf or tl; out.append(ch["text"])
        ct = usage["completion_tokens"] if usage else 0
        return "".join(out), {"tokens": ct, "finish": finish, "ttft_s": round((tf or t0) - t0, 2),
                              "s": round((tl or t0) - (tf or t0), 1),
                              "tok_s": round((ct - 1) / (tl - tf), 1) if tf and tl and tl > tf else None}
    p1 = head + "<|message_model|><|content_thinking|>"
    plan, s1 = stream(p1, PLAN)
    if s1["finish"] == "length":
        plan = plan.rsplit("\n", 1)[0] + "\n\nThat is enough planning. I will now write the complete file in one code block."
    code, s2 = stream(p1 + plan + "<|end_message|><|message_model|><|content_text|>```html\n", CODEMAX)
    html = code.split("```")[0]; closed = "```" in code
else:
    body = {"model": M, "messages": [{"role": "user", "content": user}], "stream": True, "temperature": 0.7,
            "stream_options": {"include_usage": True}, "max_tokens": PLAN + CODEMAX,
            "reasoning_effort": "low", "max_thinking_tokens": PLAN}
    t0 = time.time(); tr0 = tr1 = tc0 = tc1 = None; rs, cs = [], []; usage = finish = None
    for ev in sse(post("/v1/chat/completions", body)):
        usage = ev.get("usage") or usage
        for ch in ev.get("choices") or []:
            finish = ch.get("finish_reason") or finish
            d = ch.get("delta") or {}; now = time.time()
            if d.get("reasoning_content"): tr1 = now; tr0 = tr0 or now; rs.append(d["reasoning_content"])
            if d.get("content"): tc1 = now; tc0 = tc0 or now; cs.append(d["content"])
    plan = "".join(rs); text = "".join(cs)
    m = re.search(r"```[a-zA-Z]*\n(.*?)(```|$)", text, re.S)
    html = m.group(1) if m else text; closed = bool(m and m.group(2) == "```")
    ct = (usage or {}).get("completion_tokens", 0)
    rt = ((usage or {}).get("completion_tokens_details") or {}).get("reasoning_tokens", 0) or 0
    s1 = {"tokens": rt, "s": round((tr1 or 0) - (tr0 or 0), 1) if tr0 else 0, "ttft_s": round((tr0 or tc0 or t0) - t0, 2)}
    s2 = {"tokens": ct - rt, "finish": finish, "s": round((tc1 or 0) - (tc0 or 0), 1) if tc0 else 0,
          "tok_s": round((ct - rt - 1) / (tc1 - tc0), 1) if tc0 and tc1 and tc1 > tc0 else None}
open(os.path.join(OUT, "plan.md"), "w").write(plan)
open(os.path.join(OUT, "index.html"), "w").write(html)
st = {"engine": ENG, "model": M, "plan_cap": PLAN, "code_cap": CODEMAX, "temperature": 0.7, "plan": s1, "code": s2,
      "closed_block": closed, "html_lines": html.count("\n"), "wall_s": round(time.time() - t_go, 1)}
json.dump(st, open(os.path.join(OUT, "stats.json"), "w"), indent=1)
print(json.dumps(st), flush=True)
