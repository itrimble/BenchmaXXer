"use strict";
// Interactive telemetry panels: decode/prefill tok/s, context fill, GTT & RAM, Thunderbolt traffic,
// package power and edge temperature. Supports Fit / 2m / 5m / 10m windows + hover crosshair tooltips.
(function () {
const lab = window.lab;
const { node, $ } = lab;
const NS = "http://www.w3.org/2000/svg";
const HOST_COLORS = ["#36d6c3", "#a78bfa", "#60a9ff", "#f5b951"];
const MAX_WINDOW_S = 600, H = 156, PAD_L = 44, PAD_R = 10, PAD_T = 10, PAD_B = 22;
const panels = {};

let windowPref = "fit";
try {
  const saved = localStorage.getItem("lab.chart.window");
  if (saved && ["fit", "120", "300", "600"].includes(saved)) windowPref = saved;
} catch { /* ignore */ }

function svgEl(tag, attrs, text) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, String(v));
  if (text != null) el.textContent = text;
  return el;
}

function niceMax(v, floor) {
  const top = Math.max(v || 0, floor || 1);
  const step = Math.pow(10, Math.floor(Math.log10(top)));
  for (const m of [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (m * step >= top) return m * step;
  return 10 * step;
}

function fmt(v) {
  if (v == null || !Number.isFinite(v)) return "—";
  return v >= 1000 ? (v / 1000).toFixed(v >= 10000 ? 0 : 1) + "k" : v >= 10 ? v.toFixed(0) : v.toFixed(1);
}

function fmtClock(sec) {
  if (!Number.isFinite(sec) || sec <= 0) return "";
  return new Date(sec * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function fmtSpanLabel(spanS) {
  if (spanS >= 90) return `−${Math.round(spanS / 60)} min`;
  return `−${Math.max(1, Math.round(spanS))} s`;
}

function syncWindowButtons() {
  const group = $("#chart-window-group");
  if (group) {
    group.querySelectorAll("button[data-window]").forEach(btn => {
      const on = btn.dataset.window === windowPref;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }
  const tag = $("#telemetry-window-tag");
  if (tag) {
    tag.textContent = windowPref === "fit" ? "auto-fit"
      : windowPref === "120" ? "last 2 minutes"
      : windowPref === "300" ? "last 5 minutes"
      : "last 10 minutes";
  }
}

$("#chart-window-group")?.addEventListener("click", event => {
  const btn = event.target.closest("button[data-window]");
  if (!btn) return;
  windowPref = btn.dataset.window;
  try { localStorage.setItem("lab.chart.window", windowPref); } catch { /* ignore */ }
  syncWindowButtons();
  renderCharts();
});

function panel(key, title, sub) {
  if (panels[key]) {
    panels[key].titleEl.textContent = title;
    panels[key].svg.setAttribute("aria-label", title);
    panels[key].sub.textContent = sub;
    return panels[key];
  }
  const titleEl = node("h3", { textContent: title });
  const svg = svgEl("svg", { class: "tchart-svg", role: "img", "aria-label": title });
  const tip = node("div", { className: "tchart-tip", hidden: true });
  const stage = node("div", { className: "tchart-stage" }, svg, tip);
  const p = {
    box: node("figure", { className: "tchart" }),
    titleEl,
    sub: node("p", { className: "tsub", textContent: sub }),
    svg, tip, stage,
    legend: node("figcaption", { className: "tlegend" }),
    meta: null,
    hoverClientX: null,
  };
  p.box.append(titleEl, p.sub, stage, p.legend);
  $("#charts").append(p.box);

  stage.addEventListener("pointermove", event => {
    p.hoverClientX = event.clientX;
    paintHover(p, event);
  });
  stage.addEventListener("pointerleave", () => {
    p.hoverClientX = null;
    clearHover(p);
  });

  panels[key] = p;
  return p;
}

function clearHover(p) {
  p.tip.hidden = true;
  p.svg.querySelector(".tchart-hover")?.remove();
}

function nearestPoint(points, targetT, maxGapS) {
  let best = null, bestDist = Infinity;
  for (const [t, v] of points) {
    if (v == null) continue;
    const d = Math.abs(t - targetT);
    if (d < bestDist) { bestDist = d; best = [t, v]; }
  }
  return best && bestDist <= maxGapS ? best : null;
}

function paintHover(p, event) {
  const m = p.meta;
  if (!m || !m.hasData) return clearHover(p);
  const rect = p.svg.getBoundingClientRect();
  if (!rect.width) return;
  const relX = event.clientX - rect.left;
  const plotLeft = PAD_L, plotRight = m.width - PAD_R;
  const clampedX = Math.max(plotLeft, Math.min(plotRight, relX * (m.width / rect.width)));
  const frac = (clampedX - plotLeft) / Math.max(1, plotRight - plotLeft);
  const targetT = m.tmin + frac * m.spanS;
  const maxGap = Math.max(6, m.spanS * 0.08);

  const hits = [];
  for (const line of m.lines) {
    const pt = nearestPoint(line.points, targetT, maxGap);
    if (pt) hits.push({ line, t: pt[0], v: pt[1] });
  }
  if (!hits.length) return clearHover(p);

  const snapT = hits[0].t;
  const cx = m.x(snapT);
  const group = svgEl("g", { class: "tchart-hover" });
  group.append(svgEl("line", { x1: cx, x2: cx, y1: PAD_T, y2: H - PAD_B, class: "tcross" }));
  for (const h of hits) {
    group.append(svgEl("circle", { cx: m.x(h.t), cy: m.y(h.v), r: 3.4, fill: h.line.color, stroke: "#0b0f14", "stroke-width": 1.4 }));
  }
  p.svg.querySelector(".tchart-hover")?.remove();
  p.svg.append(group);

  p.tip.replaceChildren(
    node("div", { className: "tchart-tip-t", textContent: fmtClock(snapT) }),
    ...hits.map(h => node("div", { className: "tchart-tip-row" },
      node("i", { style: `background:${h.line.color}` }),
      node("span", { textContent: h.line.label }),
      node("b", { textContent: `${fmt(h.v)} ${m.unit}` }))));
  p.tip.hidden = false;

  const pctX = (cx / m.width) * 100;
  p.tip.style.left = pctX > 62 ? "auto" : `${Math.min(72, Math.max(2, pctX + 2))}%`;
  p.tip.style.right = pctX > 62 ? `${Math.max(2, 100 - pctX + 2)}%` : "auto";
}

function draw(p, lines, unit, floor, fixedMax) {
  const width = Math.max(240, Math.round(p.svg.getBoundingClientRect().width || 520));
  p.svg.setAttribute("viewBox", `0 0 ${width} ${H}`);
  p.svg.style.height = H + "px";

  let tmax = 0, tminData = Infinity, vmax = 0;
  for (const line of lines) {
    for (const [t, v] of line.points) {
      if (t > tmax) tmax = t;
      if (v != null && t < tminData) tminData = t;
    }
  }
  let spanS = windowPref === "fit" ? MAX_WINDOW_S : Number(windowPref) || MAX_WINDOW_S;
  if (windowPref === "fit" && Number.isFinite(tminData) && tmax > tminData) {
    spanS = Math.max(30, Math.min(MAX_WINDOW_S, Math.ceil((tmax - tminData) * 1.05)));
  }
  const tmin = tmax - spanS;

  for (const line of lines) {
    for (const [t, v] of line.points) {
      if (v != null && t >= tmin && v > vmax) vmax = v;
    }
  }
  const top = fixedMax ? Math.max(fixedMax, niceMax(vmax, floor)) : niceMax(vmax, floor);
  const x = t => PAD_L + (width - PAD_L - PAD_R) * ((t - tmin) / Math.max(1, spanS));
  const y = v => PAD_T + (H - PAD_T - PAD_B) * (1 - v / top);

  const kids = [];
  for (const frac of [0, 0.5, 1]) {
    const v = top * frac;
    kids.push(svgEl("line", { x1: PAD_L, x2: width - PAD_R, y1: y(v), y2: y(v), class: "tgrid" }));
    kids.push(svgEl("text", { x: PAD_L - 6, y: y(v) + 3.5, "text-anchor": "end", class: "taxis" }, fmt(v)));
  }
  const axisLabels = [[fmtSpanLabel(spanS), tmin], [fmtSpanLabel(spanS / 2), tmin + spanS / 2], ["now", tmax]];
  for (const [label, at] of axisLabels) {
    kids.push(svgEl("text", {
      x: x(at), y: H - 5,
      "text-anchor": label === "now" ? "end" : label === axisLabels[1][0] ? "middle" : "start",
      class: "taxis",
    }, label));
  }

  let hasData = false;
  for (const line of lines) {
    let d = "", gap = true;
    const vis = line.points.filter(([t, v]) => t >= tmin);
    for (let idx = 0; idx < vis.length; idx++) {
      const [t, v] = vis[idx];
      if (v == null) { gap = true; continue; }
      const px = x(t), py = y(v);
      d += `${gap ? "M" : "L"}${px.toFixed(1)},${py.toFixed(1)}`;
      const prevNull = idx === 0 || vis[idx - 1][1] == null;
      const nextNull = idx === vis.length - 1 || vis[idx + 1][1] == null;
      if (prevNull && nextNull) {
        kids.push(svgEl("circle", { cx: px.toFixed(1), cy: py.toFixed(1), r: 2.8, fill: line.color }));
      }
      gap = false;
      hasData = true;
    }
    if (d) {
      kids.push(svgEl("path", {
        d, fill: "none", stroke: line.color, "stroke-width": 1.85,
        "stroke-dasharray": line.dash ? "5 4" : "none",
        "vector-effect": "non-scaling-stroke",
      }));
    }
  }
  if (!hasData) {
    kids.push(svgEl("text", { x: width / 2, y: H / 2, "text-anchor": "middle", class: "taxis" }, "No samples yet"));
  }
  p.svg.replaceChildren(...kids);
  p.meta = { width, tmax, tmin, spanS, x, y, lines, unit, hasData };
  if (p.hoverClientX != null) {
    paintHover(p, { clientX: p.hoverClientX });
  } else {
    p.tip.hidden = true;
  }

  p.legend.replaceChildren(...lines.map(line => {
    const latest = [...line.points].reverse().find(([t, v]) => v != null && t >= tmin);
    const valStr = latest ? (line.format ? line.format(latest[1]) : `${fmt(latest[1])} ${unit}`) : "—";
    return node("span", { className: "tkey" },
      node("i", { className: line.dash ? "dash" : "", style: `--c:${line.color}` }),
      `${line.label} ${valStr}`);
  }));
}

function hostColor(name) {
  const hosts = (lab.state.data?.hosts || []).map(h => h.host);
  const i = hosts.indexOf(name);
  return HOST_COLORS[(i < 0 ? 0 : i) % HOST_COLORS.length];
}

function perModel(field, transform, format) {
  const lines = [];
  for (const [host, series] of Object.entries(lab.live.series)) {
    const aliases = [];
    const engByAlias = {};
    for (const p of series) {
      for (const s of p.srv || []) {
        if (s.a && !aliases.includes(s.a)) aliases.push(s.a);
        if (s.a && s.eng) engByAlias[s.a] = s.eng;
      }
    }
    aliases.forEach((alias, i) => lines.push({
      label: `${alias}${engByAlias[alias] ? ` [${engByAlias[alias]}]` : ""} · ${host}`,
      color: hostColor(host),
      dash: i > 0,
      format,
      points: series.map(p => {
        const s = (p.srv || []).find(item => item.a === alias);
        const raw = s ? s[field] : null;
        return [p.t, raw != null ? (transform ? transform(raw, s) : raw) : null];
      }),
    }));
  }
  return lines;
}

function perHost(field, suffix, dash) {
  return Object.entries(lab.live.series).map(([host, series]) => ({
    label: host + (suffix || ""),
    color: hostColor(host),
    dash: !!dash,
    points: series.map(p => [p.t, p[field] ?? null]),
  }));
}

function linkLine() {
  const views = Object.values(lab.live.data?.hosts || {});
  const link = views.map(v => (v.thunderbolt || [])[0]).find(Boolean);
  const speed = views.map(v => v.latest?.tb_speed).find(v => v != null);
  if (!link) return "No Thunderbolt peer reported on either machine.";
  const lanes = link.rx_lanes === link.tx_lanes ? link.rx_lanes : `${link.rx_lanes}/${link.tx_lanes}`;
  return `thunderbolt0 byte counters. Negotiated link: ${lanes} lanes × ${link.rx_gbps_per_lane} Gb/s = ${link.rx_gbps} Gb/s each way` +
    (link.generation ? ` (router generation ${link.generation})` : "") + (speed ? `; the interface reports ${speed / 1000} Gb/s.` : ".");
}

function kvSourceLine() {
  const servers = Object.values(lab.live.data?.hosts || {}).flatMap(v => v.servers || []);
  const hasMetrics = servers.some(s => s.kv_source === "/metrics");
  const hasSlots = servers.some(s => s.kv_source === "/slots");
  if (hasMetrics && hasSlots) return "Mix of /metrics (kv_cache_usage_ratio) and /slots occupancy.";
  if (hasMetrics) return "From llama-server /metrics (kv_cache_usage_ratio).";
  return "From llama-server /slots: busy slot tokens ÷ total slot context (dashed: cached prompt reuse %).";
}

function moeAndAbsentCard() {
  const PT = (tech, simple) => (window.plain ? window.plain.t(tech, simple) : tech);
  const absent = {};
  for (const view of Object.values(lab.live.data?.hosts || {})) {
    for (const [key, why] of Object.entries(view.absent || {})) if (!key.startsWith("volt_mv")) absent[key] = why;
  }

  const moeLines = [];
  for (const host of lab.state.data?.hosts || []) {
    for (const m of host.models || []) {
      if (m.state !== "running" || !m.arch?.moe) continue;
      const a = m.arch;
      const pctAct = a.params_total ? (100 * a.params_active / a.params_total).toFixed(1) : "—";
      moeLines.push(`${m.preset} (${host.host}): ${a.experts_used}/${a.experts} experts active per token · ${(a.params_active / 1e9).toFixed(1)}B / ${(a.params_total / 1e9).toFixed(1)}B active (${pctAct}%)`);
    }
  }

  const activeEngLines = [];
  for (const host of lab.state.data?.hosts || []) {
    for (const a of lab.activeEnginesForHost?.(host) || []) {
      const e = a.engine || {};
      const commit = e.commit ? ` ${String(e.commit).slice(0, 7)}` : "";
      const backend = e.backend ? ` (${e.backend})` : "";
      activeEngLines.push(`${host.host}: ${e.name}${commit}${backend} serving ${a.model}${a.port ? " :" + a.port : ""}`);
    }
  }

  const rows = [
    [
      PT("Active inference engines", "Running AI engines"),
      activeEngLines.length
        ? activeEngLines.join(" | ")
        : PT("None active right now (installed on fleet: llama.cpp, Strata, StrixFold, TensorFold, Halogen).", "No AI engine running right now."),
    ],
    [
      PT("MoE expert routing", "AI specialist routing"),
      moeLines.length
        ? moeLines.join(" | ") + " — " + PT("static GGUF profile; per-token dynamic expert IDs are not emitted by stock llama.cpp.", "active ratio from model file; per-word expert IDs aren't exposed by llama.cpp.")
        : PT("No MoE model running right now. Static active-expert ratio appears here when loaded; per-token dynamic expert IDs are not exposed by stock llama.cpp.", "No specialist (MoE) model running right now. Active ratio appears here when loaded."),
    ],
  ];
  if (absent.fan_rpm) rows.push(["Fan speed", absent.fan_rpm]);
  if (absent.wall_power_w) {
    rows.push([
      PT("Wall power", "Wall-outlet power"),
      PT(absent.wall_power_w, "No smart plug connected (optional: ~/.cache/bench-suite/wall-power.json). Chip Power above is the processor/GPU chip only."),
    ]);
  }
  if (absent.gpu_busy_pct) {
    rows.push([PT("GPU busy %", "GPU activity"), absent.gpu_busy_pct]);
  }

  return node("figure", { className: "tchart absent" },
    node("h3", { textContent: PT("MoE profile & hardware limits", "Model internals & sensor limits") }),
    node("dl", {}, ...rows.flatMap(([k, v]) => [node("dt", { textContent: k }), node("dd", { textContent: v })])));
}

function renderCharts() {
  const box = $("#charts");
  if (!box || !lab.live.data) return;
  const PT = (tech, simple) => (window.plain ? window.plain.t(tech, simple) : tech);
  syncWindowButtons();
  draw(panel("gen",
    PT("Decode tokens/s", "AI Writing Speed (tokens/sec)"),
    PT("llama-server /slots: tokens decoded between samples ÷ host time. 0 while waiting on a tool.",
       "How fast the AI writes its answer (~¾ word per token). Drops to 0 while running a tool or idle.")),
       perModel("g"), "tok/s", 5);
  draw(panel("pp",
    PT("Prefill tokens/s", "AI Reading Speed (tokens/sec)"),
    PT("llama-server /slots: prompt tokens processed between samples ÷ host time. Cached tokens excluded.",
       "How fast the AI reads your prompt and project files before it starts replying.")),
       perModel("p"), "tok/s", 50);

  // KV Cache Use (% occupied solid + % cached prompt reuse dashed)
  const kvLines = [
    ...perModel("kv", null, v => `${v.toFixed(1)}%`),
    ...perModel("kvc", null, v => `${v.toFixed(1)}% cached`).map(l => ({ ...l, label: l.label + " cache", dash: true })),
  ];
  draw(panel("kv",
    PT("KV cache use (%)", "AI Short-Term Cache Used (%)"),
    PT(kvSourceLine(), "How full the AI's short-term conversation memory is (solid: total used; dashed: prompt cache reused).")),
       kvLines, "%", 25, 100);

  // GPU SMU GFX Activity (%) from gpu_metrics v3.0 (NOT broken gpu_busy_percent!) + live shader clock MHz in legend
  const gfxLines = Object.entries(lab.live.series).map(([host, series]) => {
    const latestClk = [...series].reverse().find(p => p.gfx_clk != null)?.gfx_clk;
    return {
      label: host,
      color: hostColor(host),
      dash: false,
      format: v => `${Math.round(v)}%` + (latestClk ? ` (${latestClk} MHz)` : ""),
      points: series.map(p => [p.t, p.gfx_act ?? null]),
    };
  });
  draw(panel("gpuact",
    PT("GPU SMU activity (%) & shader clock", "AI Chip Workload (%) & Clock"),
    PT("amdgpu gpu_metrics v3.0 average_gfx_activity (0% idle, ~98% busy) + current_gfxclk. Does not use gpu_busy_percent.",
       "Real workload on each mini-PC's AI chip (0% when idle, up to 100% when generating) plus live clock speed in MHz.")),
       gfxLines, "%", 20, 100);

  const memLines = [
    ...perHost("gtt_used", PT(" GTT", " AI mem"), false),
    ...perHost("mem_used", " RAM", true),
  ];
  draw(panel("mem",
    PT("GPU (GTT) & System RAM (GiB)", "AI & System Memory Used (GB)"),
    PT("Solid: GPU-addressable GTT in use (120 GiB pool). Dashed: total system RAM in use (124 GiB).",
       "Solid line: memory held by AI models (out of 120 GB). Dashed line: total computer RAM used (out of 124 GB).")),
       memLines, PT("GiB", "GB"), 64, 128);

  // Thunderbolt link latency (µs)
  draw(panel("tbrtt",
    PT("Thunderbolt link latency (µs)", "Cable Ping Between Both PCs (µs)"),
    PT("1-packet ICMP RTT over thunderbolt0 in microseconds (peer addresses never leave the host).",
       "Round-trip response time over the Thunderbolt cable linking strix1 and strix2 (1,000 µs = 1 ms).")),
       perHost("tb_rtt_us"), "µs", 500);

  const tb = [];
  for (const line of perHost("tb_rx", " rx", false)) tb.push(line);
  for (const line of perHost("tb_tx", " tx", true)) tb.push(line);
  draw(panel("tb",
    PT("Thunderbolt link traffic (Mbit/s)", "Cable Traffic Between Both PCs (Mbit/s)"),
    PT(linkLine(), "Data flowing over the 20 Gb/s Thunderbolt cable linking strix1 and strix2 (active mainly for giant 2-PC models).")),
       tb, "Mbit/s", 1);

  const pwrLines = [...perHost("ppt", " PPT", false)];
  const wallLines = perHost("wall_w", " wall", true).filter(l => l.points.some(([, v]) => v != null));
  pwrLines.push(...wallLines);
  draw(panel("ppt",
    PT(wallLines.length ? "Package PPT & Wall Power (W)" : "Package power, amdgpu PPT (W)",
       wallLines.length ? "Chip & Wall Power Draw (Watts)" : "Chip Power Draw (Watts)"),
    PT(wallLines.length ? "Solid: SoC package power (amdgpu PPT). Dashed: external wall meter." : "SoC package power from the SMU via hwmon. Not wall power.",
       "Electrical power drawn by the processor/GPU chip (dashed line appears automatically if a wall meter is connected).")),
       pwrLines, "W", 20);

  draw(panel("edge",
    PT("GPU edge temperature (°C)", "Chip Temperature (°C)"),
    PT("amdgpu hwmon edge sensor.",
       "How hot the AI chip is running (under ~80 °C is normal during heavy AI workloads).")),
       perHost("edge"), "°C", 50);

  const fanLines = perHost("fan_rpm", " fan", false).filter(l => l.points.some(([, v]) => v != null));
  if (fanLines.length) {
    draw(panel("fan", PT("Fan speed (RPM)", "Cooling Fan Speed (RPM)"), "hwmon fan tachometer sensor."), fanLines, "RPM", 1000);
  }

  const old = box.querySelector(".absent");
  const fresh = moeAndAbsentCard();
  if (old) old.replaceWith(fresh); else box.append(fresh);
}

syncWindowButtons();
lab.renderCharts = renderCharts;
})();
