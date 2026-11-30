#!/usr/bin/env python3
"""One fix-the-launch turn on a styled pinball run (30 Nov morning).

  fix.py inkling|halogen BASE MODEL PROMPTFILE PREVDIR FIXFILE OUTDIR [PLAN] [MAXOUT]

The conversation is: the original prompt, the model's own earlier reply (PREVDIR/reply.md, its plan left out), and
FIXFILE (what a play-test saw). Same settings as sections.py: temperature 0.7, effort low, plan up to PLAN tokens.
inkling: the chat template renders the three turns (/tokenize then /detokenize, checked by re-tokenizing), then the
same raw two-phase plan + reply as sections.py. halogen: chat API. Writes plan.md, reply.md, index.html, stats.json.
"""
import json, os, re, sys, time, urllib.request
ENG, B, M, PF, PREV, FF, OUT = sys.argv[1:8]
PLAN = int(sys.argv[8]) if len(sys.argv) > 8 else 3072
MAXOUT = int(sys.argv[9]) if len(sys.argv) > 9 else 24000
os.makedirs(OUT, exist_ok=True)
msgs = [{"role": "user", "content": open(PF).read()},
        {"role": "assistant", "content": open(os.path.join(PREV, "reply.md")).read()},
        {"role": "user", "content": open(FF).read()}]

def post(path, body):
    req = urllib.request.Request(B + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=7200)

def sse(r):
    for raw in r:
        line = raw.decode("utf-8", "replace").strip()
        if line.startswith("data:") and line[5:].strip() != "[DONE]":
            yield json.loads(line[5:])

t_go = time.time(); prompt_tokens = None
if ENG == "inkling":
    chat = json.load(post("/tokenize", {"model": M, "messages": msgs,
                                        "chat_template_kwargs": {"reasoning_effort": "low"}}))["tokens"]
    head = json.load(post("/detokenize", {"model": M, "tokens": chat}))["prompt"]
    raw = json.load(post("/tokenize", {"model": M, "prompt": head, "add_special_tokens": False}))["tokens"]
    assert raw == chat, "detokenized prompt does not re-tokenize to the chat template"
    assert head.endswith("<|end_message|>") and "Thinking effort level: 0.2" in head, head[-200:]
    prompt_tokens = len(chat)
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
        return "".join(out), {"tokens": ct, "finish": finish, "s": round((tl or t0) - (tf or t0), 1),
                              "tok_s": round((ct - 1) / (tl - tf), 1) if tf and tl and tl > tf else None}
    p1 = head + "<|message_model|><|content_thinking|>"
    plan, s1 = stream(p1, PLAN)
    if s1["finish"] == "length":
        plan = plan.rsplit("\n", 1)[0] + "\n\nThat is enough planning. I will now write the complete corrected file."
    text, s2 = stream(p1 + plan + "<|end_message|><|message_model|><|content_text|>", MAXOUT)
else:
    body = {"model": M, "messages": msgs, "stream": True, "temperature": 0.7,
            "stream_options": {"include_usage": True}, "max_tokens": PLAN + MAXOUT,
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
    ct = (usage or {}).get("completion_tokens", 0); prompt_tokens = (usage or {}).get("prompt_tokens")
    rt = ((usage or {}).get("completion_tokens_details") or {}).get("reasoning_tokens", 0) or 0
    s1 = {"tokens": rt, "s": round((tr1 or 0) - (tr0 or 0), 1) if tr0 else 0}
    s2 = {"tokens": ct - rt, "finish": finish, "s": round((tc1 or 0) - (tc0 or 0), 1) if tc0 else 0,
          "tok_s": round((ct - rt - 1) / (tc1 - tc0), 1) if tc0 and tc1 and tc1 > tc0 else None}
blocks = re.findall(r"```([a-zA-Z]*)\n(.*?)(?:```|$)", text, re.S)
html = next((b for lang, b in blocks if lang.lower() == "html"), None) or next((b for _, b in blocks if "<canvas" in b), "")
open(os.path.join(OUT, "plan.md"), "w").write(plan)
open(os.path.join(OUT, "reply.md"), "w").write(text)
open(os.path.join(OUT, "index.html"), "w").write(html)
st = {"engine": ENG, "model": M, "turn": "fix-launch", "previous": os.path.basename(PREV.rstrip("/")),
      "fix_message": os.path.basename(FF), "prompt_tokens": prompt_tokens, "plan_cap": PLAN, "out_cap": MAXOUT,
      "temperature": 0.7, "plan": s1, "reply": s2, "html_lines": html.count("\n"),
      "blocks": [l or "-" for l, _ in blocks], "wall_s": round(time.time() - t_go, 1)}
json.dump(st, open(os.path.join(OUT, "stats.json"), "w"), indent=1)
print(json.dumps(st), flush=True)
