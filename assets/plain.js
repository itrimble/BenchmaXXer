"use strict";
// Plain English mode: translates local-AI jargon into clear everyday language across all views
// without altering or fabricating any real hardware or server measurements.
(function () {
const STORAGE_KEY = "lab.plain";
const DISMISS_KEY = "lab.plain.banner.dismissed";
const listeners = new Set();

let isPlain = false;
let bannerDismissed = false;
let glossaryTrigger = null;
try {
  isPlain = localStorage.getItem(STORAGE_KEY) === "1";
  bannerDismissed = localStorage.getItem(DISMISS_KEY) === "1";
} catch { /* ignore storage errors */ }

const GLOSSARY = [
  ["Inference Engine (llama.cpp, Halogen, StrixFold, Strata, TensorFold)",
   "The runtime software that loads an AI model onto the GPU and generates tokens. Different engines support different weight formats and speeds: llama.cpp is the default GGUF server, Strata runs GSQ-RCO IQ3_S quants, StrixFold splits DeepSeek EXL3 across both PCs, TensorFold runs MLX/BF16, and Halogen is a containerized Flash Next engine."],
  ["Tokens & tok/s",
   "AI models read and write text in small word pieces called tokens (roughly ¾ of an English word each). Writing speed (decode tok/s) is how fast the AI generates its answer; reading speed (prefill tok/s) is how fast it processes your prompt and files first."],
  ["AI Memory (GTT) vs System RAM",
   "Each BOSGAME M5 mini-PC has 128 GB of unified memory shared between the CPU and integrated GPU. Up to 120 GB can be addressed by the GPU (called GTT on Linux) to hold AI model weights and conversation memory."],
  ["Context Window (e.g. 128K)",
   "The AI's short-term working memory for a single conversation or coding run. A 128K token window holds roughly 90,000 words of code, instructions, and chat history at once. Fuller windows take more work and can slow writing speed."],
  ["MoE vs Dense Models",
   "A Dense model uses every parameter for every token it writes. A Mixture-of-Experts (MoE) model is split into many specialist sub-networks and activates only a small fraction per token—giving big-model capability at much faster local speed."],
  ["Two-Box / Thunderbolt Mode",
   "Models larger than ~100 GB don't fit on one 120 GB mini-PC. Two-box mode links strix1 and strix2 over their 20 Gb/s Thunderbolt cable so both GPUs share the model's weights."],
  ["Quick Check vs Capture vs Score",
   "A Quick Check (smoke test) asks for up to 96 tokens just to prove the right model answered. A Capture asks for up to 1,024 tokens and saves the server's real speed timings. Neither is a quality grade—full agent coding runs evaluate actual task completion."],
  ["Abliterated (Uncensored)",
   "Weights modified by a third party to remove or suppress refusal behavior. Kept strictly local to this lab and clearly labeled."],
  ["Chip Power (PPT) & Edge Temp",
   "PPT is electrical power drawn by the processor/GPU chip (reported by the chip itself, not wall-outlet power). Edge temperature is the GPU sensor in °C—under ~80 °C is normal during heavy AI workloads."],
];

function t(technical, simple) {
  return isPlain ? simple : technical;
}

function applyStaticLabels() {
  document.body.classList.toggle("plain-mode", isPlain);
  const toggle = document.getElementById("plain-toggle");
  if (toggle) {
    toggle.classList.toggle("active", isPlain);
    toggle.setAttribute("aria-pressed", isPlain ? "true" : "false");
    toggle.title = isPlain
      ? "Plain English mode is ON — click (or press P) to switch back to technical terms"
      : "Switch labels and charts to Plain English (shortcut: P)";
  }

  document.querySelectorAll("[data-plain]").forEach(el => {
    if (!("tech" in el.dataset)) el.dataset.tech = el.textContent;
    el.textContent = isPlain ? el.dataset.plain : el.dataset.tech;
  });
  document.querySelectorAll("[data-plain-placeholder]").forEach(el => {
    if (!("techPlaceholder" in el.dataset)) el.dataset.techPlaceholder = el.getAttribute("placeholder") || "";
    el.setAttribute("placeholder", isPlain ? el.dataset.plainPlaceholder : el.dataset.techPlaceholder);
  });
  document.querySelectorAll("[data-plain-tip]").forEach(el => {
    if (!("techTip" in el.dataset)) el.dataset.techTip = el.getAttribute("data-tip") || "";
    el.setAttribute("data-tip", isPlain ? el.dataset.plainTip : el.dataset.techTip);
  });

  const banner = document.getElementById("plain-banner");
  if (banner) banner.hidden = !isPlain || bannerDismissed;
}

function openGlossary() {
  const modal = document.getElementById("glossary-modal");
  const backdrop = document.getElementById("glossary-backdrop");
  const list = document.getElementById("glossary-list");
  if (!modal || !backdrop || !list) return;
  if (!list.childElementCount) {
    for (const [term, desc] of GLOSSARY) {
      const dt = document.createElement("dt");
      dt.textContent = term;
      const dd = document.createElement("dd");
      dd.textContent = desc;
      list.append(dt, dd);
    }
  }
  glossaryTrigger = document.activeElement;
  modal.hidden = false;
  backdrop.hidden = false;
  window.lab?.syncModalInert?.();
  document.getElementById("glossary-close")?.focus();
}

function closeGlossary() {
  const modal = document.getElementById("glossary-modal");
  const backdrop = document.getElementById("glossary-backdrop");
  if (modal) modal.hidden = true;
  if (backdrop) backdrop.hidden = true;
  window.lab?.syncModalInert?.();
  const back = glossaryTrigger;
  glossaryTrigger = null;
  if (!document.getElementById("model-drawer")?.hidden) {
    document.getElementById("drawer-close")?.focus();
  } else if (back && document.contains(back)) {
    back.focus();
  }
}

function isGlossaryOpen() {
  const modal = document.getElementById("glossary-modal");
  return !!(modal && !modal.hidden);
}

function set(next, notify = true) {
  isPlain = !!next;
  if (isPlain) bannerDismissed = false;
  try {
    localStorage.setItem(STORAGE_KEY, isPlain ? "1" : "0");
    if (isPlain) localStorage.removeItem(DISMISS_KEY);
  } catch { /* ignore */ }
  applyStaticLabels();
  for (const fn of listeners) {
    try { fn(isPlain); } catch { /* keep rendering */ }
  }
  if (notify && window.lab?.toast) {
    window.lab.toast(
      isPlain ? "Plain English mode enabled — simplified labels & explanations" : "Technical mode enabled — full llama.cpp & hardware terms",
      "info",
      2400
    );
  }
}

function toggle() {
  set(!isPlain, true);
}

function subscribe(fn) {
  if (typeof fn === "function") listeners.add(fn);
  return () => listeners.delete(fn);
}

function init() {
  document.getElementById("plain-toggle")?.addEventListener("click", toggle);
  document.getElementById("plain-glossary-btn")?.addEventListener("click", openGlossary);
  document.getElementById("plain-banner-dismiss")?.addEventListener("click", () => {
    bannerDismissed = true;
    try { localStorage.setItem(DISMISS_KEY, "1"); } catch { /* ignore */ }
    const banner = document.getElementById("plain-banner");
    if (banner) banner.hidden = true;
  });
  document.getElementById("glossary-close")?.addEventListener("click", closeGlossary);
  document.getElementById("glossary-backdrop")?.addEventListener("click", closeGlossary);
  applyStaticLabels();
}

window.plain = {
  get on() { return isPlain; },
  t,
  set,
  toggle,
  subscribe,
  applyStaticLabels,
  openGlossary,
  closeGlossary,
  isGlossaryOpen,
  GLOSSARY,
};

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init);
} else {
  init();
}
})();
