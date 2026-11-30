#!/usr/bin/env python3
"""16 different single-file web apps at once on the deployed tuned preset (29 Nov evening).

  art16.py BASE MODEL OUTDIR [N] [PLAN] [CODEMAX] [ONLY]

Each artifact: the chat template's prompt (effort low; checked token for token against /tokenize), plan up to PLAN
tokens; if the plan hits the cap, close it with one sentence; then the reply opens with ```html and runs to the
closing fence or CODEMAX. All N start together. Server usage counts tokens. Writes OUTDIR/NN-slug/{plan.md,
index.html,stats.json} and OUTDIR/summary.json. ONLY = comma list of indexes to run (for the run-alone baseline).
"""
import json
import os
import sys
import threading
import time
import urllib.request

BASE, MODEL, OUT = sys.argv[1:4]
N = int(sys.argv[4]) if len(sys.argv) > 4 else 16
PLAN = int(sys.argv[5]) if len(sys.argv) > 5 else 2048
CODEMAX = int(sys.argv[6]) if len(sys.argv) > 6 else 12000
ONLY = [int(x) for x in sys.argv[7].split(",")] if len(sys.argv) > 7 else None
LEAD = ("Write a complete, self-contained single index.html file (HTML, CSS and JavaScript in one file, no external "
        "libraries, fonts, images or network requests) for the following. It must work when opened directly in a "
        "browser. Output only the code. ")
APPS = [
    ("tidepool", "A tide-pool simulation on a canvas: crabs, snails and fish wander, eat algae that regrows, and "
                 "reproduce; sliders for algae growth and population; a small live population chart."),
    ("focus-timer", "A focus timer with 25/5 minute cycles, a task list with add, complete and delete, a daily "
                    "count of finished cycles, and everything saved in localStorage."),
    ("orbit-sandbox", "A gravity sandbox: click and drag to launch planets around a star, n-body gravity with "
                      "sub-stepping, collisions merge bodies, trails, pause and reset buttons."),
    ("markdown-notes", "A notes app with a list of notes, a Markdown editor and a live preview (write your own small "
                       "Markdown parser for headings, bold, italics, lists, links and code), saved in localStorage."),
    ("maze-lab", "A maze generator (recursive backtracker) and solver (A*) visualiser with size and speed controls, "
                 "animated generation and the solved path drawn in a second colour."),
    ("unit-converter", "A unit converter for length, mass, temperature, volume and speed, with swap, a precision "
                       "setting and the last ten conversions in a history list."),
    ("fireworks", "A fireworks show on a canvas: click to launch shells that burst into coloured particles with "
                  "gravity and fade, plus Web Audio bangs generated in code and a mute button."),
    ("habit-grid", "A habit tracker: add habits, a month grid per habit to tick days, current and best streaks, "
                   "month navigation, all saved in localStorage."),
    ("rocket-lander", "An original rocket-landing game: a small ship over randomly generated hilly terrain with one "
                      "flat pad, thrust and rotation on the arrow keys, fuel, speed limits for a safe landing, score "
                      "and restart."),
    ("kanban", "A Kanban board with To do, Doing and Done columns, cards you can add, edit, delete and drag between "
               "columns, saved in localStorage."),
    ("sort-visualiser", "A sorting visualiser for bubble, insertion, merge and quick sort on bars, with speed and "
                        "size controls, comparison and swap counters, and a run button per algorithm."),
    ("typing-trainer", "A typing trainer that shows a random paragraph, highlights correct and wrong characters as "
                       "you type, and reports words per minute and accuracy at the end, with a best score saved."),
    ("pixel-editor", "A pixel art editor: a 32x32 grid, a palette with a custom colour picker, pencil, fill and "
                     "eraser tools, undo, and export of the drawing as a PNG download."),
    ("ore-drone", "An original top-down game: steer a mining drone with WASD around an asteroid field, collect ore "
                  "crystals, avoid drifting rocks, battery drains over time and recharges at the base, score and "
                  "game over screen."),
    ("expense-splitter", "An expense splitter: add people and expenses (who paid, amount, who shares it), show each "
                         "person's balance and the fewest payments that settle everything."),
    ("weather-board", "A weather-style dashboard driven by generated sample data (no network): a city picker, "
                      "current conditions, a 7-day forecast row and a temperature line chart drawn in SVG."),
][:N]


def post(path, body, timeout=3600):
    req = urllib.request.Request(BASE + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


def head_for(user):
    head = ("<|message_system|><|content_text|>Thinking effort level: 0.2<|end_message|><|message_user|>"
            "<|content_text|>" + user + "<|end_message|>")
    chat = json.load(post("/tokenize", {"model": MODEL, "messages": [{"role": "user", "content": user}],
                                        "chat_template_kwargs": {"reasoning_effort": "low"}}))["tokens"]
    raw = json.load(post("/tokenize", {"model": MODEL, "prompt": head, "add_special_tokens": False}))["tokens"]
    assert raw == chat, "raw prompt does not match the chat template"
    return head


def stream(prompt, max_tokens):
    body = {"model": MODEL, "prompt": prompt, "max_tokens": max_tokens, "stream": True, "temperature": 0.7,
            "stream_options": {"include_usage": True}, "skip_special_tokens": False, "stop": ["<|end_message|>"]}
    t0 = time.time(); tf = tl = None; out = []; usage = finish = None
    with post("/v1/completions", body) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                continue
            ev = json.loads(line[5:]); usage = ev.get("usage") or usage
            for ch in ev.get("choices") or []:
                finish = ch.get("finish_reason") or finish
                if ch.get("text"):
                    tl = time.time(); tf = tf or tl; out.append(ch["text"])
    ct = usage["completion_tokens"] if usage else 0
    return "".join(out), {"tokens": ct, "finish": finish, "ttft_s": round((tf or t0) - t0, 2),
                          "decode_s": round((tl or t0) - (tf or t0), 1),
                          "tok_s": round((ct - 1) / (tl - tf), 1) if tf and tl and tl > tf else None}


def one(i, slug, desc, results, t_go):
    d = os.path.join(OUT, f"{i:02d}-{slug}"); os.makedirs(d, exist_ok=True)
    head = head_for(LEAD + desc)
    t0 = time.time()
    p1 = head + "<|message_model|><|content_thinking|>"
    plan, s1 = stream(p1, PLAN)
    if s1["finish"] == "length":
        plan = plan.rsplit("\n", 1)[0] + "\n\nThat is enough planning. I will now write the complete file in one code block."
    open(os.path.join(d, "plan.md"), "w").write(plan)
    code, s2 = stream(p1 + plan + "<|end_message|><|message_model|><|content_text|>```html\n", CODEMAX)
    html = code.split("```")[0]
    open(os.path.join(d, "index.html"), "w").write(html)
    st = {"i": i, "slug": slug, "plan": s1, "code": s2, "closed_block": "```" in code, "html_lines": html.count("\n"),
          "start_s": round(t0 - t_go, 1), "done_s": round(time.time() - t_go, 1), "wall_s": round(time.time() - t0, 1)}
    json.dump(st, open(os.path.join(d, "stats.json"), "w"), indent=1)
    results.append(st)
    print(json.dumps({k: st[k] for k in ("i", "slug", "done_s", "html_lines", "closed_block")}
                     | {"plan_tok": s1["tokens"], "code_tok": s2["tokens"], "code_tok_s": s2["tok_s"]}), flush=True)


os.makedirs(OUT, exist_ok=True)
idx = ONLY if ONLY is not None else list(range(len(APPS)))
results, threads = [], []
t_go = time.time()
for i in idx:
    th = threading.Thread(target=one, args=(i, *APPS[i], results, t_go)); th.start(); threads.append(th)
for th in threads:
    th.join()
wall = time.time() - t_go
tot = sum(r["plan"]["tokens"] + r["code"]["tokens"] for r in results)
summary = {"n": len(results), "plan_cap": PLAN, "code_cap": CODEMAX, "temperature": 0.7, "wall_s": round(wall, 1),
           "total_tokens": tot, "total_tok_s": round(tot / wall, 1),
           "code_tokens": sum(r["code"]["tokens"] for r in results), "results": sorted(results, key=lambda r: r["i"])}
json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"), indent=1)
print("SUMMARY", json.dumps({k: summary[k] for k in ("n", "wall_s", "total_tokens", "total_tok_s", "code_tokens")}), flush=True)
