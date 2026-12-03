"use strict";
// Code space: the Write Code editor and the Command Lines switch. Editing is local to this
// browser; agent runs and host execution are not wired in this checkout yet.
(() => {
  const { state } = window.lab;
  const SAMPLE = [
    "import json, time, urllib.request",
    "",
    'HOST = "http://127.0.0.1:18083"',
    'PROMPT = "Write a haiku about a GPU fan."',
    "",
    "def complete(prompt, n_predict=256):",
    '    body = json.dumps({"prompt": prompt, "n_predict": n_predict}).encode()',
    '    req = urllib.request.Request(HOST + "/completion", body,',
    '                                 {"Content-Type": "application/json"})',
    "",
    "    t0 = time.perf_counter()",
    "    with urllib.request.urlopen(req) as r:",
    "        out = json.loads(r.read())",
    "    return out, time.perf_counter() - t0",
    "",
    "out, wall = complete(PROMPT)",
    "",
    'print(f"{out[\'timings\'][\'predicted_per_second\']:.1f} tok/s")',
    'print(f"prefill {out[\'timings\'][\'prompt_per_second\']:.1f} tok/s")',
    'print(f"wall {wall:.2f} s")',
  ].join("\n");
  const KEY = "benchmaxxer.code.v1";
  const buffer = document.querySelector("#code-buffer");
  const gutter = document.querySelector("#code-gutter");
  const promptBox = document.querySelector("#code-prompt");
  const output = document.querySelector("#code-output-text");
  const write = document.querySelector("#code-write");
  const terminal = document.querySelector("#code-terminal");
  const modeWrite = document.querySelector("#cmode-write");
  const modeTerminal = document.querySelector("#cmode-terminal");
  if (!buffer) return;

  try { buffer.value = localStorage.getItem(KEY) || SAMPLE; } catch { buffer.value = SAMPLE; }

  function paintGutter() {
    const lines = buffer.value.split("\n").length;
    let text = "";
    for (let n = 1; n <= lines; n += 1) text += n + "\n";
    gutter.textContent = text;
    gutter.scrollTop = buffer.scrollTop;
  }
  function save() {
    try { localStorage.setItem(KEY, buffer.value); } catch { /* storage may be unavailable */ }
  }
  buffer.addEventListener("input", () => { paintGutter(); save(); });
  buffer.addEventListener("scroll", () => { gutter.scrollTop = buffer.scrollTop; });
  buffer.addEventListener("keydown", event => {
    if (event.key !== "Tab") return;
    event.preventDefault();
    const start = buffer.selectionStart;
    const end = buffer.selectionEnd;
    buffer.setRangeText("    ", start, end, "end");
    paintGutter(); save();
  });
  paintGutter();

  function setMode(name) {
    const writing = name !== "terminal";
    modeWrite.classList.toggle("active", writing);
    modeTerminal.classList.toggle("active", !writing);
    modeWrite.setAttribute("aria-selected", String(writing));
    modeTerminal.setAttribute("aria-selected", String(!writing));
    write.hidden = !writing;
    terminal.hidden = writing;
  }
  modeWrite.addEventListener("click", () => setMode("write"));
  modeTerminal.addEventListener("click", () => setMode("terminal"));

  const HINTS = {
    agent: "Fully autonomous: the agent edits and runs on the target machine. You read the log.",
    chat: "Ask about the code without changing the workspace. The reply stays in this panel.",
    compare: "Run the same prompt against two models and read both replies side by side.",
  };
  document.querySelectorAll(".code-seg-btn").forEach(button => {
    button.addEventListener("click", () => {
      document.querySelectorAll(".code-seg-btn").forEach(other => {
        const on = other === button;
        other.classList.toggle("active", on);
        other.setAttribute("aria-selected", String(on));
      });
      document.querySelector("#code-modehint").textContent = HINTS[button.dataset.cpanel] || HINTS.agent;
    });
  });

  document.querySelector("#code-output-clear")?.addEventListener("click", () => {
    const host = document.querySelector("#code-target")?.textContent || "strix1";
    output.textContent = `ian@${host} ~/work $`;
  });

  function target() {
    const hosts = state.data?.hosts || [];
    const host = hosts.find(h => h.online && (h.models || []).some(m => m.state === "running")) || hosts[0];
    const name = host?.host || "strix1";
    const model = host?.models?.find(m => m.state === "running")?.preset;
    document.querySelector("#code-target").textContent = name;
    document.querySelector("#code-output-host").textContent = name;
    document.querySelector("#code-agent-model").textContent = model ? `${model} · ${name}` : `${name} · no model loaded`;
  }
  target();
  setInterval(target, 2000);

})();
