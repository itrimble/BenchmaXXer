"use strict";
// Technical breakdown: measured throughput, memory, context scaling and a model matrix.
// Every number comes from /catalog sweeps, host model records or /runs receipts. Blank means unmeasured.
(() => {
  const { node, request } = window.lab;
  const body = document.querySelector("#breakdown-body");
  if (!body) return;

  let runs = null;
  let familyPicker = null;

  const FAMILY_NAME = {
    flash: "Qwen3.8 Flash-Next",
    glm: "GLM-5.3 Flash",
    inkling: "Inkling 2 Mini",
    qwen27b: "Qwen3.8 27B",
    gemma: "Gemma 4 26B A4B",
    deepseek: "DeepSeek V4.1 Flash",
    mellum: "Mellum 2.1 12B",
  };
  const COLORS = ["#f2f2f2", "#e0a32e", "#9aa7b4", "#57c7b6", "#c48ce0"];

  function familyOf(name) {
    const s = String(name || "").toLowerCase();
    if (s.includes("flash-next") || s.includes("halogen")) return "flash";
    if (s.includes("glm")) return "glm";
    if (s.includes("inkling")) return "inkling";
    if (s.includes("27b") || s.includes("qwen27b")) return "qwen27b";
    if (s.includes("gemma")) return "gemma";
    if (s.includes("deepseek") || s.includes("dsv")) return "deepseek";
    if (s.includes("mellum")) return "mellum";
    return s.replace(/[^a-z0-9]/g, "").slice(0, 12) || "other";
  }
  const familyName = key => FAMILY_NAME[key] || key;

  function fmt(v, digits = 1) {
    return typeof v === "number" && Number.isFinite(v)
      ? v.toLocaleString(undefined, { maximumFractionDigits: digits })
      : "—";
  }
  function ctxLabel(v) {
    if (!v) return "0";
    return v >= 1024 ? `${Math.round(v / 1024)}K` : String(v);
  }
  function shortDetail(detail) {
    return String(detail || "").replace(/\s*\(.*?\)\s*/g, " ").replace(/\s+/g, " ").trim();
  }

  function backendKey(value) {
    const text = String(value || "");
    if (/vulkan/i.test(text)) return "Vulkan";
    if (/rocm|hip/i.test(text)) return "ROCm";
    if (/hgn/i.test(text)) return "HGN";
    return text.split(/[ (]/)[0] || "engine";
  }

  function uniqueVariants(rows) {
    const fields = ["decode_0k", "decode_8k", "decode_prose", "prefill_512", "prefill_8k", "prefill_32k"];
    const seen = new Map();
    for (const row of rows) {
      const key = [row.engine, backendKey(row.backend)].join("|");
      const entry = seen.get(key);
      if (!entry) { seen.set(key, { ...row }); continue; }
      for (const field of fields) {
        if (typeof row[field] === "number" && row[field] > (entry[field] ?? -1)) { entry[field] = row[field]; entry.host = row.host; }
      }
      if (String(row.date || "") >= String(entry.date || "")) {
        entry.date = row.date;
        entry.engine_detail = row.engine_detail || entry.engine_detail;
        entry.backend = row.backend || entry.backend;
        entry.source_label = row.source_label || entry.source_label;
      }
    }
    return [...seen.values()]
      .filter(row => fields.some(field => typeof row[field] === "number"))
      .sort((a, b) => (a.decode_0k || 0) - (b.decode_0k || 0));
  }

  function scoredByFamily() {
    const result = new Map();
    for (const run of runs || []) {
      const summary = run.receipt?.score_summary || run.score;
      if (!summary || !(summary.of > 0)) continue;
      const key = familyOf(run.preset || run.model);
      const pct = 100 * summary.scripted / summary.of;
      const entry = result.get(key) || { sum: 0, count: 0 };
      entry.sum += pct;
      entry.count += 1;
      result.set(key, entry);
    }
    return result;
  }

  function hostModelFor(family, engine) {
    const candidates = [];
    for (const host of window.lab.state.data?.hosts || []) {
      for (const model of host.models || []) {
        if (familyOf(model.preset) !== family || !model.gib) continue;
        candidates.push({ ...model, host: host.host, gtt: host.gtt_used_gib, gttTotal: host.gtt_total_gib });
      }
    }
    if (!candidates.length) return null;
    if (engine) {
      const match = candidates.find(model => {
        const preset = model.preset.toLowerCase();
        if (engine === "Halogen") return preset.includes("halogen");
        if (engine === "llama.cpp") return !preset.includes("halogen") && !preset.includes("strata") && !preset.includes("-vk");
        return false;
      });
      if (match) return match;
    }
    return candidates[0];
  }

  function section(number, title) {
    return node("div", { className: "bd-section" },
      node("div", { className: "bd-section-head" }, node("span", { className: "bd-num", textContent: number }), node("span", { textContent: title })));
  }

  function ladder(rows, family) {
    const all = uniqueVariants(rows);
    const variants = all.length <= 4 ? all : [all[0], ...all.slice(-3)];
    const base = variants[0]?.decode_0k || 1;
    const cards = variants.map((row, index) => {
      const model = hostModelFor(family, row.engine);
      const size = model?.gib ? `${fmt(model.gib)} GiB` : "—";
      const mult = row.decode_0k ? row.decode_0k / base : null;
      return node("div", { className: "bd-card" + (row.decode_0k === Math.max(...variants.map(v => v.decode_0k || 0)) ? " focus" : "") },
        node("span", { className: "bd-card-kicker", textContent: index === 0 ? "base · measured" : `variant ${index + 1}` }),
        node("strong", { className: "bd-card-title", textContent: `${row.engine || "engine"}${row.backend ? " · " + backendKey(row.backend) : ""}` }),
        node("div", { className: "bd-big", textContent: row.decode_0k ? `${fmt(row.decode_0k)} tok/s` : "—" }),
        node("div", { className: "bd-meta", textContent: `${size} · ${row.host || ""} · ${shortDetail(row.engine_detail) || row.backend || "—"}` }),
        node("div", { className: "bd-mult", textContent: mult ? `${mult.toFixed(2)}×` : "—" }),
        node("div", { className: "bd-small", textContent: `prefill 8K ${fmt(row.prefill_8k)} tok/s${row.power_w ? ` · ${Math.round(row.power_w)} W` : ""}` }));
    });
    return node("div", { className: "bd-ladder" }, ...cards);
  }

  function memory() {
    const keys = ["flash", "glm", "inkling"].filter(key => {
      const rows = (window.lab.state.data?.sweeps || []).filter(row => familyOf(row.model) === key);
      return rows.length && hostModelFor(key);
    });
    const bars = keys.map(key => {
      const rows = (window.lab.state.data?.sweeps || []).filter(row => familyOf(row.model) === key);
      const best = rows.sort((a, b) => (b.decode_0k || 0) - (a.decode_0k || 0))[0];
      const model = hostModelFor(key, best?.engine);
      const gib = Number(model.gib) || 0;
      const width = Math.max(2, Math.min(100, (gib / 120) * 100));
      return node("div", { className: "bd-mem-row" },
        node("div", { className: "bd-mem-name", textContent: familyName(key) }),
        node("div", { className: "bd-mem-track" },
          node("div", { className: "bd-mem-fill", style: `width:${width}%` })),
        node("div", { className: "bd-mem-ctx", textContent: `${fmt(gib)} GiB weights${model.ctx ? ` · ${Math.round(model.ctx / 1024)}K ctx` : ""}` }));
    });
    return node("div", { className: "bd-memory" }, ...bars,
      node("p", { className: "bd-note", textContent: "Weights only, from each host model's GGUF size. KV cache and runtime overhead are not included; the machine cards show live GTT." }));
  }

  function lineChart(title, xCats, series, yMax, unit) {
    const W = 520, H = 230, left = 52, right = 14, top = 16, bottom = 34;
    const plotW = W - left - right, plotH = H - top - bottom;
    const sx = index => left + (index / (xCats.length - 1)) * plotW;
    const sy = value => top + plotH - (value / yMax) * plotH;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.setAttribute("class", "bd-chart");
    const add = (tag, attrs, text) => {
      const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
      for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
      if (text != null) el.textContent = text;
      svg.append(el);
      return el;
    };
    for (let i = 0; i <= 4; i += 1) {
      const value = (yMax / 4) * i;
      const y = sy(value);
      add("line", { x1: left, x2: W - right, y1: y, y2: y, stroke: "#243440", "stroke-width": "1" });
      add("text", { x: left - 7, y: y + 3, fill: "#7f93a4", "font-size": "10", "text-anchor": "end" }, fmt(value, 0));
    }
    xCats.forEach((label, index) => {
      add("text", { x: sx(index), y: H - 10, fill: "#7f93a4", "font-size": "10", "text-anchor": "middle" }, label);
    });
    for (const item of series) {
      const points = item.points.filter(([, value]) => typeof value === "number" && value >= 0);
      if (!points.length) continue;
      const coords = points.map(([index, value]) => `${sx(index)},${sy(value)}`).join(" ");
      add("polyline", { points: coords, fill: "none", stroke: item.color, "stroke-width": "1.8", "stroke-linejoin": "round" });
      for (const [index, value] of points) add("circle", { cx: sx(index), cy: sy(value), r: "2.6", fill: item.color });
    }
    add("text", { x: left, y: 11, fill: "#a9bccd", "font-size": "10", "letter-spacing": "1" }, title.toUpperCase());
    add("text", { x: W - right, y: 11, fill: "#7f93a4", "font-size": "10", "text-anchor": "end" }, unit);
    return svg;
  }

  function contextSection(rows, family) {
    const variants = uniqueVariants(rows).slice(-4);
    const series = variants.map((row, index) => ({
      label: row.engine,
      color: COLORS[index % COLORS.length],
      points: [
        [0, row.decode_0k],
        [1, row.decode_8k],
        [3, null],
      ],
      prefill: [
        [0, row.prefill_512],
        [1, row.prefill_8k],
        [2, row.prefill_32k],
        [3, null],
      ],
    }));
    const decodeMax = Math.max(30, ...series.flatMap(s => s.points.map(([, v]) => v || 0)));
    const prefillMax = Math.max(100, ...series.flatMap(s => s.prefill.map(([, v]) => v || 0)));
    const roundMax = value => Math.ceil(value / 100) * 100;
    const legend = node("div", { className: "bd-legend" }, ...series.map(s =>
      node("span", {}, node("i", { style: `background:${s.color}` }), s.label)));
    return node("div", {},
      node("div", { className: "bd-charts" },
        lineChart("Decode throughput", ["0", "8K", "32K", "64K"], series, roundMax(decodeMax), "tok/s"),
        lineChart("Cold prefill", ["512", "8K", "32K", "64K"], series.map(s => ({ ...s, points: s.prefill })), roundMax(prefillMax), "tok/s")),
      legend,
      node("p", { className: "bd-note", textContent: "Our sweeps measure 0/512, 8K and 32K; a 64K column stays empty until it is measured. Lines join only measured points." }));
  }

  function matrix(sweeps, scores, focus) {
    const families = [...new Set(sweeps.map(row => familyOf(row.model)))];
    const rows = [];
    for (const family of families) {
      const variants = uniqueVariants(sweeps.filter(row => familyOf(row.model) === family));
      const best = variants.sort((a, b) => (b.decode_0k || 0) - (a.decode_0k || 0))[0];
      if (!best) continue;
      const model = hostModelFor(family, best.engine);
      const score = scores.get(family);
      rows.push({ family, row: best, model, score });
    }
    rows.sort((a, b) => (b.row.decode_0k || 0) - (a.row.decode_0k || 0));
    const head = ["Model / engine", "Size", "Decode 0K", "Decode 8K", "Prefill 8K", "Prefill 32K", "Avg score", "Runs"];
    const table = node("table", { className: "bd-table" },
      node("thead", {}, node("tr", {}, ...head.map(text => node("th", { scope: "col", textContent: text })))),
      node("tbody", {}, ...rows.map(item => node("tr", { className: item.family === focus ? "focus" : "" },
        node("td", {}, node("strong", { textContent: familyName(item.family) }), node("small", { textContent: `${item.row.engine} · ${shortDetail(item.row.engine_detail) || item.row.backend || ""}` })),
        node("td", { textContent: item.model?.gib ? `${fmt(item.model.gib)} GiB` : "—" }),
        node("td", { textContent: fmt(item.row.decode_0k) }),
        node("td", { textContent: fmt(item.row.decode_8k) }),
        node("td", { textContent: fmt(item.row.prefill_8k) }),
        node("td", { textContent: fmt(item.row.prefill_32k) }),
        node("td", { textContent: item.score ? `${fmt(item.score.sum / item.score.count)}%` : "—" }),
        node("td", { textContent: item.score ? String(item.score.count) : "—" })))));
    return node("div", { className: "bd-table-wrap" }, table);
  }

  function render() {
    const catalog = window.lab.state.data;
    if (!catalog) {
      body.replaceChildren(node("p", { className: "bd-note", textContent: "Loading the lab catalog…" }));
      return;
    }
    const sweeps = catalog.sweeps || [];
    if (!sweeps.length) {
      body.replaceChildren(node("p", { className: "bd-note", textContent: "No measured sweeps are available yet. Run a sweep or a llama-bench card, then reload." }));
      return;
    }
    const families = [...new Set(sweeps.map(row => familyOf(row.model)))]
      .sort((a, b) => Math.max(...sweeps.filter(r => familyOf(r.model) === b).map(r => r.decode_0k || 0))
        - Math.max(...sweeps.filter(r => familyOf(r.model) === a).map(r => r.decode_0k || 0)));
    const preferred = families.includes("flash") ? "flash" : families[0];
    const selected = familyPicker?.value && families.includes(familyPicker.value) ? familyPicker.value : preferred;
    const rows = sweeps.filter(row => familyOf(row.model) === selected);
    const scores = scoredByFamily();
    const dates = sweeps.map(row => row.date).filter(Boolean).sort();
    const newest = dates[dates.length - 1] || "—";

    familyPicker = node("select", { className: "bd-select", ariaLabel: "Model family" },
      ...families.map(key => node("option", { value: key, textContent: familyName(key), selected: key === selected })));
    familyPicker.value = selected;
    familyPicker.addEventListener("change", render);

    const header = node("div", { className: "bd-head" },
      node("div", {},
        node("div", { className: "bd-title", textContent: familyName(selected) }),
        node("div", { className: "bd-sub", textContent: "TECHNICAL BREAKDOWN · STRIX HALO (GFX1151)" })),
      node("div", { className: "bd-head-right" },
        node("div", { textContent: "RYZEN AI MAX+ 395 · 128 GB" }),
        node("div", { className: "bd-dim", textContent: `MEASURED SWEEPS TO ${newest} · ${rows.length} ROWS` }),
        familyPicker));

    const scored = scores.get(selected);
    const hero = node("div", { className: "bd-hero" },
      node("div", {}, node("span", { className: "bd-kicker", textContent: "BEST MEASURED DECODE" }), node("div", { className: "bd-hero-big", textContent: `${fmt(Math.max(...rows.map(r => r.decode_0k || 0)))} tok/s` })),
      node("div", {}, node("span", { className: "bd-kicker", textContent: "BEST PREFILL" }), node("div", { className: "bd-hero-big", textContent: `${fmt(Math.max(...rows.map(r => r.prefill_8k || r.prefill_32k || 0)))} tok/s` })),
      node("div", {}, node("span", { className: "bd-kicker", textContent: "AVERAGE SCORE" }), node("div", { className: "bd-hero-big", textContent: scored ? `${fmt(scored.sum / scored.count)}%` : "—" }), node("span", { className: "bd-small", textContent: scored ? `${scored.count} scored runs` : "no scored runs" })));

    body.replaceChildren(header, hero,
      node("div", { className: "bd-rule" }),
      section("01", "ENGINE SPEED LADDER · MEASURED DECODE"),
      ladder(rows, selected),
      node("div", { className: "bd-rule" }),
      section("02", "MEMORY FOOTPRINT · WEIGHTS BY MODEL"),
      memory(),
      node("div", { className: "bd-rule" }),
      section("03", "CONTEXT SCALING · MEASURED POINTS"),
      contextSection(rows, selected),
      node("div", { className: "bd-rule" }),
      section("04", "MODEL MATRIX · SINGLE-STREAM MEASUREMENTS"),
      matrix(sweeps, scores, selected),
      node("p", { className: "bd-note", textContent: "Throughput is single-stream and server-reported; agent scores are scripted checks, not quality grades. Blank cells were not measured. Sweeps and runs come from this dashboard's live catalog." }));
  }

  window.renderBreakdown = async () => {
    if (!window.lab.state.data) {
      if (!body.dataset.waiting) {
        body.dataset.waiting = "1";
        body.replaceChildren(node("p", { className: "bd-note", textContent: "Loading the lab catalog…" }));
        setTimeout(() => window.renderBreakdown?.(), 700);
      }
      return;
    }
    delete body.dataset.waiting;
    if (!body.childElementCount) {
      body.replaceChildren(node("p", { className: "bd-note", textContent: "Loading measured sweeps and runs…" }));
    }
    if (runs === null) {
      try { runs = (await request("/runs")).runs || []; } catch { runs = []; }
    }
    try { render(); } catch (error) {
      body.replaceChildren(node("p", { className: "bd-note", textContent: "The report could not be drawn: " + (error.message || error) }));
    }
  };
})();
