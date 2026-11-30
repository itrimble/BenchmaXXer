#!/usr/bin/env python3
"""A multi-section prompt (layout JSON, design, one index.html, next steps) on one engine (29 Nov night).

  sections.py inkling|halogen BASE MODEL PROMPTFILE OUTDIR [PLAN] [MAXOUT]

Plan (thinking) up to PLAN tokens, then the reply up to MAXOUT, temperature 0.7. inkling: raw two-phase prompt like
both.py (effort low; checked against /tokenize) but the reply is left open, since it starts with the JSON section;
a plan that hits the cap is closed with one sentence. halogen: chat API, reasoning_effort low,
max_thinking_tokens=PLAN. Writes plan.md, reply.md, index.html (the first ```html block, else the first block that
holds <canvas), layout.json (the first ```json block, if it parses) and stats.json.
"""
import json, os, re, sys, time, urllib.request
ENG, B, M, PF, OUT = sys.argv[1:6]
PLAN = int(sys.argv[6]) if len(sys.argv) > 6 else 4096
MAXOUT = int(sys.argv[7]) if len(sys.argv) > 7 else 24000
os.makedirs(OUT, exist_ok=True)
user = open(PF).read()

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
        return "".join(out), {"tokens": ct, "finish": finish, "s": round((tl or t0) - (tf or t0), 1),
                              "tok_s": round((ct - 1) / (tl - tf), 1) if tf and tl and tl > tf else None}
    p1 = head + "<|message_model|><|content_thinking|>"
    plan, s1 = stream(p1, PLAN)
    if s1["finish"] == "length":
        plan = plan.rsplit("\n", 1)[0] + "\n\nThat is enough planning. I will now write every section, with the complete file."
    text, s2 = stream(p1 + plan + "<|end_message|><|message_model|><|content_text|>", MAXOUT)
else:
    body = {"model": M, "messages": [{"role": "user", "content": user}], "stream": True, "temperature": 0.7,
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
    ct = (usage or {}).get("completion_tokens", 0)
    rt = ((usage or {}).get("completion_tokens_details") or {}).get("reasoning_tokens", 0) or 0
    s1 = {"tokens": rt, "s": round((tr1 or 0) - (tr0 or 0), 1) if tr0 else 0}
    s2 = {"tokens": ct - rt, "finish": finish, "s": round((tc1 or 0) - (tc0 or 0), 1) if tc0 else 0,
          "tok_s": round((ct - rt - 1) / (tc1 - tc0), 1) if tc0 and tc1 and tc1 > tc0 else None}
blocks = re.findall(r"```([a-zA-Z]*)\n(.*?)(?:```|$)", text, re.S)
html = next((b for lang, b in blocks if lang.lower() == "html"), None) or next((b for _, b in blocks if "<canvas" in b), "")
layout = next((b for lang, b in blocks if lang.lower() == "json"), None)
try:
    layout_ok = bool(layout) and json.loads(layout) is not None
except ValueError:
    layout_ok = False
open(os.path.join(OUT, "plan.md"), "w").write(plan)
open(os.path.join(OUT, "reply.md"), "w").write(text)
open(os.path.join(OUT, "index.html"), "w").write(html)
if layout: open(os.path.join(OUT, "layout.json"), "w").write(layout)
sections = {s: (s in text.upper()) for s in ("PLAYFIELD DATA", "GAME DESIGN", "IMPLEMENTATION CODE", "ASSETS AND NEXT STEPS")}
st = {"engine": ENG, "model": M, "prompt": os.path.basename(PF), "plan_cap": PLAN, "out_cap": MAXOUT, "temperature": 0.7,
      "plan": s1, "reply": s2, "sections": sections, "layout_json_parses": layout_ok, "html_lines": html.count("\n"),
      "blocks": [l or "-" for l, _ in blocks], "wall_s": round(time.time() - t_go, 1)}
json.dump(st, open(os.path.join(OUT, "stats.json"), "w"), indent=1)
print(json.dumps(st), flush=True)
