"use strict";
(function () {
const lab = window.lab;

const EMPTY = "No output is kept for this task. The finished routing walk saved the host and model id and threw the reply away, so those runs have no tokens per second. Load a model, then capture. A capture is the model's text plus the server's own timings for that generation. It is not a score and not a built project.";
const UNMEASURED = "Not measured: prefill at 512, 4k, 16k or 32k, empty-cache versus long-context decode, time to first token, concurrency, or tokens per watt.";

let lastOutSig = "";
let shouldFlash = false;
let captureElapsedTimer = null;
let captureStartMs = 0;

if (!lab.state.outputFilter) lab.state.outputFilter = "all";
if (!lab.state.rawModes) lab.state.rawModes = {};

function fmtRate(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  return value.toLocaleString(undefined, { maximumFractionDigits: 3 });
}

function allRowsFor(task) {
  return (lab.state.data.artifacts || [])
    .filter(item => item.benchmark === task)
    .slice()
    .sort((a, b) => (b.saved_at || "").localeCompare(a.saved_at || "") || (b.id || "").localeCompare(a.id || ""));
}

function filteredRowsFor(task) {
  const rows = allRowsFor(task);
  if (lab.state.outputFilter === "capture") return rows.filter(r => r.kind === "capture");
  if (lab.state.outputFilter === "routing") return rows.filter(r => r.kind !== "capture");
  return rows;
}

function runningModels() {
  const found = [];
  for (const host of lab.state.data.hosts || []) {
    if (!host.online) continue;
    for (const model of host.models || []) {
      if (model.state === "running") found.push({ host: host.host, preset: model.preset });
    }
  }
  return found;
}

// Parse exact "Thinking:\n...\n\nReply:\n..." structure produced by bench.py:_reply_text
function splitThinking(text) {
  if (typeof text !== "string" || !text.startsWith("Thinking:\n")) return null;
  const marker = "\n\nReply:\n";
  const idx = text.indexOf(marker);
  if (idx < 0) return null;
  return {
    thinking: text.slice("Thinking:\n".length, idx),
    reply: text.slice(idx + marker.length),
  };
}

function rateBlock(meta) {
  if (!meta || meta.kind !== "capture") {
    return lab.node("p", { className: "hint", textContent: "Routing reply. The model was asked not to build the task. This is not a speed test." });
  }
  const pre = fmtRate(meta.prompt_per_second);
  const dec = fmtRate(meta.predicted_per_second);
  const missing = pre === "—" && dec === "—";
  const detail = [];
  if (typeof meta.prompt_n === "number") detail.push(`prefill processed ${meta.prompt_n} tokens`);
  if (typeof meta.prompt_ms === "number") detail.push(`${meta.prompt_ms} ms`);
  if (typeof meta.predicted_n === "number") detail.push(`generated ${meta.predicted_n} tokens`);
  else if (typeof meta.completion_tokens === "number") detail.push(`generated ${meta.completion_tokens} tokens`);
  if (typeof meta.predicted_ms === "number") detail.push(`decode ${meta.predicted_ms} ms`);
  if (typeof meta.cache_n === "number" && meta.cache_n > 0) detail.push(`${meta.cache_n} prompt tokens already cached`);
  if (meta.finish_reason) detail.push(`finish ${meta.finish_reason}`);
  const counted = detail.join(" · ");
  const bits = [
    lab.node("div", { className: "rates" },
      lab.node("span", {}, "Prefill ", lab.node("b", { textContent: pre === "—" ? "—" : `${pre} t/s` })),
      lab.node("span", {}, "Decode ", lab.node("b", { textContent: dec === "—" ? "—" : `${dec} t/s` }))),
    lab.node("p", { className: "hint", textContent: missing
      ? "The server did not report a rate. This page does not estimate tokens per second from the clock."
        + (counted ? ` ${counted}.` : "")
      : `Server timings for this capture. ${counted}` }),
  ];
  if (meta.finish_reason === "length") {
    bits.push(lab.node("p", { className: "hint", textContent: "The token cap cut this off. Any rate above is the server's measurement for the tokens it generated. The text is partial." }));
  }
  if (typeof meta.cache_n === "number" && meta.cache_n > 0 && pre !== "—") {
    bits.push(lab.node("p", { className: "hint", textContent: "The prefill rate covers only the tokens processed this request, not a cold run at 512, 4k, 16k, or 32k." }));
  }
  if (typeof meta.ppt_w === "number" || typeof meta.edge_c === "number") {
    const power = typeof meta.ppt_w === "number" ? `${meta.ppt_w} W` : "—";
    const edge = typeof meta.edge_c === "number" ? `${meta.edge_c} °C` : "—";
    bits.push(lab.node("p", { className: "hint", textContent: `At the start of this capture: package power ${power}, edge ${edge}. One sample, not a throttle test.` }));
  }
  return lab.node("div", {}, ...bits);
}

function promptViewer(benchmarkId) {
  const details = lab.node("details", { className: "prompt-drawer" },
    lab.node("summary", { textContent: "Show benchmark prompt" }));
  const body = lab.node("pre", { textContent: "Click to load prompt…" });
  details.append(body);
  details.addEventListener("toggle", async () => {
    if (!details.open || !benchmarkId) return;
    if (!(benchmarkId in lab.state.prompts)) {
      body.textContent = "Loading prompt…";
      try {
        lab.state.prompts[benchmarkId] = await fetch("/prompt/" + benchmarkId).then(r => r.text());
      } catch {
        body.textContent = "Could not load prompt.";
        return;
      }
    }
    body.textContent = lab.state.prompts[benchmarkId];
  });
  return details;
}

function textPanel(slotKey, meta, text, loading, extraActions) {
  const title = meta?.selected_model || (slotKey === "compare" ? "Compare" : "Output");
  const isCapture = meta?.kind === "capture";
  const when = (meta?.saved_at || "").replace("T", " ").replace("Z", " UTC");
  const split = text != null ? splitThinking(text) : null;
  const rawMode = !!lab.state.rawModes[meta?.id || slotKey];

  const tools = lab.node("div", { className: "output-panel-tools" });
  if (split) {
    tools.append(lab.node("button", {
      type: "button",
      className: "mini ghost",
      textContent: rawMode ? "Split thinking" : "Raw text",
      onclick: () => {
        const key = meta?.id || slotKey;
        lab.state.rawModes[key] = !rawMode;
        renderOutputs(true);
      },
    }));
  }
  if (text != null) {
    const copyBtn = lab.node("button", {
      type: "button",
      className: "mini ghost",
      textContent: "Copy",
    });
    copyBtn.onclick = () => lab.copyText(text, copyBtn);
    tools.append(copyBtn);
  }
  if (extraActions) tools.append(...extraActions);

  const contentNodes = [];
  if (loading) {
    contentNodes.push(lab.node("p", { className: "hint", textContent: "Loading output…" }));
  } else if (text != null) {
    if (split && !rawMode) {
      contentNodes.push(
        lab.node("details", { className: "thinking-box" },
          lab.node("summary", { textContent: `Reasoning (${split.thinking.length.toLocaleString()} chars)` }),
          lab.node("pre", { textContent: split.thinking })),
        lab.node("pre", { className: "artifact", textContent: split.reply })
      );
    } else {
      contentNodes.push(lab.node("pre", { className: "artifact", textContent: text }));
    }
  }

  return lab.node("div", { className: "output-panel" + (slotKey === "primary" && shouldFlash ? " flash" : "") },
    lab.node("div", { className: "output-panel-head" },
      lab.node("h3", {},
        title,
        meta?.host ? lab.node("span", { className: "flag dim", textContent: meta.host }) : null,
        meta?.engine ? lab.engineBadge?.(meta.engine, { compact: true }) : null,
        meta ? lab.node("span", { className: "kind-tag " + (isCapture ? "capture" : "routing"), textContent: isCapture ? "capture" : "routing" }) : null),
      tools),
    when ? lab.node("p", { className: "hint", textContent: when }) : null,
    meta ? rateBlock(meta) : null,
    meta?.benchmark ? promptViewer(meta.benchmark) : null,
    ...contentNodes);
}

function deltaBadge(a, b) {
  if (typeof a !== "number" || typeof b !== "number" || !Number.isFinite(a) || !Number.isFinite(b) || a <= 0) return null;
  const pct = ((b - a) / a) * 100;
  if (Math.abs(pct) < 0.05) return lab.node("span", { className: "muted", textContent: " (0%)" });
  const sign = pct > 0 ? "+" : "";
  return lab.node("span", {
    className: pct > 0 ? "delta-up" : "delta-down",
    textContent: ` (${sign}${pct.toFixed(1)}%)`,
  });
}

function compareSummary(a, b) {
  if (!a || !b) return null;
  const bothCaptures = a.kind === "capture" && b.kind === "capture";
  const rateLine = (label, key) => {
    const va = a.kind === "capture" ? a[key] : null;
    const vb = b.kind === "capture" ? b[key] : null;
    const ta = fmtRate(va);
    const tb = fmtRate(vb);
    return lab.node("div", { className: "delta-card" },
      lab.node("span", { textContent: label }),
      lab.node("b", { textContent: `${ta === "—" ? "—" : ta + " t/s"} → ${tb === "—" ? "—" : tb + " t/s"}` }),
      bothCaptures ? deltaBadge(va, vb) : null);
  };
  const genA = a.predicted_n ?? a.completion_tokens;
  const genB = b.predicted_n ?? b.completion_tokens;
  const tokLine = `${typeof genA === "number" ? genA : "—"} → ${typeof genB === "number" ? genB : "—"} tok`;
  const vitA = typeof a.ppt_w === "number" ? `${a.ppt_w} W / ${a.edge_c ?? "—"} °C` : "—";
  const vitB = typeof b.ppt_w === "number" ? `${b.ppt_w} W / ${b.edge_c ?? "—"} °C` : "—";

  return lab.node("div", { className: "compare-summary" },
    lab.node("div", { className: "compare-summary-head" },
      lab.node("strong", { textContent: `Compare: ${a.selected_model} (${a.host}) vs ${b.selected_model} (${b.host})` }),
      lab.node("div", { className: "output-panel-tools" },
        lab.node("button", { type: "button", className: "mini ghost", textContent: "Swap A ↔ B", onclick: swapCompare }),
        lab.node("button", { type: "button", className: "mini ghost", textContent: "Close compare", onclick: closeCompare }))),
    lab.node("div", { className: "delta-grid" },
      rateLine("Prefill (server timings)", "prompt_per_second"),
      rateLine("Decode (server timings)", "predicted_per_second"),
      lab.node("div", { className: "delta-card" },
        lab.node("span", { textContent: "Generated / finish" }),
        lab.node("b", { textContent: `${tokLine}` }),
        lab.node("span", { textContent: `${a.finish_reason || "—"} vs ${b.finish_reason || "—"}` })),
      lab.node("div", { className: "delta-card" },
        lab.node("span", { textContent: "Start PPT / Edge" }),
        lab.node("b", { textContent: `${vitA} → ${vitB}` }))));
}

function swapCompare() {
  const s = lab.state;
  [s.outputId, s.compareId] = [s.compareId, s.outputId];
  [s.outputMeta, s.compareMeta] = [s.compareMeta, s.outputMeta];
  [s.outputText, s.compareText] = [s.compareText, s.outputText];
  [s.outputLoading, s.compareLoading] = [s.compareLoading, s.outputLoading];
  renderOutputs(true);
}

function closeCompare() {
  lab.state.compareId = null;
  lab.state.compareText = null;
  lab.state.compareMeta = null;
  lab.state.compareLoading = false;
  renderOutputs(true);
}

function selectTask(id) {
  if (!id || lab.state.task === id) return;
  lab.state.task = id;
  lab.state.outputId = null;
  lab.state.outputText = null;
  lab.state.outputMeta = null;
  lab.state.outputLoading = false;
  lab.state.compareId = null;
  lab.state.compareText = null;
  lab.state.compareMeta = null;
  lab.state.compareLoading = false;
  lab.state.outputError = "";
  renderOutputs(true);
}

function showOutput(id) {
  if (lab.state.outputId === id && lab.state.outputText != null && !lab.state.outputLoading) {
    if (shouldFlash) renderOutputs(true);
    return;
  }
  lab.state.outputId = id;
  lab.state.outputLoading = true;
  lab.state.outputText = null;
  lab.state.outputError = "";
  lab.state.outputMeta = (lab.state.data.artifacts || []).find(item => item.id === id) || null;
  renderOutputs(true);
  lab.request("/artifact/" + id).then(record => {
    if (lab.state.outputId !== id) return;
    lab.state.outputMeta = record;
    lab.state.outputText = record.output || "";
  }).catch(error => {
    if (lab.state.outputId === id) lab.state.outputError = error.message;
  }).finally(() => {
    if (lab.state.outputId !== id) return;
    lab.state.outputLoading = false;
    renderOutputs(true);
  });
}

function showCompare(id) {
  if (lab.state.compareId === id) {
    closeCompare();
    return;
  }
  lab.state.compareId = id;
  lab.state.compareLoading = true;
  lab.state.compareText = null;
  lab.state.compareMeta = (lab.state.data.artifacts || []).find(item => item.id === id) || null;
  renderOutputs(true);
  lab.request("/artifact/" + id).then(record => {
    if (lab.state.compareId !== id) return;
    lab.state.compareMeta = record;
    lab.state.compareText = record.output || "";
  }).catch(error => {
    if (lab.state.compareId === id) lab.state.outputError = error.message;
  }).finally(() => {
    if (lab.state.compareId !== id) return;
    lab.state.compareLoading = false;
    renderOutputs(true);
  });
}

async function capture(host, preset) {
  const key = `${host}/${preset}`;
  lab.state.capturing = key;
  lab.state.outputError = "";
  lab.state.liveCaptureThink = "";
  lab.state.liveCaptureText = "";
  captureStartMs = performance.now();
  clearInterval(captureElapsedTimer);
  captureElapsedTimer = setInterval(() => {
    const el = lab.$("#capture-elapsed");
    if (el) el.textContent = ` (${((performance.now() - captureStartMs) / 1000).toFixed(1)}s)`;
  }, 100);
  renderOutputs(true);
  try {
    const record = await lab.postStream("/capture/stream", { benchmark: lab.state.task, model: key }, ev => {
      if (ev.kind === "thinking") lab.state.liveCaptureThink += ev.text || "";
      else lab.state.liveCaptureText += ev.text || "";
      const thinkEl = lab.$("#live-cap-think");
      const textEl = lab.$("#live-cap-text");
      if (thinkEl && lab.state.liveCaptureThink) {
        thinkEl.hidden = false;
        thinkEl.textContent = lab.state.liveCaptureThink;
        thinkEl.scrollTop = thinkEl.scrollHeight;
      }
      if (textEl && lab.state.liveCaptureText) {
        textEl.hidden = false;
        textEl.textContent = lab.state.liveCaptureText;
        textEl.scrollTop = textEl.scrollHeight;
      }
    });
    const summary = { ...record };
    delete summary.output;
    lab.state.data.artifacts = [summary, ...(lab.state.data.artifacts || []).filter(item => item.id !== record.id)];
    lab.state.outputId = record.id;
    lab.state.outputMeta = record;
    lab.state.outputText = record.output || "";
    lab.state.outputLoading = false;
    shouldFlash = true;
  } catch (error) {
    lab.state.outputError = error.message;
  }
  clearInterval(captureElapsedTimer);
  captureElapsedTimer = null;
  lab.state.capturing = null;
  lab.state.liveCaptureThink = "";
  lab.state.liveCaptureText = "";
  renderOutputs(true);
  lab.renderBoard?.(true);
}

function outputsSignature(rows, running) {
  const s = lab.state;
  return JSON.stringify({
    task: s.task,
    filter: s.outputFilter,
    outId: s.outputId,
    outLoad: !!s.outputLoading,
    outLen: s.outputText == null ? -1 : s.outputText.length,
    cmpId: s.compareId,
    cmpLoad: !!s.compareLoading,
    cmpLen: s.compareText == null ? -1 : s.compareText.length,
    cap: s.capturing || "",
    err: s.outputError || "",
    raw: s.rawModes,
    watch: lab.isWatchOnly(),
    rows: rows.map(r => r.id),
    run: running.map(r => `${r.host}/${r.preset}`),
    artTotal: (s.data.artifacts || []).length,
  });
}

function renderOutputs(force) {
  const mount = lab.$("#output-library");
  if (!mount || !lab.state.data) return;
  const benchmarks = lab.state.data.benchmarks || [];
  const needsTask = !lab.state.task || !benchmarks.some(entry => entry.id === lab.state.task);
  if (needsTask) {
    const stats = lab.artifactStatsByBenchmark?.() || new Map();
    const withCapture = benchmarks.find(entry => (stats.get(entry.id)?.captures || 0) > 0);
    lab.state.task = (withCapture || benchmarks.find(entry => entry.id === "last-shift-fps") || benchmarks[0] || {}).id || null;
  }
  const allRows = allRowsFor(lab.state.task);
  const rows = filteredRowsFor(lab.state.task);
  if (needsTask && lab.state.task) lab.renderBoard?.();
  if (!lab.state.outputId && rows[0] && !lab.state.outputLoading) {
    showOutput(rows[0].id);
    return;
  }
  const running = runningModels();
  const sig = outputsSignature(rows, running);
  if (!force && sig === lastOutSig) return;
  lastOutSig = sig;

  const statsMap = lab.artifactStatsByBenchmark?.() || new Map();
  const picker = lab.node("select", {
    ariaLabel: "Task",
    onchange: event => { selectTask(event.target.value); lab.renderBoard?.(true); },
  });
  for (const entry of benchmarks) {
    const num = entry.prompt.match(/(\d+)-/)?.[1];
    const st = statsMap.get(entry.id);
    const suffix = st
      ? ` — ${[st.captures ? `${st.captures} cap` : "", st.replies ? `${st.replies} reply` : ""].filter(Boolean).join(", ")}`
      : "";
    picker.append(lab.node("option", {
      value: entry.id,
      textContent: `${num ? num + " · " : ""}${entry.title}${suffix}`,
    }));
  }
  if (lab.state.task) picker.value = lab.state.task;

  const capCount = allRows.filter(r => r.kind === "capture").length;
  const repCount = allRows.length - capCount;
  const filterBar = lab.node("div", { className: "output-filter-bar", role: "group", ariaLabel: "Filter outputs" },
    ...[
      ["all", `All (${allRows.length})`],
      ["capture", `Captures (${capCount})`],
      ["routing", `Routing replies (${repCount})`],
    ].map(([key, label]) => lab.node("button", {
      type: "button",
      className: "filter-chip" + (lab.state.outputFilter === key ? " active" : ""),
      ariaPressed: lab.state.outputFilter === key ? "true" : "false",
      textContent: label,
      onclick: () => { lab.state.outputFilter = key; renderOutputs(true); },
    })));

  const toolbar = lab.node("div", { className: "output-toolbar" },
    lab.node("div", { className: "output-picker-group" },
      lab.node("label", {}, lab.node("strong", { textContent: "Task" }), picker)),
    filterBar);

  const watchOnly = lab.isWatchOnly();
  const captures = lab.node("div", { className: "capture-row" });
  if (!running.length) {
    captures.append(lab.node("p", { className: "hint", textContent: "No model is loaded. A capture does not load one." }));
  } else {
    for (const model of running) {
      const key = `${model.host}/${model.preset}`;
      const isCap = lab.state.capturing === key;
      const elapsedSpan = isCap ? lab.node("span", { id: "capture-elapsed", textContent: ` (${((performance.now() - captureStartMs) / 1000).toFixed(1)}s)` }) : null;
      captures.append(lab.node("button", {
        type: "button",
        className: "outline",
        disabled: watchOnly || !!lab.state.capturing,
        title: watchOnly ? "Disabled in --watch-only mode" : "Local 1024-token capture with server timings (not a score)",
        onclick: () => capture(model.host, model.preset),
      }, isCap ? `Capturing ${model.preset}…` : `Capture ${model.preset} on ${model.host}`, elapsedSpan));
    }
  }

  const list = lab.node("div", { className: "output-list" });
  if (!rows.length) {
    list.append(lab.node("p", { className: "hint", textContent: allRows.length ? "No outputs match the selected filter." : EMPTY }));
  }
  for (const item of rows) {
    const when = (item.saved_at || "").replace("T", " ").replace("Z", " UTC");
    const isCap = item.kind === "capture";
    const dec = isCap ? fmtRate(item.predicted_per_second) : null;
    const isPrimary = item.id === lab.state.outputId;
    const isCompare = item.id === lab.state.compareId;
    const rowCls = "output-row" + (isPrimary ? " selected" : "") + (isCompare ? " compared" : "");
    list.append(lab.node("div", { className: rowCls },
      lab.node("div", { className: "output-row-main" },
        lab.node("span", { className: "kind-tag " + (isCap ? "capture" : "routing"), textContent: isCap ? "capture" : "routing" }),
        lab.node("button", {
          type: "button",
          className: "linkish" + (isPrimary ? " on" : ""),
          textContent: `${item.selected_model} · ${item.host} · ${when}`,
          onclick: () => showOutput(item.id),
        }),
        dec && dec !== "—" ? lab.node("span", { className: "speed-pill", textContent: `${dec} t/s decode` }) : null),
      lab.node("div", { className: "output-row-actions" },
        lab.node("button", {
          type: "button",
          className: "mini " + (isCompare ? "warn" : "ghost"),
          textContent: isCompare ? "Comparing" : "Compare",
          disabled: isPrimary && !isCompare,
          title: isPrimary && !isCompare ? "Already shown on the left" : "Compare side by side",
          onclick: () => showCompare(item.id),
        }))));
  }

  const open = lab.state.outputId ? textPanel("primary", lab.state.outputMeta, lab.state.outputText, lab.state.outputLoading) : null;
  const other = lab.state.compareId ? textPanel("compare", lab.state.compareMeta, lab.state.compareText, lab.state.compareLoading, [
    lab.node("button", { type: "button", className: "mini ghost", textContent: "Close", onclick: closeCompare }),
  ]) : null;
  const cmpStrip = open && other ? compareSummary(lab.state.outputMeta, lab.state.compareMeta) : null;

  const liveCaptureBox = lab.state.capturing ? lab.node("div", { className: "output-panel" },
    lab.node("div", { className: "live-gen-head" },
      lab.node("span", { className: "live-dot" }),
      lab.node("b", { textContent: `Streaming capture · ${lab.state.capturing}` })),
    lab.node("pre", { id: "live-cap-think", className: "stream-preview think", hidden: !lab.state.liveCaptureThink, textContent: lab.state.liveCaptureThink || "" }),
    lab.node("pre", { id: "live-cap-text", className: "stream-preview", hidden: !lab.state.liveCaptureText, textContent: lab.state.liveCaptureText || "" })
  ) : null;

  const shown = [
    toolbar,
    captures,
    liveCaptureBox,
    lab.state.outputError ? lab.node("p", { className: "err", textContent: lab.state.outputError }) : null,
    list,
    cmpStrip,
    open && other ? lab.node("div", { className: "compare" }, open, other) : open,
    lab.node("p", { className: "hint", textContent: UNMEASURED }),
  ].filter(item => item != null);

  const prevListScroll = mount.querySelector(".output-list")?.scrollTop || 0;
  const prevPrimaryScroll = mount.querySelector(".output-panel .artifact")?.scrollTop || 0;
  mount.replaceChildren(...shown);
  const newList = mount.querySelector(".output-list");
  if (newList && prevListScroll) newList.scrollTop = prevListScroll;
  const newPrimary = mount.querySelector(".output-panel .artifact");
  if (newPrimary && prevPrimaryScroll) newPrimary.scrollTop = prevPrimaryScroll;
  shouldFlash = false;
}

// ---- Capture Timings leaderboard (server-reported llama.cpp timings only; not benchmark scores) ----
let lastTimingsSig = "";
const timingsFilter = { host: "all", task: "all", sort: "decode-desc" };

function renderTimings(force) {
  const mount = lab.$("#capture-timings");
  if (!mount || !lab.state.data) return;
  const artifacts = (lab.state.data.artifacts || []).filter(a => a.kind === "capture");
  const benchmarks = lab.state.data.benchmarks || [];
  const titleById = Object.fromEntries(benchmarks.map(b => [b.id, b.title]));
  const hosts = [...new Set(artifacts.map(a => a.host).filter(Boolean))].sort();

  const PT = (tech, simple) => (window.plain ? window.plain.t(tech, simple) : tech);
  const sig = JSON.stringify({
    pl: !!window.plain?.on,
    f: timingsFilter,
    ids: artifacts.map(a => [a.id, a.predicted_per_second, a.prompt_per_second, a.ppt_w]),
  });
  if (!force && sig === lastTimingsSig) return;
  lastTimingsSig = sig;

  let rows = artifacts.filter(a => {
    if (timingsFilter.host !== "all" && a.host !== timingsFilter.host) return false;
    if (timingsFilter.task !== "all" && a.benchmark !== timingsFilter.task) return false;
    return true;
  });

  const numOr = (v, fb) => (typeof v === "number" && Number.isFinite(v) ? v : fb);
  rows = rows.slice().sort((a, b) => {
    if (timingsFilter.sort === "decode-desc") return numOr(b.predicted_per_second, -1) - numOr(a.predicted_per_second, -1);
    if (timingsFilter.sort === "prefill-desc") return numOr(b.prompt_per_second, -1) - numOr(a.prompt_per_second, -1);
    if (timingsFilter.sort === "ppt-asc") return numOr(a.ppt_w, 9999) - numOr(b.ppt_w, 9999);
    if (timingsFilter.sort === "model") return String(a.selected_model || "").localeCompare(String(b.selected_model || ""));
    return String(b.saved_at || "").localeCompare(String(a.saved_at || ""));
  });

  const maxDec = Math.max(1, ...rows.map(r => numOr(r.predicted_per_second, 0)));
  const maxPre = Math.max(1, ...rows.map(r => numOr(r.prompt_per_second, 0)));

  const hostChips = lab.node("div", { className: "output-filter-bar", role: "group", ariaLabel: "Filter timings by host" },
    ...[["all", "All hosts"], ...hosts.map(h => [h, h])].map(([key, label]) => lab.node("button", {
      type: "button",
      className: "filter-chip" + (timingsFilter.host === key ? " active" : ""),
      ariaPressed: timingsFilter.host === key ? "true" : "false",
      textContent: label,
      onclick: () => { timingsFilter.host = key; renderTimings(true); },
    })));

  const taskIds = [...new Set(artifacts.map(a => a.benchmark).filter(Boolean))];
  const taskSelect = lab.node("select", {
    ariaLabel: "Filter timings by task",
    onchange: e => { timingsFilter.task = e.target.value; renderTimings(true); },
  },
    lab.node("option", { value: "all", textContent: `All tasks (${artifacts.length} captures)` }),
    ...taskIds.map(id => lab.node("option", { value: id, textContent: titleById[id] || id })));
  taskSelect.value = timingsFilter.task;

  const sortSelect = lab.node("select", {
    ariaLabel: "Sort capture timings",
    onchange: e => { timingsFilter.sort = e.target.value; renderTimings(true); },
  },
    ...[
      ["decode-desc", "Decode t/s (fastest)"],
      ["prefill-desc", "Prefill t/s (fastest)"],
      ["newest", "Newest first"],
      ["model", "Model A–Z"],
      ["ppt-asc", "Lowest start PPT (W)"],
    ].map(([v, l]) => lab.node("option", { value: v, textContent: l })));
  sortSelect.value = timingsFilter.sort;

  const toolbar = lab.node("div", { className: "output-toolbar" },
    hostChips,
    lab.node("div", { className: "timings-selects" }, taskSelect, sortSelect));

  const disclaimer = lab.node("p", {
    className: "hint timings-note",
    textContent: PT(
      "Server-reported llama.cpp timings (timings.prompt_per_second & timings.predicted_per_second) from saved local captures. Not benchmark quality scores, and not cold-cache prefill sweeps.",
      "Real speeds reported by each local AI server when writing a saved reply (tokens ≈ ¾ of a word). These show how fast a model runs—not how accurate or smart its answers are."
    ),
  });

  if (!rows.length) {
    mount.replaceChildren(toolbar, disclaimer, lab.node("p", {
      className: "hint",
      textContent: "No saved captures match the selected filter. Use Capture in Run a Model or Outputs & captures to record server timings.",
    }));
    return;
  }

  const rateBar = (val, max, cls) => {
    const text = fmtRate(val);
    if (text === "—") return lab.node("span", { className: "muted", textContent: "—" });
    const w = Math.max(4, Math.min(100, Math.round(100 * val / max)));
    return lab.node("div", { className: "rate-cell" },
      lab.node("b", { textContent: `${text} t/s` }),
      lab.node("div", { className: "rate-bar", ariaHidden: "true" }, lab.node("i", { className: cls, style: `width:${w}%` })));
  };

  const table = lab.node("div", { className: "table-scroll" },
    lab.node("table", { className: "bench-table timings-table" },
      lab.node("thead", {}, lab.node("tr", {},
        ...[
          PT("Model", "AI Model"),
          PT("Host", "Computer"),
          "Task",
          PT("Decode (server)", "Writing speed"),
          PT("Prefill (server)", "Reading speed"),
          "Tokens",
          PT("Start PPT / Edge", "Power / Temp"),
          "",
        ].map(h => lab.node("th", { scope: "col", textContent: h })))),
      lab.node("tbody", {}, ...rows.map(item => {
        const promptN = typeof item.prompt_n === "number" ? item.prompt_n : null;
        const genN = typeof item.predicted_n === "number" ? item.predicted_n : item.completion_tokens;
        const tokText = `${promptN != null ? promptN : "—"} in · ${typeof genN === "number" ? genN : "—"} gen` + (item.cache_n ? ` (${item.cache_n} cached)` : "");
        const vit = (typeof item.ppt_w === "number" || typeof item.edge_c === "number")
          ? `${typeof item.ppt_w === "number" ? item.ppt_w + " W" : "—"} · ${typeof item.edge_c === "number" ? item.edge_c + " °C" : "—"}`
          : "—";
        return lab.node("tr", {},
          lab.node("td", {}, lab.node("strong", { textContent: item.selected_model || "—" }),
            item.engine ? lab.node("div", { className: "lb-model-meta" }, lab.engineBadge?.(item.engine, { compact: true })) : null,
            lab.node("div", { className: "small muted", textContent: (item.saved_at || "").replace("T", " ").replace("Z", " UTC") })),
          lab.node("td", {}, lab.node("span", { className: "flag dim", textContent: item.host || "—" })),
          lab.node("td", { textContent: titleById[item.benchmark] || item.benchmark || "—" }),
          lab.node("td", {}, rateBar(item.predicted_per_second, maxDec, "dec")),
          lab.node("td", {}, rateBar(item.prompt_per_second, maxPre, "pre")),
          lab.node("td", { className: "muted", textContent: tokText }),
          lab.node("td", { className: "muted", textContent: vit }),
          lab.node("td", {}, lab.node("button", {
            type: "button",
            className: "mini ghost",
            textContent: "Open",
            onclick: () => window.openArtifact?.(item),
          })));
      }))));

  mount.replaceChildren(toolbar, disclaimer, table);
}

window.selectTask = selectTask;
window.renderOutputs = renderOutputs;
window.renderTimings = renderTimings;
window.openArtifact = function (item) {
  if (!item || !item.id) return;
  if (item.benchmark && lab.state.task !== item.benchmark) {
    lab.state.task = item.benchmark;
    lab.state.compareId = null;
    lab.state.compareText = null;
    lab.state.compareMeta = null;
    lab.state.outputFilter = "all";
    lab.renderBoard?.(true);
  } else if (lab.state.outputFilter !== "all") {
    const kind = item.kind === "capture" ? "capture" : "routing";
    if (lab.state.outputFilter !== kind) lab.state.outputFilter = "all";
  }
  shouldFlash = true;
  lab.switchBenchTab?.("outputs", true);
  showOutput(item.id);
};
if (lab.state.data) {
  renderOutputs(true);
  renderTimings(true);
}
})();
