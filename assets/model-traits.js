"use strict";
// Model trait chips for run panes: context window, vision, and how the served model thinks.
// Live values come from the host probe (the running server's /props and command line); a stopped or finished
// model falls back to its preset row and GGUF header. Every string is written with textContent.
(function () {
const lab = window.lab;
const { node } = lab;

const kTokens = n => n >= 1048576 ? `${+(n / 1048576).toFixed(1)}M` : n >= 1024 ? `${Math.round(n / 1024)}K` : String(n);
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : s;

function chip(cls, text, title) {
  return node("span", { className: "chip trait " + cls, textContent: text, title });
}

function modelFor(hostName, preset) {
  const host = (lab.state.data?.hosts || []).find(h => h.host === hostName);
  return preset ? (host?.models || []).find(m => m.preset === preset) || null : null;
}

// Chips for one preset on one host: [context, vision, thinking]. Empty when the model is unknown (hosted API).
function traitChips(hostName, preset) {
  const m = modelFor(hostName, preset);
  if (!m) return [];
  const out = [];
  const live = m.state === "running";
  const ctx = (live && m.running_ctx) || m.ctx;
  if (ctx) {
    out.push(chip("ctx", `${kTokens(ctx)} ctx`,
      `Context window: ${ctx.toLocaleString()} tokens (${live && m.running_ctx ? "live from the server" : "preset"})` +
      (m.arch?.ctx_native ? ` · native context in GGUF header ${m.arch.ctx_native.toLocaleString()}` : "")));
  }
  if (live && typeof m.vision_live === "boolean") {
    out.push(m.vision_live
      ? chip("vision on", "image input reported", "The running server reports image input enabled; image understanding has not been verified by this label.")
      : chip("vision off", "image input disabled", "The running server reports image input disabled."));
  } else if (m.vision === true) {
    out.push(chip("vision on", "image projector configured", "The preset names an image projector; its availability and image understanding have not been verified by this label."));
  } else {
    out.push(chip("vision off", "image input unknown", "No projector or server capability is reported; the underlying model may still support images."));
  }
  const t = live ? m.thinking : null;
  if (t && t.capable === false) {
    out.push(chip("think off", "no thinking", "The chat template has no reasoning block"));
  } else if (t && !t.on) {
    out.push(chip("think off", "thinking off", "Disabled on the server (enable_thinking false or reasoning budget 0)"));
  } else if (t) {
    const parts = ["thinking", t.effort ? cap(t.effort) : null, t.budget ? `cap ${kTokens(t.budget)}` : null].filter(Boolean);
    out.push(chip("think on", parts.join(" · "),
      "Thinking on" + (t.effort ? ` · reasoning effort ${t.effort} (${t.effort_source})` : "") +
      (t.budget ? ` · server stops thinking after ${t.budget.toLocaleString()} tokens` : " · no thinking token cap") +
      ". The benchmark harness sends no reasoning settings, so the server default is what runs."));
  } else if (m.arch?.thinking) {
    out.push(chip("think on", "thinking", "The model's chat template has a reasoning block (preset; not running now)"));
  }
  return out;
}

lab.traitChips = traitChips;
})();
