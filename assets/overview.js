"use strict";
// Machine cards, the job under each card, live SSE ingestion + fallback /live poller. Every value uses textContent.
(function () {
const lab = window.lab;
const { node, $, state, ACCENTS } = lab;
const PT = (tech, simple) => (window.plain ? window.plain.t(tech, simple) : tech);
const LEDS = 22, JOB_LEDS = 40, POWER_FULL_W = 120, TEMP_FULL_C = 100, WINDOW_S = 600;
const live = { data: null, series: {}, lastT: {}, timer: null, failures: 0, sseActive: false };
const desktopPreview = {}; // host -> { open: bool, timer: number|null, inflight: bool }
lab.live = live;

const num = v => typeof v === "number" && Number.isFinite(v);
const clock = s => {
  if (!num(s)) return "—";
  s = Math.max(0, Math.round(s));
  return `${Math.floor(s / 3600)}:${String(Math.floor(s % 3600 / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
};
const rate = v => num(v) ? (v >= 100 ? v.toFixed(0) : v.toFixed(1)) : "—";
const kTok = v => num(v) ? (v >= 1024 ? (v / 1024).toFixed(1) + "K" : String(v)) : "—";

function ledStrip(key, label, tone, count) {
  const strip = node("div", { className: "leds " + tone, role: "meter", ariaLabel: label, title: label });
  strip.dataset.meter = key;
  strip.setAttribute("aria-valuemin", "0");
  strip.setAttribute("aria-valuemax", "100");
  for (let i = 0; i < (count || LEDS); i++) strip.append(node("i"));
  return strip;
}

function paintStrip(strip, fraction, text, title, heat, instant) {
  const cells = strip.children;
  const clamped = Math.max(0, Math.min(1, fraction || 0));
  const filled = Math.round(cells.length * clamped);
  for (let i = 0; i < cells.length; i++) {
    const on = i < filled;
    const warm = !!heat && on && i >= cells.length * 0.62;
    const hot = !!heat && on && i >= cells.length * 0.85;
    if (!instant && (cells[i].classList.contains("on") !== on || cells[i].classList.contains("hot") !== !!hot)) {
      cells[i].style.transitionDelay = `${(on ? i : cells.length - 1 - i) * 12}ms`;
    } else if (instant) {
      cells[i].style.transitionDelay = "0ms";
    }
    cells[i].classList.toggle("on", on);
    cells[i].classList.toggle("warm", !!(warm && !hot));
    cells[i].classList.toggle("hot", !!hot);
  }
  strip.setAttribute("aria-valuenow", String(Math.round(clamped * 100)));
  if (title) strip.title = title;
  const value = strip.parentElement && strip.parentElement.querySelector(`[data-value="${strip.dataset.meter}"]`);
  if (value && text != null) value.textContent = text;
}

function ledRow(key, label, tone) {
  const name = node("span", { textContent: label });
  name.dataset.label = key;
  const value = node("span", { textContent: "—" });
  value.dataset.value = key;
  return [name, ledStrip(key, label, tone), value];
}

function checkIcon() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const circle = document.createElementNS(ns, "circle");
  for (const [k, v] of Object.entries({ cx: 12, cy: 12, r: 10, fill: "currentColor", stroke: "none" })) circle.setAttribute(k, v);
  const path = document.createElementNS(ns, "path");
  for (const [k, v] of Object.entries({ d: "M7 12.5l3.2 3.2L17 9", stroke: "#08201c", "stroke-width": "2.4" })) path.setAttribute(k, v);
  svg.append(circle, path);
  return svg;
}

function terminalIcon() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", "M4 5h16v14H4z M7 9l3 3-3 3M12 15h5");
  svg.append(path);
  return svg;
}

// ---- runs and servers from /live & SSE ------------------------------------------------------------------------
function liveRunsFor(hostName) {
  return (live.data?.runs || []).filter(r => r.host === hostName && r.status === "live");
}
function runFor(hostName) {
  const runs = (live.data?.runs || []).filter(r => r.host === hostName);
  return runs.find(r => r.status === "live") || runs[0] || null;
}
function liveHost(hostName) { return live.data?.hosts?.[hostName] || null; }
function serverFor(hostName, alias) {
  if (!alias) return null;
  return (liveHost(hostName)?.servers || []).find(s => s.alias === alias) || null;
}

function activeJobsFor(host) {
  if (!host?.online) return [];
  const h = host.host;
  const items = [];
  const claimedPresets = new Set();

  // 1. All live runs on this host (real state.json benchmarks + ComfyUI + GPU locks + untracked sandboxes)
  for (const run of liveRunsFor(h)) {
    if (run.preset) claimedPresets.add(run.preset);
    const gpuHeavy = !run.synthetic || !!run.comfyui?.up || run.kind === "gpu-lock";
    const label = run.synthetic
      ? (run.comfyui?.up ? `ComfyUI (${run.comfyui.tree || "8188"})` : (run.title || run.model))
      : `${run.preset || run.model} · ${run.title}`;
    items.push({ kind: "run", key: "run:" + run.run_id, run, label, gpu: gpuHeavy });
  }

  // 2. Active capture on this host
  const capture = live.data?.captures?.[h];
  if (capture) {
    if (capture.preset) claimedPresets.add(capture.preset);
    items.push({ kind: "capture", key: "capture:" + capture.preset, capture, label: `Capture · ${capture.preset}`, gpu: true });
  }

  // 3. Active routing smoke test on this host
  if (state.smoking.has(h)) {
    items.push({ kind: "smoke", key: "smoke:" + h, label: PT("Routing smoke test", "Asking AI model…"), gpu: true });
  }

  // 4. Any busy inference server not already owned by a live run or capture above
  for (const srv of (liveHost(h)?.servers || [])) {
    if ((srv.busy_slots || 0) <= 0) continue;
    if (srv.alias && claimedPresets.has(srv.alias)) continue;
    items.push({ kind: "ext", key: "ext:" + srv.port, server: srv, label: `Inference · ${srv.alias || ":" + srv.port}`, gpu: true });
  }

  // 5. Active load / unload / stage / auto-recorder jobs on this host
  for (const [jkey, job] of Object.entries(state.data?.jobs || {})) {
    if (job?.state !== "working") continue;
    const isMine = jkey.startsWith(h + "/") || jkey.startsWith("stage:" + h + ":");
    if (!isMine) continue;
    const act = job.action || "working";
    const target = jkey.split(":").pop().replace(h + "/", "");
    items.push({ kind: "op", key: "op:" + jkey, action: act, target, label: `${act} ${target}`, gpu: act !== "offload" });
  }
  for (const act of ((state.data?.auto || {}).active || [])) {
    if (act.host !== h) continue;
    items.push({ kind: "auto", key: `auto:${act.kind}:${act.preset}`, auto: act, label: `${act.kind} ${act.preset}`, gpu: true });
  }

  // 6. Active two-box GPU lending (RPC worker)
  const lent = (state.data?.pairs || []).find(p => p.worker === h && p.state === "running");
  if (lent) {
    items.push({ kind: "rpc", key: "rpc:" + lent.preset, pair: lent, label: `GPU RPC → ${lent.main} (${lent.preset})`, gpu: true });
  }

  return items;
}

lab.liveRunsFor = liveRunsFor;
lab.activeJobsFor = activeJobsFor;
lab.runFor = runFor;
lab.serverFor = serverFor;

function hostPill(host) {
  if (!host.online) return ["offline", "Offline"];
  const active = activeJobsFor(host);
  if (active.length >= 2) {
    return ["multi", PT(`${active.length} active jobs`, `${active.length} jobs running`)];
  }
  if (active.length === 1) {
    const only = active[0];
    if (only.kind === "run") {
      if (only.run.synthetic && only.run.comfyui?.up) return ["bench", PT("ComfyUI active", "ComfyUI working")];
      if (only.run.synthetic) return ["bench", PT("Host GPU job", "GPU busy")];
      return ["bench", PT("Running a benchmark", "Running coding test")];
    }
    if (only.kind === "op" || only.kind === "auto") return ["loading", PT("Loading", "Loading AI…")];
    return ["bench", PT("Active job", "Working")];
  }
  const lock = liveHost(host.host)?.gpu_lock || host.gpu_lock;
  if (lock?.held && lock.owner === "runner") return ["bench", PT("Running a benchmark", "Running coding test")];
  if (host.models.some(m => m.state === "loading")) return ["loading", PT("Loading", "Loading AI…")];
  if (host.models.some(m => m.state === "running") || (lab.activeEnginesForHost?.(host) || []).length) return ["serving", PT("Serving", "Model ready")];
  return ["idle", PT("Idle", "Ready")];
}

function hostActivity(host) {
  if (!host.online) return ["bad", "Offline", null];
  const activeJobs = activeJobsFor(host);
  if (activeJobs.length >= 2) {
    const summary = activeJobs.slice(0, 3).map(j => j.label).join("  +  ") + (activeJobs.length > 3 ? ` +${activeJobs.length - 3} more` : "");
    return ["busy", `${activeJobs.length} concurrent jobs · ${summary}`, "spin"];
  }
  const run = runFor(host.host);
  if (run && run.status === "live") {
    if (run.synthetic && run.comfyui?.up) {
      const c = run.comfyui;
      const q = `${c.running || 0} running` + (c.pending ? `, ${c.pending} queued` : "");
      return ["busy", PT(`ComfyUI (${c.tree || "default"}) · ${q}`, `ComfyUI running (${c.tree || "default"}) · ${q}`), "spin"];
    }
    if (run.synthetic) {
      return ["busy", PT(`Host GPU job · ${run.title || run.harness}`, `GPU busy · ${run.title || run.harness}`), "spin"];
    }
    return ["busy", PT(`Benchmark: ${run.harness} with ${run.preset || run.model}`, `Coding test running · ${run.preset || run.model} (${run.harness})`), "spin"];
  }
  const activeEngs = lab.activeEnginesForHost?.(host) || [];
  const lock = liveHost(host.host)?.gpu_lock || host.gpu_lock;
  if (lock?.held) return ["busy", PT(`GPU lock held by ${lock.owner || "another job"}`, `AI chip busy (${lock.owner || "another job"})`), "spin"];
  if (live.data?.captures?.[host.host]) return ["busy", PT("Capturing a longer reply", "Recording timed AI reply…"), "spin"];
  if (state.smoking.has(host.host)) return ["busy", PT("Running prompt…", "Asking AI model…"), "spin"];
  const lent = (state.data.pairs || []).find(p => p.worker === host.host && p.state === "running");
  if (lent) return ["busy", PT(`Lending its GPU to ${lent.main} for ${lent.preset} (Thunderbolt)`, `Sharing AI memory with ${lent.main} over cable for ${lent.preset}`), "spin"];
  const active = ((state.data.auto || {}).active || []).find(item => item.host === host.host);
  if (active && active.kind === "record") return ["busy", PT(`Recording ${active.preset}`, `Checking ${active.preset}`), "spin"];
  if (active && active.kind === "load") return ["busy", `Loading ${active.preset}…`, "spin"];
  if (active && active.kind === "unload") return ["busy", `Unloading ${active.preset}…`, "spin"];
  const jobs = Object.entries(state.data.jobs).filter(([key, job]) => key.startsWith(host.host + "/") && job.state === "working");
  if (jobs.length || host.models.some(m => m.state === "loading")) return ["busy", PT("Loading a model…", "Loading an AI model…"), "spin"];
  const running = host.models.filter(m => m.state === "running");
  if (running.length) {
    return ["ready", PT(`Inference ready · ${running.map(m => m.preset).join(", ")}`, `Ready to answer · ${running.map(m => m.preset).join(", ")}`), "check"];
  }
  if (activeEngs.length) {
    return ["ready", PT(`Serving · ${activeEngs.map(a => a.model).join(", ")}`, `Model ready · ${activeEngs.map(a => a.model).join(", ")}`), "check"];
  }
  return ["idle", PT("No models loaded", "Ready — load an AI model to start"), null];
}

const M5_LED_MODES = [
  { id: "telemetry", label: "Telemetry", desc: "Animated RGB reacts live to GPU load, power (PPT) & temp" },
  { id: "rainbow", label: "Rainbow", desc: "Classic full-spectrum BOSGAME M5 RGB flow" },
  { id: "wave", label: "Wave", desc: "Cyber-cyan & violet scanning light wave" },
  { id: "breathe", label: "Breathe", desc: "Smooth ambient breathing front glow" },
  { id: "off", label: "Off", desc: "Front RGB strip off (power button LED stays live)" },
];
const M5_VENT_COLS = [
  { x: 274.2, w: 4.1, segs: [[92.5, 123.5], [127.5, 177.5], [181.5, 186.5], [190.5, 291.5], [295.5, 300.5], [304.5, 354.5], [358.5, 390.5]] },
  { x: 280.4, w: 4.3, segs: [[93.5, 132.5], [136.5, 170.5], [173.5, 178.5], [182.5, 195.5], [199.5, 283.5], [287.5, 300.5], [304.5, 309.5], [312.5, 346.5], [350.5, 390.5]] },
  { x: 286.4, w: 4.3, segs: [[93.5, 141.5], [145.5, 162.5], [166.5, 170.5], [174.5, 203.5], [207.5, 275.5], [279.5, 308.5], [312.5, 317.5], [321.5, 338.5], [342.5, 390.5]] },
  { x: 292.4, w: 4.4, segs: [[94.5, 154.5], [158.5, 212.5], [216.5, 267.5], [271.5, 325.5], [329.5, 390.5]] },
];
const M5_PALETTES = {
  idle: ["#a855f7", "#3b82f6", "#06b6d4", "#34d399", "#3b82f6"],
  serve: ["#c084fc", "#38bdf8", "#2dd4bf", "#60a5fa", "#818cf8"],
  perf: ["#f43f5e", "#fb923c", "#facc15", "#22d3ee", "#d946ef"],
  hot: ["#ef4444", "#f97316", "#fbbf24", "#dc2626", "#fb923c"],
  rainbow: ["#ff2a85", "#ff8c00", "#ffd700", "#00e676", "#00d4ff", "#536dfe", "#d500f9"],
  wave: ["#07121c", "#0e2942", "#22d3ee", "#a855f7", "#0e2942", "#07121c"],
  breathe: ["#a855f7", "#3b82f6", "#22d3ee", "#34d399"],
};

function getM5LedMode(hostName) {
  try {
    const saved = localStorage.getItem("bench-m5-led-mode:" + hostName);
    if (M5_LED_MODES.some(m => m.id === saved)) return saved;
  } catch { /* ignore storage errors */ }
  return "telemetry";
}

function setM5LedMode(hostName, modeId) {
  try { localStorage.setItem("bench-m5-led-mode:" + hostName, modeId); } catch { /* ignore */ }
}

function cycleM5LedMode(card, hostName) {
  const cur = getM5LedMode(hostName);
  const idx = M5_LED_MODES.findIndex(m => m.id === cur);
  const next = M5_LED_MODES[(idx + 1) % M5_LED_MODES.length];
  setM5LedMode(hostName, next.id);
  const hostObj = state.data?.hosts?.find(h => h.host === hostName);
  if (hostObj) paintFrontLeds(card, hostObj);
  const sun = card.querySelector(".m5-sun-hotspot");
  if (sun) {
    sun.classList.remove("pressed");
    void sun.offsetWidth;
    sun.classList.add("pressed");
  }
}

function m5SvgEl(tag, attrs) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, String(v));
  return el;
}

function m5CaseLedSvg(hostName) {
  const uid = String(hostName || "m5").replace(/[^a-zA-Z0-9_-]/g, "_");
  const svg = m5SvgEl("svg", {
    class: "m5-led-svg",
    viewBox: "0 0 353 520",
    preserveAspectRatio: "none",
    "aria-hidden": "true",
  });
  const defs = m5SvgEl("defs");

  // Soft outer RGB bloom filter + power button glow filter
  const bloomFilter = m5SvgEl("filter", { id: `m5-bloom-${uid}`, x: "-120%", y: "-20%", width: "340%", height: "140%" });
  bloomFilter.append(m5SvgEl("feGaussianBlur", { stdDeviation: "3.4" }));
  defs.append(bloomFilter);

  const pwrFilter = m5SvgEl("filter", { id: `m5-pwrglow-${uid}`, x: "-150%", y: "-150%", width: "400%", height: "400%" });
  pwrFilter.append(m5SvgEl("feGaussianBlur", { stdDeviation: "4.2" }));
  defs.append(pwrFilter);

  // Seamless 2-period vertical gradients (height=600, animates -300 user units seamlessly)
  for (const [key, colors] of Object.entries(M5_PALETTES)) {
    const grad = m5SvgEl("linearGradient", { id: `m5-grad-${key}-${uid}`, x1: "0", y1: "0", x2: "0", y2: "1" });
    const n = colors.length;
    for (let rep = 0; rep < 2; rep++) {
      for (let i = 0; i < n; i++) {
        const pct = (rep * 50) + (i / n) * 50;
        grad.append(m5SvgEl("stop", { offset: `${pct.toFixed(2)}%`, "stop-color": colors[i] }));
      }
    }
    grad.append(m5SvgEl("stop", { offset: "100%", "stop-color": colors[0] }));
    defs.append(grad);
  }

  // Exact per-column diamond-segmented vent clip paths matching bosgame-m5.png
  M5_VENT_COLS.forEach((col, ci) => {
    const cp = m5SvgEl("clipPath", { id: `m5-col-${ci}-${uid}` });
    for (const [y0, y1] of col.segs) {
      cp.append(m5SvgEl("rect", { x: col.x, y: y0, width: col.w, height: Math.max(2, y1 - y0), rx: 1.0 }));
    }
    defs.append(cp);
  });
  svg.append(defs);

  // 4 individually clipped & phase-staggered vertical ARGB vent columns (crisp core)
  const grilleGroup = m5SvgEl("g", { class: "m5-vent-grille" });
  // Subtle glow emitted only from the actual vent slots (no hard rectangular haze box!)
  const bloomGroup = m5SvgEl("g", { class: "m5-bloom-wrap", filter: `url(#m5-bloom-${uid})` });

  M5_VENT_COLS.forEach((col, ci) => {
    const g = m5SvgEl("g", { "clip-path": `url(#m5-col-${ci}-${uid})` });
    // Dark backplate completely masks the static RGB baked into bosgame-m5.png
    g.append(m5SvgEl("rect", { x: col.x - 1, y: 90, width: col.w + 2, height: 304, fill: "#070a0f" }));
    g.append(m5SvgEl("rect", {
      class: `m5-led-band m5-c${ci}`,
      x: col.x - 1, y: 90, width: col.w + 2, height: 600,
      fill: `url(#m5-grad-idle-${uid})`,
    }));
    grilleGroup.append(g);

    const bg = m5SvgEl("g", { "clip-path": `url(#m5-col-${ci}-${uid})` });
    bg.append(m5SvgEl("rect", {
      class: `m5-led-band m5-bloom-band m5-c${ci}`,
      x: col.x - 1, y: 90, width: col.w + 2, height: 600,
      fill: `url(#m5-grad-idle-${uid})`,
    }));
    bloomGroup.append(bg);
  });
  svg.append(grilleGroup);
  svg.append(bloomGroup);

  // Front circular/elliptical power & mode button LED right on the case bezel
  const pwrGroup = m5SvgEl("g", { class: "m5-case-pwr idle" });
  pwrGroup.append(m5SvgEl("ellipse", {
    class: "m5-pwr-halo", cx: 307.5, cy: 104, rx: 10.5, ry: 13.5,
    filter: `url(#m5-pwrglow-${uid})`,
  }));
  pwrGroup.append(m5SvgEl("ellipse", { class: "m5-pwr-mask", cx: 307.5, cy: 104, rx: 8.1, ry: 10.4 }));
  pwrGroup.append(m5SvgEl("ellipse", { class: "m5-pwr-outer", cx: 307.5, cy: 104, rx: 7.1, ry: 9.2 }));
  pwrGroup.append(m5SvgEl("ellipse", { class: "m5-pwr-inner", cx: 307.5, cy: 104, rx: 3.9, ry: 5.2 }));
  svg.append(pwrGroup);

  svg.dataset.uid = uid;
  return svg;
}

function machineCard(host, index) {
  const osBadge = node("span", {
    className: "os-badge",
    title: "Omarchy Linux (Arch + Hyprland)",
  },
    node("img", { className: "os-icon", src: "/assets/omarchy-icon.png", alt: "Omarchy" }),
    node("img", { className: "os-wordmark", src: "/assets/omarchy-logo.svg", alt: "Omarchy" }),
    node("span", { className: "os-ver", textContent: "" }));

  let cardRef = null;
  const sunBtn = node("button", {
    type: "button",
    className: "m5-sun-hotspot",
    ariaLabel: `Cycle front case LED animation on ${host.host}`,
    title: "Click to cycle physical case front LEDs (Telemetry → Rainbow → Wave → Breathe → Off). Simulated on dashboard — M5 front RGB has no Linux hardware sensor.",
    onclick: () => cardRef && cycleM5LedMode(cardRef, host.host),
  });
  const modePill = node("button", {
    type: "button",
    className: "m5-led-pill",
    title: "Click here or the sun icon on the M5 case to cycle front RGB animation (simulated — BOSGAME M5 front RGB has no Linux sysfs/HID sensor)",
    onclick: () => cardRef && cycleM5LedMode(cardRef, host.host),
  },
    node("i", { className: "m5-led-pill-dot" }),
    node("span", { className: "m5-led-pill-txt", textContent: "☀ Telemetry" }));

  const photoWrap = node("div", { className: "m5-photo-wrap mode-telemetry state-idle" },
    node("img", { className: "m5-photo", src: "/assets/bosgame-m5.png", alt: `BOSGAME M5 mini PC (${host.host}), manufacturer product photo` }),
    m5CaseLedSvg(host.host),
    sunBtn);

  const card = node("article", { className: "machine", style: `--accent:${ACCENTS[index % ACCENTS.length]}` },
    node("header", {},
      node("h3", {},
        "BOSGAME M5 ",
        node("small", { textContent: "· " + host.host }),
        osBadge),
      node("span", { className: "mhead" },
        node("button", { type: "button", className: "work-mode", onclick: () => openWorkMode(host.host) }),
        node("span", { className: "mpill" }),
        node("span", { className: "online" }, node("i", { className: "dot" }), node("b", { className: "online-word" })))),
    node("div", { className: "m5-chassis" },
      photoWrap,
      modePill),
    node("div", { className: "gauges" },
      ...ledRow("cpu", "CPU", "cpu"),
      ...ledRow("mem", "Memory", "mem"),
      ...ledRow("gpu", "GPU (GTT)", "gpu"),
      ...ledRow("power", "Power (PPT)", "power"),
      ...ledRow("temp", "Edge", "temp"),
      ...ledRow("disk", "HD free", "disk")),
    node("div", { className: "vitals" }),
    node("div", { className: "mstatus" }),
    node("div", { className: "webuis-bar", hidden: true }),
    node("div", { className: "desktop-bar" }),
    node("div", { className: "desktop-preview", hidden: true }),
    node("div", { className: "job", ariaLive: "polite" }));
  cardRef = card;
  card.dataset.host = host.host;
  return card;
}

function paintFrontLeds(card, host) {
  const wrap = card.querySelector(".m5-photo-wrap");
  if (!wrap) return;
  const view = liveHost(host.host);
  const p = view?.online ? view.latest : null;
  const os = view?.os;
  const verEl = card.querySelector(".os-ver");
  if (verEl && os?.version) {
    const txt = os.version;
    if (verEl.textContent !== txt) verEl.textContent = txt;
    const badge = card.querySelector(".os-badge");
    if (badge) badge.title = `${os.name || "Omarchy"} ${os.version} (Hyprland)`;
  }

  const online = !!host.online;
  const ppt = p?.ppt ?? host.ppt_w ?? 0;
  const edge = p?.edge ?? host.edge_c ?? 0;
  const activeJobs = activeJobsFor(host);
  const busySrv = (view?.servers || []).some(s => (s.busy_slots || 0) > 0);
  const comfyBusy = (view?.comfyui?.running || 0) > 0;
  const hasLoaded = (host.models || []).some(m => m.state === "running") || (lab.activeEnginesForHost?.(host) || []).length > 0 || !!view?.comfyui?.up;
  const activeLoad = busySrv || comfyBusy || activeJobs.some(j => j.gpu) || ppt >= 45;

  let powerState = "off";
  if (online) {
    if (edge >= 82) powerState = "hot";
    else if (activeLoad) powerState = "perf";
    else if (hasLoaded) powerState = "serve";
    else powerState = "idle";
  }

  const mode = getM5LedMode(host.host);
  const modeMeta = M5_LED_MODES.find(m => m.id === mode) || M5_LED_MODES[0];
  const rgbOn = online && mode !== "off";

  // Pick SVG gradient palette & flow speed
  let palette = "idle";
  let durSec = 4.4;
  let glowAlpha = 0.45;
  if (mode === "telemetry") {
    palette = powerState === "off" ? "idle" : powerState;
    const loadNorm = Math.max(0, Math.min(1, ppt / POWER_FULL_W));
    durSec = powerState === "hot" ? 1.35 : activeLoad ? Math.max(1.5, 2.6 - loadNorm * 1.1) : hasLoaded ? 3.4 : 4.6;
    glowAlpha = powerState === "hot" ? 0.85 : activeLoad ? 0.72 : hasLoaded ? 0.58 : 0.46;
  } else if (mode === "rainbow") {
    palette = "rainbow";
    durSec = 3.2;
    glowAlpha = 0.65;
  } else if (mode === "wave") {
    palette = "wave";
    durSec = 2.6;
    glowAlpha = 0.68;
  } else if (mode === "breathe") {
    palette = powerState === "perf" ? "perf" : powerState === "hot" ? "hot" : "breathe";
    durSec = 4.0;
    glowAlpha = 0.62;
  }

  wrap.className = `m5-photo-wrap mode-${rgbOn ? mode : "off"} state-${powerState}`;
  wrap.style.setProperty("--m5-dur", `${durSec.toFixed(2)}s`);
  wrap.style.setProperty("--m5-glow", glowAlpha.toFixed(2));

  const svg = wrap.querySelector(".m5-led-svg");
  if (svg) {
    const uid = svg.dataset.uid;
    const gradUrl = `url(#m5-grad-${palette}-${uid})`;
    if (svg.dataset.palette !== palette) {
      svg.dataset.palette = palette;
      svg.querySelectorAll(".m5-led-band").forEach(r => r.setAttribute("fill", gradUrl));
    }
    const pwr = svg.querySelector(".m5-case-pwr");
    if (pwr) pwr.setAttribute("class", `m5-case-pwr ${powerState}`);
  }

  const pill = card.querySelector(".m5-led-pill");
  if (pill) {
    pill.className = `m5-led-pill state-${powerState} mode-${rgbOn ? mode : "off"}`;
    const txt = pill.querySelector(".m5-led-pill-txt");
    const label = !online ? "☀ Offline" : `☀ ${modeMeta.label}`;
    if (txt && txt.textContent !== label) txt.textContent = label;
    pill.title = `${modeMeta.label}: ${modeMeta.desc}. Click here or the sun icon on the case to switch modes (simulated — M5 front RGB has no Linux hardware sensor).`;
  }
}

// Work mode: "bench" (benchmarks may run here) or "regular" (Ian is coding on the box; runs, smoke tests and the recorder
// stay off it). The switch is scripts/machine-mode.py behind POST /host/<h>/mode: a preview first, then a confirm.
const WORK_MODES = {
  bench: { label: "Benchmarks", cls: "wm-bench", tip: "Marked for benchmarks: scored runs and the recorder may use this computer." },
  regular: { label: "Local coding", cls: "wm-regular", tip: "Marked for local coding: benchmarks, smoke tests and the recorder leave it alone; loads and unloads ask first." },
  "": { label: "Mode not set", cls: "wm-unset", tip: "No mark yet: treated like benchmarks." },
};

function paintWorkMode(card, host) {
  const btn = card.querySelector(".work-mode");
  if (!btn) return;
  const meta = WORK_MODES[host.mode || ""] || WORK_MODES[""];
  btn.textContent = meta.label;
  btn.className = "work-mode " + meta.cls;
  btn.dataset.mode = host.mode || "";
  const watchOnly = lab.isWatchOnly?.();
  btn.disabled = !host.online || !!watchOnly;
  btn.title = watchOnly ? "Disabled in --watch-only mode" : meta.tip + " Click to switch.";
}

const WORK_CHOICES = [
  { id: "bench", body: { mode: "bench" }, title: "Benchmarks", tag: "No interruption", tagCls: "wm-tag-calm",
    desc: () => "Runs automated benchmark suites. Stops nothing." },
  { id: "keep", body: { mode: "regular", free_gpu: false }, title: "Local coding — keep loaded model", tag: "",
    desc: models => `Pauses benchmark sandboxes while keeping ${models.length ? models.join(", ") : "the loaded model"} loaded in GPU memory.` },
  { id: "free", body: { mode: "regular", free_gpu: true }, title: "Local coding — free GPU", tag: "Unloads GPU", tagCls: "wm-tag-warn",
    desc: (_m, host) => `Stops sandboxes and unloads all models to reclaim the full ${Math.round(host?.gtt_total_gib || 120)} GB of GPU memory.` },
];

function hostRecord(hostName) {
  return (lab.state?.data?.hosts || []).find(h => h.host === hostName) || null;
}

function loadedModels(host) {
  return (host?.models || []).filter(m => m.state === "running" || m.state === "loading").map(m => m.preset);
}

function keepText(item, host) {
  if (item.kind === "llama") {
    const m = (host?.models || []).find(x => x.port === item.port);
    return `${m ? m.preset : "llama-server"} (:${item.port})`;
  }
  if (item.kind === "container") {
    const m = (host?.models || []).find(x => x.port && item.name.endsWith("-" + x.port));
    return m ? `${m.preset} (${item.name})` : item.name;
  }
  if (item.kind === "comfy") return "ComfyUI (:8188)";
  if (item.kind === "strixfold") return "StrixFold";
  if (item.kind === "download") return "the weights download";
  return String(item.kind);
}

// machine-mode's action text ("stop llama-server-18083") with the model it is serving, as the keep list shows it.
function stopText(line, host) {
  const text = String(line).replace(/^stop /, "");
  const port = (text.match(/^llama-server-(\d+)$/) || text.match(/127\.0\.0\.1:(\d+)$/) || [])[1];
  const m = port ? (host?.models || []).find(x => String(x.port) === port) : null;
  return m ? `${m.preset} (:${port})` : text;
}

function openWorkMode(hostName) {
  document.querySelector(".wm-backdrop")?.remove();
  const host = hostRecord(hostName);
  const current = host?.mode || "";
  const models = loadedModels(host);
  const previews = {};
  let selected = current === "regular" ? "free" : "keep";
  let seq = 0;

  const close = () => { backdrop.remove(); document.removeEventListener("keydown", onKey); };
  const onKey = e => {
    if (e.key === "Escape") close();
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const ids = WORK_CHOICES.map(c => c.id);
      choose(ids[(ids.indexOf(selected) + (e.key === "ArrowDown" ? 1 : ids.length - 1)) % ids.length]);
    }
  };
  const sub = current === "regular" ? "Currently: local coding"
    : current === "bench" ? "Currently: benchmarks" : "Currently using default behaviour (benchmarks)";

  const cards = WORK_CHOICES.map(choice => {
    const card = node("button", { type: "button", className: "wm-choice", onclick: () => choose(choice.id) },
      node("span", { className: "wm-radio" }),
      node("span", { className: "wm-choice-body" },
        node("span", { className: "wm-choice-head" },
          node("strong", { textContent: choice.title }),
          choice.tag ? node("span", { className: "wm-tag " + (choice.tagCls || ""), textContent: choice.tag }) : null),
        node("span", { className: "wm-choice-desc", textContent: choice.desc(models, host) })));
    card.dataset.id = choice.id;
    card.setAttribute("role", "radio");
    card.querySelector(".wm-radio").setAttribute("aria-hidden", "true");
    return card;
  });
  const impact = node("div", { className: "wm-impact" });
  impact.setAttribute("aria-live", "polite");
  const go = node("button", { type: "button", className: "wm-go", onclick: () => confirmChoice() });
  const panel = node("div", { className: "wm-panel" },
    node("header", { className: "wm-head" },
      node("div", {},
        node("h2", { className: "wm-title", textContent: `Machine Mode · ${hostName}` }),
        node("p", { className: "wm-sub", textContent: sub })),
      node("button", { type: "button", className: "wm-close", title: "Close", textContent: "✕", onclick: close })),
    node("div", { className: "wm-choices", role: "radiogroup" }, ...cards),
    impact,
    node("footer", { className: "wm-foot" },
      node("button", { type: "button", className: "wm-cancel", textContent: "Cancel", onclick: close }), go));
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-modal", "true");
  panel.setAttribute("aria-label", `Machine mode for ${hostName}`);
  const backdrop = node("div", { className: "wm-backdrop", onclick: e => { if (e.target === backdrop) close(); } }, panel);
  document.body.append(backdrop);
  document.addEventListener("keydown", onKey);

  function paintImpact() {
    const choice = WORK_CHOICES.find(c => c.id === selected);
    // Already there: benchmarks when marked bench, or "keep model" when marked for coding (free GPU stays available).
    const same = (selected === "bench" && current === "bench") || (selected === "keep" && current === "regular");
    go.textContent = choice.id === "bench" ? "Switch to Benchmarks" : choice.id === "free" ? "Free GPU & switch" : "Switch to Local Coding";
    go.classList.toggle("wm-go-warn", choice.id === "free");
    const pv = previews[selected];
    impact.replaceChildren();
    impact.className = "wm-impact";
    if (same) {
      impact.classList.add("wm-impact-calm");
      impact.append(node("div", { textContent: `${hostName} is already in this mode.` }));
      go.disabled = true;
      return;
    }
    if (!pv) {
      impact.append(node("div", { className: "wm-wait", textContent: "Checking what this would change…" }));
      go.disabled = true;
      return;
    }
    if (pv.error) {
      impact.classList.add("wm-impact-err");
      impact.append(node("div", { textContent: pv.error }));
      go.disabled = true;
      return;
    }
    const stops = pv.stops || [];
    const keeps = (pv.keeps || []).map(k => keepText(k, host));
    impact.classList.add(stops.length ? "wm-impact-warn" : "wm-impact-calm");
    impact.append(node("div", { className: "wm-impact-line" },
      node("span", { className: "wm-impact-icon", textContent: stops.length ? "⚠" : "✓" }),
      node("span", { textContent: stops.length ? `Will stop: ${stops.map(x => stopText(x, host)).join("; ")}` : "Stops nothing." })));
    if (keeps.length && choice.id !== "bench") {
      impact.append(node("div", { className: "wm-impact-line wm-keep" },
        node("span", { className: "wm-impact-icon", textContent: "" }),
        node("span", { textContent: `Will keep running: ${keeps.join(", ")}` })));
    }
    go.disabled = !!watchOnlyNow();
  }

  function watchOnlyNow() { return lab.isWatchOnly?.(); }

  async function choose(id) {
    selected = id;
    cards.forEach(c => { const on = c.dataset.id === id; c.classList.toggle("on", on); c.setAttribute("aria-checked", on ? "true" : "false"); });
    paintImpact();
    if (previews[id]) return;
    const mine = ++seq;
    try {
      previews[id] = await lab.post(`/host/${encodeURIComponent(hostName)}/mode`, WORK_CHOICES.find(c => c.id === id).body);
    } catch (e) {
      previews[id] = { error: e.message };
    }
    if (mine === seq || selected === id) paintImpact();
  }

  async function confirmChoice() {
    const choice = WORK_CHOICES.find(c => c.id === selected);
    const pv = previews[selected];
    if (!pv || pv.error) return;
    go.disabled = true;
    go.textContent = "Switching…";
    try {
      const done = await lab.post(`/host/${encodeURIComponent(hostName)}/mode`, { ...choice.body, confirm: true, plan: pv.plan || [] });
      close();
      lab.toast?.(`${hostName}: ${WORK_MODES[done.mode]?.label || done.mode}` + (done.stopped?.length ? ` · stopped ${done.stopped.length}` : ""));
    } catch (e) {
      previews[selected] = { error: e.message };
      paintImpact();
    }
    if (typeof refresh === "function") refresh(); else lab.start?.();
  }

  choose(selected);
  (cards.find(c => c.dataset.id === selected) || cards[0]).focus();
}

function paintMachine(card, host) {
  const online = card.querySelector(".online");
  online.classList.toggle("off", !host.online);
  online.querySelector(".dot").className = "dot " + (host.online ? "on" : "off");
  online.querySelector(".online-word").textContent = host.online ? "Online" : "Offline";
  card.querySelector(".gauges").hidden = !host.online;
  const vitals = card.querySelector(".vitals");
  if (!host.online) vitals.textContent = host.error || "Offline";
  else paintMeters(card, liveVitals(host) || host);
  paintFrontLeds(card, host);
  paintWorkMode(card, host);
  paintStatus(card, host);
  paintWebUis(card, host);
  paintDesktop(card, host);
  paintJob(card, host);
}

async function openHostWebUi(hostName, port, label) {
  if (lab.state.layoutMode === "tabs") lab.setView?.("machines");
  const machines = document.getElementById("machines");
  machines?.classList.remove("overview-details-closed");
  const detailsToggle = document.getElementById("overview-details-toggle");
  if (detailsToggle) {
    detailsToggle.setAttribute("aria-expanded", "true");
    detailsToggle.textContent = "Hide machine details";
  }
  const card = document.querySelector(`.machine[data-host="${CSS.escape(hostName)}"]`);
  if (!card) return;
  const hostObj = state.data?.hosts?.find(h => h.host === hostName);
  const prevBox = card.querySelector(".desktop-preview");
  const st = desktopPreview[hostName] || (desktopPreview[hostName] = { open: false, minimized: false, control: false, expanded: false, timer: null });
  st.open = true;
  st.minimized = false;
  st.control = !lab.isWatchOnly?.();
  st.expanded = true;
  if (prevBox) {
    prevBox.hidden = false;
    if (!prevBox.querySelector(".desktop-img")) {
      const dummyBtn = node("button", { type: "button", textContent: "60fps App" });
      buildDesktopPreview(card, hostName, prevBox, dummyBtn);
    } else {
      prevBox._syncState?.();
    }
    attachDesktopStream(card, hostName);
  }
  const bar = card.querySelector(".desktop-bar");
  if (bar) bar.dataset.sig = "";
  if (hostObj) paintDesktop(card, hostObj);
  if (!lab.isWatchOnly?.()) {
    const opened = await sendDesktopInput(card, hostName, { action: "open_url", port });
    if (opened) {
      const locked = liveHost(hostName)?.desktop?.locked;
      lab.toast?.(locked
        ? `${hostName} is locked. Unlock its desktop, then use the ${label || "Web UI"} button in the desktop controls if needed.`
        : `Opening ${label || "Web UI"} on ${hostName}'s desktop.`, locked ? "warn" : "ok", locked ? 7000 : 3400);
    }
  }
  prevBox?.querySelector(".desktop-stage")?.focus({ preventScroll: true });
}

function paintWebUis(card, host) {
  const bar = card.querySelector(".webuis-bar");
  if (!bar) return;
  const uis = host.online ? (liveHost(host.host)?.web_uis || []) : [];
  const watchOnly = !!lab.isWatchOnly?.();
  const sig = JSON.stringify([uis, watchOnly]);
  if (bar.dataset.sig === sig) return;
  bar.dataset.sig = sig;
  if (!uis.length) {
    bar.hidden = true;
    bar.replaceChildren();
    return;
  }
  bar.hidden = false;
  const chips = uis.map(ui => {
    const openBtn = node("button", {
      type: "button",
      className: "mini test-btn webui-open-btn",
      disabled: watchOnly,
      title: watchOnly
        ? "Disabled in --watch-only mode"
        : `Open ${ui.url} inside ${host.host}'s interactive Omarchy desktop`,
      textContent: `🌐 ${ui.name} · :${ui.port}`,
      onclick: () => openHostWebUi(host.host, ui.port, ui.name),
    });
    const fwdCmd = `ssh -N -L 127.0.0.1:${ui.port}:127.0.0.1:${ui.port} ${host.host}`;
    const copyFwd = node("button", {
      type: "button",
      className: "mini ghost webui-fwd-btn",
      title: `Copy optional SSH forward command to open ${ui.url} in a local Mac browser tab (the lab itself never opens tunnels)`,
      textContent: "Mac tab cmd",
      onclick: () => lab.copyText?.(fwdCmd, copyFwd, "Copied SSH cmd"),
    });
    return node("span", { className: "webui-pill" }, openBtn, copyFwd);
  });
  bar.replaceChildren(
    node("span", { className: "desktop-grp-label", textContent: "Web UIs" }),
    node("div", { className: "webui-list" }, ...chips));
}

function stopDesktopPreview(hostName, card) {
  const st = desktopPreview[hostName];
  if (st) {
    st.open = false;
    st.minimized = false;
    st.control = false;
    st.expanded = false;
    clearTimeout(st.timer);
    clearTimeout(st.waitTimer);
    st.timer = null;
  }
  const el = card || document.querySelector(`.machine[data-host="${CSS.escape(hostName)}"]`);
  if (document.fullscreenElement && el?.contains(document.fullscreenElement)) {
    document.exitFullscreen?.().catch(() => {});
  }
  const img = el?.querySelector(".desktop-img");
  if (img) {
    img.removeAttribute("src");
    img.classList.add("empty");
  }
}

function attachDesktopStream(card, hostName) {
  const st = desktopPreview[hostName];
  if (!st || !st.open || st.minimized || document.hidden) return;
  const box = card.querySelector(".desktop-preview");
  const img = box?.querySelector(".desktop-img");
  const meta = box?.querySelector(".desktop-meta");
  if (!box || box.hidden || !img) return;
  clearTimeout(st.timer);
  clearTimeout(st.waitTimer);
  const fps = st.control ? 30 : 15;
  const quality = st.control ? 65 : 60;
  const url = `/host/${encodeURIComponent(hostName)}/stream.mjpg?fps=${fps}&q=${quality}&t=${Date.now()}`;
  img.onload = () => {
    clearTimeout(st.waitTimer);
    img.classList.remove("empty");
    if (meta) meta.textContent = st.control ? "Live MJPEG · 30 fps" : "Live MJPEG · 15 fps";
  };
  img.onerror = () => {
    clearTimeout(st.waitTimer);
    if (!st.open || st.minimized || document.hidden) return;
    if (meta) meta.textContent = "Stream interrupted (reconnecting…)";
    clearTimeout(st.timer);
    st.timer = setTimeout(() => attachDesktopStream(card, hostName), 2000);
  };
  if (meta) meta.textContent = "Connecting live stream…";
  img.src = url;
  st.waitTimer = setTimeout(() => {
    if (st.open && !st.minimized && !document.hidden && meta) {
      meta.textContent = "Waiting for stream · use Reconnect if the screen stays blank";
    }
  }, 8000);
}

function detachDesktopStream(card, hostName) {
  const st = desktopPreview[hostName];
  if (st) {
    clearTimeout(st.timer);
    clearTimeout(st.waitTimer);
    st.timer = null;
  }
  const img = card?.querySelector(".desktop-img");
  if (img) {
    img.onload = null;
    img.onerror = null;
    img.removeAttribute("src");
  }
}

const moveQueues = {}; // host -> { inflight: bool, pending: {x,y}|null }

function sendDesktopMove(hostName, x, y) {
  if (lab.isWatchOnly?.()) return;
  const q = moveQueues[hostName] || (moveQueues[hostName] = { inflight: false, pending: null });
  q.pending = { x, y };
  if (q.inflight) return;
  const pump = async () => {
    const next = q.pending;
    if (!next) { q.inflight = false; return; }
    q.pending = null;
    q.inflight = true;
    try {
      await lab.post(`/host/${encodeURIComponent(hostName)}/input`, { action: "move", x: next.x, y: next.y });
    } catch { /* ignore transient hover move errors */ }
    if (q.pending) pump();
    else q.inflight = false;
  };
  pump();
}

async function sendDesktopInput(card, hostName, payload) {
  if (lab.isWatchOnly?.()) return false;
  const desk = liveHost(hostName)?.desktop;
  const body = (desk?.dpms_off && payload.action !== "wake" && payload.action !== "move")
    ? { ...payload, wake: true }
    : payload;
  try {
    await lab.post(`/host/${encodeURIComponent(hostName)}/input`, body);
    return true;
  } catch (err) {
    lab.toast?.(`Desktop input failed: ${err.message}`, "error", 3200);
    return false;
  }
}

const KEY_TO_XKB = {
  Enter: "Return", Backspace: "BackSpace", Tab: "Tab", Escape: "Escape", Delete: "Delete",
  ArrowLeft: "Left", ArrowRight: "Right", ArrowUp: "Up", ArrowDown: "Down",
  Home: "Home", End: "End", PageUp: "Page_Up", PageDown: "Page_Down", " ": "space",
};

function renderedImageBox(img) {
  const rect = img.getBoundingClientRect();
  if (!rect.width || !rect.height) return null;
  const nw = img.naturalWidth || 0;
  const nh = img.naturalHeight || 0;
  if (!nw || !nh) return { left: rect.left, top: rect.top, width: rect.width, height: rect.height };
  const imgRatio = nw / nh;
  const boxRatio = rect.width / rect.height;
  let width = rect.width, height = rect.height, ox = 0, oy = 0;
  if (imgRatio > boxRatio) {
    height = rect.width / imgRatio;
    oy = (rect.height - height) / 2;
  } else {
    width = rect.height * imgRatio;
    ox = (rect.width - width) / 2;
  }
  return { left: rect.left + ox, top: rect.top + oy, width, height };
}

function spawnClickRipple(stage, img, rx, ry) {
  const box = renderedImageBox(img);
  const sRect = stage.getBoundingClientRect();
  if (!box) return;
  const dot = node("i", { className: "desktop-ripple" });
  dot.style.left = `${(box.left - sRect.left + rx * box.width).toFixed(1)}px`;
  dot.style.top = `${(box.top - sRect.top + ry * box.height).toFixed(1)}px`;
  stage.append(dot);
  setTimeout(() => dot.remove(), 420);
}

function buildDesktopPreview(card, hostName, prevBox, interactBtn) {
  const st = desktopPreview[hostName];
  const watchOnly = !!lab.isWatchOnly?.();
  const titleTag = node("span", { className: "desktop-win-title" },
    node("img", { className: "os-icon-xs", src: "/assets/omarchy-icon.png", alt: "" }),
    `${hostName} · Omarchy`);
  const lockPill = node("span", { className: "desktop-lock-pill", textContent: "🔒 Locked", hidden: true });
  const meta = node("span", { className: "desktop-meta", textContent: "Loading live stream…" });
  const hint = node("span", { className: "desktop-hint", textContent: "" });
  const reconnectBtn = node("button", {
    type: "button", className: "mini ghost", textContent: "Reconnect",
    title: "Reconnect the desktop video stream",
    onclick: () => { detachDesktopStream(card, hostName); attachDesktopStream(card, hostName); },
  });

  const ctrlBtn = node("button", {
    type: "button",
    className: "mini ghost desktop-ctrl-toggle",
    disabled: watchOnly,
    title: watchOnly ? "Disabled in --watch-only mode" : "Enable mouse, scroll, and keyboard control directly inside this window",
    textContent: PT("Control here", "Control in browser"),
    onclick: () => {
      if (st.minimized) {
        st.minimized = false;
      }
      st.control = !st.control;
      syncPreviewState();
      attachDesktopStream(card, hostName);
      if (st.control) stage.focus({ preventScroll: true });
    },
  });

  const minBtn = node("button", {
    type: "button",
    className: "mini ghost desktop-win-btn",
    title: "Minimize screen panel (pauses stream until restored)",
    textContent: "— Minimize",
    onclick: () => {
      if (document.fullscreenElement === prevBox) {
        document.exitFullscreen?.().catch(() => {});
      }
      st.minimized = !st.minimized;
      if (st.minimized) {
        st.expanded = false;
        detachDesktopStream(card, hostName);
      } else {
        attachDesktopStream(card, hostName);
      }
      syncPreviewState();
    },
  });

  const maxBtn = node("button", {
    type: "button",
    className: "mini ghost desktop-win-btn",
    title: "Maximize screen inside the dashboard",
    textContent: "□ Maximize",
    onclick: () => {
      if (st.minimized) {
        st.minimized = false;
        st.expanded = true;
        attachDesktopStream(card, hostName);
      } else {
        st.expanded = !st.expanded;
      }
      syncPreviewState();
      if (st.control) stage.focus({ preventScroll: true });
    },
  });

  const fsBtn = node("button", {
    type: "button",
    className: "mini ghost desktop-win-btn",
    title: "Toggle true browser full screen (Esc to exit)",
    textContent: "⛶ Full",
    onclick: () => {
      if (document.fullscreenElement === prevBox) {
        document.exitFullscreen?.().catch(() => {});
      } else {
        if (st.minimized) {
          st.minimized = false;
          attachDesktopStream(card, hostName);
        }
        prevBox.requestFullscreen?.().catch(() => {
          st.expanded = true;
          syncPreviewState();
        });
      }
    },
  });

  const closeBtn = node("button", {
    type: "button",
    className: "mini ghost desktop-win-btn",
    title: "Close desktop view and stop stream",
    textContent: "×",
    onclick: () => {
      stopDesktopPreview(hostName, card);
      prevBox.hidden = true;
      prevBox.classList.remove("expanded", "minimized", "controlling");
      const bar = card.querySelector(".desktop-bar");
      if (bar) bar.dataset.sig = "";
      const hostObj = state.data?.hosts?.find(h => h.host === hostName);
      if (hostObj) paintDesktop(card, hostObj);
    },
  });

  prevBox.addEventListener("fullscreenchange", () => syncPreviewState());

  const img = node("img", {
    className: "desktop-img empty",
    alt: `Live Omarchy desktop view of ${hostName}`,
    draggable: false,
  });
  const wakeMessage = node("span", { textContent: "The screen is asleep." });
  const wakeButton = node("button", { type: "button", className: "mini test-btn", textContent: "Wake screen", disabled: watchOnly,
    onclick: ev => { ev.stopPropagation(); sendDesktopInput(card, hostName, { action: "wake" }); } });
  const sleepNotice = node("div", { className: "desktop-sleep-notice", hidden: true }, wakeMessage, wakeButton);
  sleepNotice.addEventListener("mousedown", ev => ev.stopPropagation());
  const stage = node("div", {
    className: "desktop-stage",
    tabIndex: 0,
    role: "application",
    ariaLabel: `${hostName} interactive Omarchy desktop canvas`,
  }, img, sleepNotice);

  let downPt = null;
  let lastClickAt = 0;
  let lastClickPt = null;
  const relCoords = ev => {
    const box = renderedImageBox(img);
    if (!box || !box.width || !box.height) return null;
    const x = Math.max(0, Math.min(1, (ev.clientX - box.left) / box.width));
    const y = Math.max(0, Math.min(1, (ev.clientY - box.top) / box.height));
    return { x, y, cx: ev.clientX, cy: ev.clientY };
  };

  stage.addEventListener("contextmenu", ev => {
    if (!st.control) return;
    ev.preventDefault();
  });

  stage.addEventListener("mousedown", ev => {
    if (!st.control) {
      if (!watchOnly && ev.button === 0) {
        st.control = true;
        syncPreviewState();
        attachDesktopStream(card, hostName);
        stage.focus({ preventScroll: true });
      }
      return;
    }
    ev.preventDefault();
    stage.focus({ preventScroll: true });
    const pt = relCoords(ev);
    if (pt) downPt = { ...pt, button: ev.button };
  });

  let lastMoveAt = 0;
  let lastMovePx = null;
  stage.addEventListener("mousemove", ev => {
    if (!st.control || downPt) return;
    const now = performance.now();
    if (now - lastMoveAt < 35) return;
    if (lastMovePx && Math.hypot(ev.clientX - lastMovePx[0], ev.clientY - lastMovePx[1]) < 3) return;
    const pt = relCoords(ev);
    if (!pt) return;
    lastMoveAt = now;
    lastMovePx = [ev.clientX, ev.clientY];
    sendDesktopMove(hostName, pt.x, pt.y);
  });

  stage.addEventListener("mouseup", ev => {
    if (!st.control || !downPt) return;
    ev.preventDefault();
    const up = relCoords(ev);
    const start = downPt;
    downPt = null;
    if (!up) return;
    const dist = Math.hypot(up.cx - start.cx, up.cy - start.cy);
    const button = start.button === 2 ? "right" : start.button === 1 ? "middle" : "left";
    if (dist > 10 && button === "left") {
      spawnClickRipple(stage, img, up.x, up.y);
      sendDesktopInput(card, hostName, { action: "drag", x: start.x, y: start.y, x2: up.x, y2: up.y, button: "left" });
      return;
    }
    const now = Date.now();
    const isDbl = button === "left" && lastClickPt && (now - lastClickAt < 380) && Math.hypot(up.cx - lastClickPt.cx, up.cy - lastClickPt.cy) < 16;
    lastClickAt = isDbl ? 0 : now;
    lastClickPt = isDbl ? null : up;
    spawnClickRipple(stage, img, up.x, up.y);
    sendDesktopInput(card, hostName, { action: isDbl ? "dblclick" : "click", x: up.x, y: up.y, button });
  });

  let wheelTimer = null;
  let wheelAcc = { x: 0.5, y: 0.5, dx: 0, dy: 0 };
  stage.addEventListener("wheel", ev => {
    if (!st.control) return;
    ev.preventDefault();
    const pt = relCoords(ev);
    if (pt) { wheelAcc.x = pt.x; wheelAcc.y = pt.y; }
    wheelAcc.dx += Math.sign(ev.deltaX) * Math.min(3, Math.max(0.5, Math.abs(ev.deltaX) / 80));
    wheelAcc.dy += Math.sign(ev.deltaY) * Math.min(3, Math.max(0.5, Math.abs(ev.deltaY) / 80));
    if (!wheelTimer) {
      wheelTimer = setTimeout(() => {
        const pay = { action: "scroll", x: wheelAcc.x, y: wheelAcc.y, dx: wheelAcc.dx, dy: wheelAcc.dy };
        wheelAcc.dx = 0; wheelAcc.dy = 0; wheelTimer = null;
        sendDesktopInput(card, hostName, pay);
      }, 90);
    }
  }, { passive: false });

  stage.addEventListener("keydown", ev => {
    if (!st.control) return;
    if (ev.key === "Escape" && st.expanded && ev.shiftKey) {
      st.expanded = false;
      syncPreviewState();
      return;
    }
    if (ev.metaKey && ["r", "w", "t", "l", "n", "q"].includes(ev.key.toLowerCase())) return;
    ev.preventDefault();
    const mods = [];
    if (ev.ctrlKey) mods.push("ctrl");
    if (ev.altKey) mods.push("alt");
    if (ev.metaKey) mods.push("logo");
    if (KEY_TO_XKB[ev.key]) {
      if (ev.shiftKey) mods.push("shift");
      sendDesktopInput(card, hostName, { action: "key", key: KEY_TO_XKB[ev.key], mods });
      return;
    }
    if (/^F([1-9]|1[0-2])$/.test(ev.key)) {
      if (ev.shiftKey) mods.push("shift");
      sendDesktopInput(card, hostName, { action: "key", key: ev.key, mods });
      return;
    }
    if (ev.key.length === 1) {
      if (mods.length) {
        if (ev.shiftKey) mods.push("shift");
        const k = /^[A-Za-z0-9]$/.test(ev.key) ? ev.key.toLowerCase() : null;
        if (k) sendDesktopInput(card, hostName, { action: "key", key: k, mods });
      } else {
        sendDesktopInput(card, hostName, { action: "type", text: ev.key });
      }
    }
  });

  const typeInput = node("input", {
    type: "text",
    className: "desktop-type-input",
    placeholder: "Type or paste text to send to Omarchy…",
    ariaLabel: `Send text to ${hostName}`,
    disabled: watchOnly,
  });
  const maskBtn = node("button", {
    type: "button",
    className: "mini ghost desktop-mask-btn",
    textContent: "🔑",
    title: "Toggle masked password entry (sends text + Enter when masked)",
    disabled: watchOnly,
    onclick: () => {
      const masking = typeInput.type !== "password";
      typeInput.type = masking ? "password" : "text";
      typeInput.placeholder = masking ? "Enter password (press Enter to unlock)…" : "Type or paste text to send to Omarchy…";
      maskBtn.className = "mini " + (masking ? "test-btn" : "ghost") + " desktop-mask-btn";
      typeInput.focus();
    },
  });
  const sendText = async () => {
    const val = typeInput.value;
    if (!val) return;
    const isPass = typeInput.type === "password";
    typeInput.value = "";
    await sendDesktopInput(card, hostName, { action: "type", text: val });
    if (isPass) {
      await sendDesktopInput(card, hostName, { action: "key", key: "Return", mods: [] });
    }
  };
  typeInput.addEventListener("keydown", ev => {
    if (ev.key === "Enter") { ev.preventDefault(); sendText(); }
  });

  const qBtn = (label, payload, title, cls) => node("button", {
    type: "button",
    className: "mini " + (cls || "ghost"),
    textContent: label,
    title: title || label,
    disabled: watchOnly,
    onclick: () => sendDesktopInput(card, hostName, payload),
  });
  const omBtn = (label, cmd, title, cls) => qBtn(label, { action: "omarchy", cmd }, title, cls);

  const comfyBtn = node("span", { className: "desktop-webui-slot" });

  const wsGroup = node("div", { className: "desktop-ws-group", role: "group", ariaLabel: "Omarchy workspaces" },
    node("span", { className: "desktop-grp-label", textContent: "WS" }),
    omBtn("1", "ws_1", "Switch to workspace 1 (Super+1)"),
    omBtn("2", "ws_2", "Switch to workspace 2 (Super+2)"),
    omBtn("3", "ws_3", "Switch to workspace 3 (Super+3)"),
    omBtn("4", "ws_4", "Switch to workspace 4 (Super+4)"),
    omBtn("5", "ws_5", "Switch to workspace 5 (Super+5)"),
    omBtn("◀", "ws_prev", "Previous workspace (Super+Shift+Tab)"),
    omBtn("▶", "ws_next", "Next workspace (Super+Tab)"));

  const omarchyRow1 = node("div", { className: "desktop-controls" },
    node("span", { className: "desktop-grp-label", textContent: "Omarchy" }),
    omBtn("Menu", "menu", "Toggle Omarchy Menu (Super+Space)", "test-btn"),
    omBtn("Apps", "apps", "Open Omarchy App Dock (Super+Alt+Space)"),
    omBtn("Terminal", "terminal", "Launch Terminal (Super+Enter)"),
    omBtn("Browser", "browser", "Launch Browser (Super+Shift+B)"),
    omBtn("Files", "files", "Launch Nautilus Files (Super+Shift+F)"),
    omBtn("btop", "activity", "Launch btop Activity Monitor (Super+Shift+T)"),
    omBtn("Quake", "quake", "Toggle Quake Console (Super+`)"),
    comfyBtn,
    wsGroup);

  const omarchyRow2 = node("div", { className: "desktop-controls" },
    node("span", { className: "desktop-grp-label", textContent: "Window" }),
    omBtn("Min", "win_minimize", "Minimize active window (Super+M / Scratchpad)"),
    omBtn("Max", "win_maximize", "Maximize active window keeping bar (Super+Alt+F)"),
    omBtn("Full", "win_fullscreen", "Fullscreen active window (Super+F)"),
    omBtn("Float", "win_float", "Toggle Floating / Tiling (Super+T)"),
    omBtn("Split", "win_split", "Toggle Split direction (Super+J)"),
    omBtn("Scratch", "scratchpad", "Toggle Scratchpad workspace (Super+S)"),
    omBtn("Close", "win_close", "Close active window (Super+W)", "danger-ghost"),
    node("span", { className: "desktop-sep", ariaHidden: "true" }),
    omBtn("Clear Notifs", "dismiss_notifs", "Dismiss all Omarchy notifications (Super+Shift+,)"),
    omBtn("Clip", "clipboard", "Open Omarchy Clipboard Manager (Super+Ctrl+V)"),
    omBtn("Keys", "keys", "Show Omarchy Keybindings Cheatsheet (Super+K)"),
    qBtn("Wake", { action: "wake" }, "Wake monitor (DPMS on)"),
    qBtn("Esc", { action: "key", key: "Escape", mods: [] }, "Send Escape"),
    qBtn("Enter", { action: "key", key: "Return", mods: [] }, "Send Return/Enter"),
    node("div", { className: "desktop-type-wrap" },
      maskBtn,
      typeInput,
      node("button", { type: "button", className: "mini test-btn", textContent: "Send", disabled: watchOnly, onclick: sendText })));

  const headBtns = node("div", { className: "desktop-btns" },
    ctrlBtn,
    reconnectBtn,
    minBtn,
    maxBtn,
    fsBtn,
    node("button", {
      type: "button",
      className: "mini ghost",
      textContent: "60fps App",
      disabled: watchOnly,
      title: "Open native macOS Screen Sharing window (60 fps VA-API)",
      onclick: () => openInteractiveDesktop(hostName, interactBtn, liveHost(hostName)?.desktop),
    }),
    closeBtn);

  function syncPreviewState() {
    const isFs = document.fullscreenElement === prevBox;
    prevBox.classList.toggle("controlling", !!st.control && !st.minimized);
    prevBox.classList.toggle("expanded", !!st.expanded && !st.minimized);
    prevBox.classList.toggle("minimized", !!st.minimized);
    stage.hidden = !!st.minimized;
    omarchyRow1.hidden = !!st.minimized;
    omarchyRow2.hidden = !!st.minimized;
    ctrlBtn.className = "mini " + (st.control && !st.minimized ? "test-btn" : "ghost") + " desktop-ctrl-toggle";
    ctrlBtn.textContent = st.control && !st.minimized ? "Controlling ●" : PT("Control here", "Control in browser");
    minBtn.textContent = st.minimized ? "▢ Restore" : "— Minimize";
    minBtn.title = st.minimized ? "Restore live desktop view" : "Minimize screen panel (pauses stream)";
    maxBtn.textContent = st.expanded ? "❐ Restore" : "□ Maximize";
    maxBtn.title = st.expanded ? "Restore desktop panel inside machine card" : "Maximize screen inside the dashboard";
    fsBtn.textContent = isFs ? "✕ Exit Full" : "⛶ Full";
    const uis = liveHost(hostName)?.web_uis || [];
    const uiSig = JSON.stringify(uis.map(u => [u.port, u.name]));
    if (comfyBtn.dataset.sig !== uiSig) {
      comfyBtn.dataset.sig = uiSig;
      comfyBtn.hidden = !uis.length;
      comfyBtn.replaceChildren(...uis.map(u => qBtn(
        `🌐 ${u.name} :${u.port}`,
        { action: "open_url", port: u.port },
        `Open ${u.url} in Omarchy's browser on ${hostName}`,
        "test-btn",
      )));
    }
    const desk = liveHost(hostName)?.desktop;
    lockPill.hidden = !desk?.locked;
    sleepNotice.hidden = !desk?.dpms_off;
    wakeMessage.textContent = desk?.locked ? "The screen is asleep and locked. Wake it, then unlock it." : "The screen is asleep.";
    if (st.minimized) {
      meta.textContent = "Minimized (stream paused)";
      hint.textContent = "Click Restore or Maximize to resume live view";
    } else if (desk?.locked) {
      hint.textContent = "Screen is locked — click canvas (or 🔑 box below), type your Omarchy password & press Enter";
    } else {
      hint.textContent = st.control
        ? "Interactive: hover, click, right-click, drag, scroll, or type (Shift+Esc restores)"
        : desk?.fallback
          ? "FALLBACK monitor (restart wayshare.service on host)"
          : desk?.dpms_off
            ? "Display asleep (DPMS off) — click anywhere on canvas or Wake"
            : "Click canvas or 'Control in browser' to interact · Omarchy controls below";
    }
  }

  prevBox._syncState = syncPreviewState;
  prevBox.replaceChildren(
    node("div", { className: "desktop-preview-head" },
      node("div", { className: "desktop-preview-meta" }, titleTag, lockPill, meta, hint),
      headBtns),
    stage,
    omarchyRow1,
    omarchyRow2);
  syncPreviewState();
}

async function openInteractiveDesktop(hostName, btn, desk) {
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Opening…";
  try {
    const res = await lab.post(`/host/${encodeURIComponent(hostName)}/desktop`, {});
    if (desk?.fallback) {
      lab.toast?.(`${res.message} Note: ${hostName} is on FALLBACK display — restart wayshare.service on ${hostName} if Screen Sharing shows no output.`, "warn", 6500);
    } else {
      lab.toast?.(res.message || `Opened Screen Sharing for ${hostName}`, "ok", 3200);
    }
  } catch (err) {
    lab.toast?.("Could not open desktop: " + err.message, "error", 4200);
  } finally {
    btn.disabled = !!lab.isWatchOnly?.();
    btn.textContent = old;
  }
}

function paintDesktop(card, host) {
  const bar = card.querySelector(".desktop-bar");
  const prevBox = card.querySelector(".desktop-preview");
  if (!bar || !prevBox) return;
  if (!host.online) {
    bar.hidden = true;
    prevBox.hidden = true;
    stopDesktopPreview(host.host, card);
    return;
  }
  bar.hidden = false;
  const desk = liveHost(host.host)?.desktop || null;
  const st = desktopPreview[host.host] || (desktopPreview[host.host] = { open: false, minimized: false, control: false, expanded: false, timer: null });
  const watchOnly = !!lab.isWatchOnly?.();
  const mons = (desk?.monitors || []).filter(m => !m.disabled);
  const monText = mons.length ? mons.map(m => `${m.name} ${m.width}×${m.height}`).join(", ") : "";
  const comfyUp = !!liveHost(host.host)?.comfyui?.up;
  const sig = JSON.stringify([desk?.status, desk?.locked, monText, desk?.note, st.open, st.minimized, st.control, comfyUp, watchOnly, !!window.plain?.on]);
  if (bar.dataset.sig === sig) return;
  bar.dataset.sig = sig;

  let badgeCls = "desktop-state";
  let badgeText = PT("Desktop", "Screen");
  if (desk?.status === "fallback") {
    badgeCls += " warn";
    badgeText = PT("⚠ Display FALLBACK", "⚠ Display needs reset");
  } else if (desk?.status === "no_wayshare") {
    badgeCls += " warn";
    badgeText = PT("⚠ wayshare offline", "⚠ Screen Sharing off");
  } else if (desk?.status === "asleep") {
    badgeCls += " asleep";
    badgeText = PT(`${monText || "Desktop"} · asleep${desk?.locked ? " · 🔒 locked" : ""}`, `${monText || "Screen"} · asleep${desk?.locked ? " · 🔒 locked" : ""}`);
  } else if (desk?.status === "locked") {
    badgeCls += " warn";
    badgeText = `${monText || "Desktop"} · 🔒 locked`;
  } else if (desk?.status === "ready" && monText) {
    badgeCls += " ready";
    badgeText = monText;
  }

  const interactBtn = node("button", {
    type: "button",
    className: "mini ghost",
    textContent: PT("Screen Sharing", "Native Window"),
    disabled: watchOnly,
    title: watchOnly
      ? "Disabled in --watch-only mode"
      : `Launch macOS Screen Sharing for ${host.host} (60 fps VA-API interactive desktop via wayshare)`,
    onclick: () => openInteractiveDesktop(host.host, interactBtn, desk),
  });

  const previewBtn = node("button", {
    type: "button",
    className: "mini " + (st.open ? "test-btn" : "test-btn"),
    textContent: st.open ? PT("Hide desktop", "Hide screen") : PT("View & Control", "View & Control"),
    title: "Open live desktop view right inside this card (with optional in-browser mouse & keyboard control)",
    onclick: () => {
      if (st.open) {
        stopDesktopPreview(host.host, card);
        prevBox.hidden = true;
        prevBox.classList.remove("expanded", "minimized", "controlling");
      } else {
        st.open = true;
        st.minimized = false;
        prevBox.hidden = false;
        if (!prevBox.querySelector(".desktop-img")) {
          buildDesktopPreview(card, host.host, prevBox, interactBtn);
        } else {
          prevBox._syncState?.();
        }
        attachDesktopStream(card, host.host);
        if (desk?.dpms_off && !watchOnly) {
          sendDesktopInput(card, host.host, { action: "wake" });
        }
      }
      bar.dataset.sig = "";
      paintDesktop(card, host);
    },
  });

  const btns = [previewBtn, interactBtn];
  if (desk?.dpms_off && !watchOnly) {
    btns.splice(1, 0, node("button", {
      type: "button",
      className: "mini ghost",
      textContent: "Wake",
      title: `Wake ${host.host}'s sleeping display (DPMS on)`,
      onclick: () => sendDesktopInput(card, host.host, { action: "wake" }),
    }));
  }
  if (desk?.fallback) {
    const fixCmd = `ssh ${host.host} 'systemctl --user restart wayshare.service'`;
    const copyFix = node("button", {
      type: "button",
      className: "mini ghost",
      textContent: "Copy fix cmd",
      title: `Copy command to restart wayshare.service and recreate ${host.host}'s virtual HEADLESS display`,
      onclick: () => lab.copyText?.(fixCmd, copyFix),
    });
    btns.push(copyFix);
  }

  bar.replaceChildren(
    node("span", { className: badgeCls, textContent: badgeText, title: desk?.note || "" }),
    node("div", { className: "desktop-btns" }, ...btns));

  prevBox._syncState?.();
}

function paintStatus(card, host) {
  const [pill, label] = hostPill(host);
  const pillNode = card.querySelector(".mpill");
  pillNode.className = "mpill " + pill;
  pillNode.textContent = label;
  const [kind, text, mark] = hostActivity(host);
  const status = card.querySelector(".mstatus");
  status.className = "mstatus " + kind;
  const icon = mark === "spin" ? node("i", { className: "spin" }) : mark === "check" ? checkIcon() : null;
  const engBadges = host.online
    ? (lab.activeEnginesForHost?.(host) || []).flatMap(a => [lab.engineBadge?.(a.engine, { showBackend: true }),
        lab.quantBadge?.(lab.modelOnHost?.(host, a.model))]).filter(Boolean)
    : [];
  status.replaceChildren(
    ...[icon, node("span", { className: "mstatus-text", textContent: text }), ...engBadges].filter(Boolean)
  );
}

function liveVitals(host) {
  const view = liveHost(host.host);
  const p = view?.online ? view.latest : null;
  if (!p) return null;
  const hd = host.health?.disk_root || {};
  return { cpu_pct: num(p.cpu) ? Math.round(p.cpu) : null, cpus: p.cpus ?? host.cpus, uptime_s: host.uptime_s,
           ram_used_gib: p.mem_used, ram_total_gib: p.mem_total, gtt_used_gib: p.gtt_used, gtt_total_gib: p.gtt_total,
           ppt_w: num(p.ppt) ? Math.round(p.ppt * 10) / 10 : null, edge_c: num(p.edge) ? Math.round(p.edge) : null,
           disk_free_gib: num(p.disk_free) ? p.disk_free : hd.free_gib,
           disk_total_gib: num(p.disk_total) ? p.disk_total : hd.total_gib,
           disk_used_gib: num(p.disk_used) ? p.disk_used : hd.used_gib,
           disk_used_pct: num(p.disk_pct) ? p.disk_pct : hd.used_pct,
           disk_live: num(p.disk_free),
           sampled: true };
}

function paintMeters(card, v) {
  const gauges = card.querySelector(".gauges");
  const labels = {
    cpu: PT("CPU", "Processor"),
    mem: PT("Memory", "System RAM"),
    gpu: PT("GPU (GTT)", "AI Memory"),
    power: PT("Power (PPT)", "Chip Power"),
    temp: PT("Edge", "Temperature"),
    disk: PT("HD free", "Free Storage"),
  };
  for (const [k, text] of Object.entries(labels)) {
    const lbl = gauges.querySelector(`[data-label="${k}"]`);
    if (lbl && lbl.textContent !== text) lbl.textContent = text;
  }
  const set = (key, fraction, text, title, heat) => {
    const strip = gauges.querySelector(`[data-meter="${key}"]`);
    if (strip) paintStrip(strip, fraction, text, title, heat);
  };
  set("cpu", (v.cpu_pct || 0) / 100, num(v.cpu_pct) ? `${v.cpu_pct}%` : "—",
      v.sampled ? "CPU busy time between the last two telemetry samples (about 1.5 s)." : "CPU busy time over a fifth of a second.", true);
  set("mem", v.ram_total_gib ? v.ram_used_gib / v.ram_total_gib : 0, `${v.ram_used_gib} / ${v.ram_total_gib} ${PT("GiB", "GB")}`, "Memory in use (total minus available).");
  set("gpu", v.gtt_total_gib ? v.gtt_used_gib / v.gtt_total_gib : 0, `${v.gtt_used_gib} / ${v.gtt_total_gib} ${PT("GiB", "GB")}`,
      "GPU memory in use: GTT, system RAM the integrated GPU can address.");
  set("power", v.ppt_w == null ? 0 : v.ppt_w / POWER_FULL_W, v.ppt_w == null ? "—" : `${v.ppt_w} W`,
      "amdgpu PPT: SoC package power reported by the SMU, not wall power. The meter is full at 120 W; the number is the measurement.", true);
  set("temp", v.edge_c == null ? 0 : v.edge_c / TEMP_FULL_C, v.edge_c == null ? "—" : `${v.edge_c} °C`,
      "GPU edge temperature. The meter is full at 100 °C. The number is the measurement.", true);
  const hd = v.health?.disk_root || {};
  const dFree = num(v.disk_free_gib) ? v.disk_free_gib : hd.free_gib;
  const dTotal = num(v.disk_total_gib) ? v.disk_total_gib : hd.total_gib;
  const dUsed = num(v.disk_used_gib) ? v.disk_used_gib : hd.used_gib;
  const dPct = num(v.disk_used_pct) ? v.disk_used_pct : hd.used_pct;
  const dText = num(dFree)
    ? `${dFree.toFixed(1)} ${PT("GiB", "GB")} free` + (num(dPct) ? ` (${Math.round(dPct)}%)` : "")
    : "—";
  const dTitle = num(dFree) && num(dTotal)
    ? `Root NVMe storage: ${dUsed != null ? dUsed.toFixed(1) : "?"} / ${dTotal.toFixed(1)} GiB used · ${dFree.toFixed(1)} GiB free (${dPct ?? "?"}% used). ${v.disk_live ? "Live 1.5 s counter." : "From host probe."}`
    : "Root storage space free.";
  set("disk", num(dPct) ? dPct / 100 : 0, dText, dTitle, true);
  card.querySelector(".vitals").textContent = PT(
    `${v.cpus ?? "—"} threads · up ${Math.round((v.uptime_s || 0) / 3600)} h`,
    `${v.cpus ?? "—"} CPU threads · on for ${Math.round((v.uptime_s || 0) / 3600)} hours`
  );
}

// ---- the job under each card -----------------------------------------------------------------------------------
function chip(cls, text, title) { return node("span", { className: "chip " + cls, textContent: text, title: title || "" }); }

const STAGE_TEXT = { prefill: "prefill", decode: "decode", "prefill + decode": "prefill + decode", idle: "model idle",
                     "no /slots answer": "busy, no /slots answer" };
const STAGE_TITLE = "From llama-server /slots: prefill while a busy slot has decoded nothing yet, decode once it has. " +
                    "Model idle: no request in flight (the agent may be running a tool).";

function tokLine(server, hosted) {
  if (hosted) return PT("Hosted model: no llama.cpp timings for this run.", "Cloud model: local speed numbers aren't available.");
  if (!server) return PT("No llama-server sample for this model yet.", "Waiting for first speed sample…");
  const parts = [];
  const hasLiveGen = num(server.gen_tps) && server.gen_tps > 0;
  const hasLivePp = num(server.prompt_tps) && server.prompt_tps > 0;
  const metricsBacked = !num(server.tg_3s) && !hasLiveGen && !hasLivePp && (server.last_request || num(server.metrics_gen_avg_tps));
  if (window.plain?.on) {
    if (server.stage === "prefill" && num(server.prompt_progress)) {
      const ppTps = num(server.prompt_live_tps) ? ` at ${rate(server.prompt_live_tps)} tok/s` : "";
      parts.push(`Reading prompt ${Math.round(server.prompt_progress * 100)}%${ppTps}`);
    } else if (num(server.tg_3s)) {
      const genCnt = num(server.decoded) ? `${server.decoded.toLocaleString()} written` : (num(server.n_gen_live) ? `${server.n_gen_live.toLocaleString()} written` : "");
      parts.push(`Writing ${rate(server.tg_3s)} tok/s` + (genCnt ? ` (${genCnt})` : ""));
    } else if (metricsBacked) {
      const last = server.last_request;
      if (last && (num(last.gen_tps) || num(last.prompt_tps))) {
        parts.push(`Last turn: wrote ${rate(last.gen_tps)}, read ${rate(last.prompt_tps)} tok/s`);
      }
      if (num(server.metrics_gen_avg_tps)) {
        parts.push(`Session avg: wrote ${rate(server.metrics_gen_avg_tps)}` + (num(server.metrics_prompt_avg_tps) ? `, read ${rate(server.metrics_prompt_avg_tps)}` : "") + " tok/s");
      }
      if (num(server.busy_for_s) && server.busy_for_s > 0) parts.push(`Working ${Math.round(server.busy_for_s)}s`);
      if (num(server.slot_tokens) && num(server.slot_ctx)) parts.push(`Memory: ${kTok(server.slot_tokens)}/${kTok(server.slot_ctx)}`);
      return parts.join(" · ");
    } else {
      parts.push(`Writing ${rate(server.gen_tps)} · reading ${rate(server.prompt_tps)} tok/s`);
    }
    const last = server.last_request;
    if (last) parts.push(`Last turn: read ${rate(last.prompt_tps)}, wrote ${rate(last.gen_tps)} tok/s`);
    if (num(server.slot_tokens) && num(server.slot_ctx)) parts.push(`Memory: ${kTok(server.slot_tokens)}/${kTok(server.slot_ctx)}`);
    return parts.join(" · ");
  }
  if (server.stage === "prefill" && num(server.prompt_progress)) {
    const ppTps = num(server.prompt_live_tps) ? ` · ${rate(server.prompt_live_tps)} tok/s` : "";
    parts.push(`prefill ${Math.round(server.prompt_progress * 100)}%${ppTps}`);
  } else if (num(server.tg_3s)) {
    const genCnt = num(server.decoded) ? `${server.decoded.toLocaleString()} tok` : (num(server.n_gen_live) ? `${server.n_gen_live.toLocaleString()} tok` : "");
    parts.push(`live: decode ${rate(server.tg_3s)} tok/s (3s)` + (genCnt ? ` · ${genCnt}` : ""));
  } else if (metricsBacked) {
    const last = server.last_request;
    if (last && (num(last.gen_tps) || num(last.prompt_tps))) {
      parts.push(`last req: prefill ${rate(last.prompt_tps)} · decode ${rate(last.gen_tps)} tok/s`);
    }
    if (num(server.metrics_gen_avg_tps)) {
      parts.push(`avg: decode ${rate(server.metrics_gen_avg_tps)}` + (num(server.metrics_prompt_avg_tps) ? ` · prefill ${rate(server.metrics_prompt_avg_tps)}` : "") + " tok/s (/metrics)");
    }
    if (num(server.draft_accept_pct)) parts.push(`draft ${server.draft_accept_pct.toFixed(0)}%`);
    if (num(server.busy_for_s) && server.busy_for_s > 0) parts.push(`in-flight ${Math.round(server.busy_for_s)}s`);
    if (num(server.slot_tokens) && num(server.slot_ctx)) parts.push(`${kTok(server.slot_tokens)}/${kTok(server.slot_ctx)} kv`);
    return parts.join(" · ");
  } else {
    parts.push(`live: decode ${rate(server.gen_tps)} · prefill ${rate(server.prompt_tps)} tok/s (${server.metrics_enabled ? "/metrics" : "/slots"})`);
  }
  const last = server.last_request;
  if (last) parts.push(`last req: prefill ${rate(last.prompt_tps)} · decode ${rate(last.gen_tps)} tok/s`);
  if (num(server.slot_tokens) && num(server.slot_ctx)) parts.push(`${kTok(server.slot_tokens)}/${kTok(server.slot_ctx)} ctx`);
  return parts.join(" · ");
}

function endLine(run) {
  const receipt = run.receipt || {};
  const timing = receipt.timing;
  const parts = [];
  if (run.status === "stale") {
    const when = num(run.updated) ? new Date(run.updated * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "?";
    return `Stale: state.json has not changed since ${when}. The runner is not writing it.`;
  }
  if (timing) {
    parts.push(timing.completed ? `Complete in ${clock(timing.complete_s)}` : `DNF: ${timing.dnf_reason || "did not finish"}`);
    if (num(timing.wall_s)) parts.push(`wall ${clock(timing.wall_s)}`);
  } else parts.push("Timing: not recorded in this receipt");
  if (num(receipt.podman_exit) && receipt.podman_exit !== 0) parts.push(`container exit ${receipt.podman_exit}` + (receipt.killed_by_runner ? " (killed by the runner)" : ""));
  const resumes = timing?.resumes ?? receipt.resumes ?? run.resumes;
  if (resumes == null) parts.push("resumes: not recorded");
  else if (Array.isArray(resumes)) parts.push(`resumes: ${resumes.length}` + (resumes.length ? ` (${resumes.map(r => r?.reason || "?").join(", ")})` : ""));
  else parts.push(`resumes: ${resumes}`);
  const score = receipt.score_summary || run.score;
  if (score && num(score.scripted)) parts.push(`scripted score ${score.scripted}/${score.of}`);
  if (run.error || receipt.error) parts.push(`error: ${run.error || receipt.error}`);
  return parts.join(" · ");
}

function makeJobItem(key, onOpen) {
  const item = node("div", { className: "job-item" });
  item.dataset.key = key;
  const title = node("button", { type: "button", className: "job-title", title: onOpen ? "Open the live session" : "" });
  if (onOpen) title.onclick = onOpen; else title.disabled = true;
  item.append(
    node("div", { className: "job-head" }, title, node("span", { className: "chips" })),
    node("div", { className: "job-bar" }, ledStrip("job", "Progress", "jobbar", JOB_LEDS), node("span", { className: "job-time" })),
    node("div", { className: "job-stats" }),
    node("div", { className: "job-line" }));
  return item;
}

function paintRunItem(box, host, run) {
  if (run.synthetic) {
    const comfy = run.comfyui;
    const jobModel = run.model || "Host GPU";
    box.querySelector(".job-title").replaceChildren(`${jobModel} · ${run.title}`);
    const chips = [
      chip("phase harness", comfy?.up ? "comfyui" : (run.phase || "gpu-job"), "Active host workload (click to open in Watch AI Work)"),
      chip("harness", run.harness || "host"),
    ];
    if (comfy?.up) {
      chips.push(chip("stage " + (comfy.running ? "decode" : "idle"),
        comfy.running ? `${comfy.running} running` + (comfy.pending ? ` + ${comfy.pending} queued` : "") : "idle :8188"));
    }
    box.querySelector(".chips").replaceChildren(...chips);
    const hasStep = comfy?.up && comfy.running > 0 && num(comfy.step_pct);
    const frac = hasStep ? Math.max(comfy.step_pct / 100, 1 / JOB_LEDS) : (comfy?.running ? 0.5 : 0);
    paintStrip(box.querySelector('[data-meter="job"]'), frac, null,
      hasStep ? `ComfyUI step ${comfy.step_cur}/${comfy.step_tot} (${comfy.step_pct}%)` : "Active host GPU workload");
    box.querySelector(".job-time").textContent = hasStep
      ? `step ${comfy.step_cur}/${comfy.step_tot} (${comfy.step_pct}%)`
      : `elapsed ${clock(run.elapsed_s)}`;
    box.querySelector(".job-stats").textContent = comfy?.up
      ? `ComfyUI :${comfy.port} (${comfy.tree || "default"}${comfy.version ? " · v" + comfy.version : ""}) · ${comfy.running || 0} running, ${comfy.pending || 0} queued · wall ${clock(run.elapsed_s)}`
      : `${run.kind === "sandbox" ? "Podman sandbox" : "GPU lock held by " + (run.harness || "external")} · wall ${clock(run.elapsed_s)}`;
    box.querySelector(".job-line").textContent = run.last_line || "";
    box.classList.toggle("ended", run.status !== "live");
    return;
  }
  const hosted = !run.preset;
  const server = hosted ? null : serverFor(host.host, run.preset);
  const jobModel = run.preset || run.model;
  const jobIco = lab.modelIconFor?.(jobModel, "icon-sm");
  box.querySelector(".job-title").replaceChildren(...[jobIco, `${jobModel} · ${run.title}`].filter(Boolean));
  const phaseLabel = window.plain?.on
    ? ({ harness: "working", queued: "waiting", done: "finished", failed: "errored" }[run.phase] || run.phase)
    : run.phase;
  const stagePlain = s => ({ prefill: "reading", decode: "writing", "prefill + decode": "reading + writing", idle: "running tool" }[s] || STAGE_TEXT[s] || s);
  const chips = [chip("phase " + run.phase, phaseLabel + (run.status === "stale" ? PT(" · stale", " · stopped") : ""), run.reason || "Runner phase from state.json")];
  if (run.status === "live" && run.phase === "harness" && server?.stage) {
    chips.push(chip("stage " + server.stage.split(" ")[0], window.plain?.on ? stagePlain(server.stage) : (STAGE_TEXT[server.stage] || server.stage), STAGE_TITLE));
  }
  chips.push(chip("harness", run.harness || "?"));
  const runEng = run.receipt?.engine
    || (server?.engine ? { name: server.engine, backend: server.backend } : null)
    || (run.preset ? (host.models || []).find(m => m.preset === run.preset)?.engine : null)
    || (hosted ? { name: "Hosted API" } : null);
  const runEngBadge = runEng ? lab.engineBadge?.(runEng, { compact: true }) : null;
  if (runEngBadge) chips.push(runEngBadge);
  box.querySelector(".chips").replaceChildren(...chips);
  const budget = run.budget_s, elapsed = run.elapsed_s;
  paintStrip(box.querySelector('[data-meter="job"]'), num(budget) && budget > 0 && num(elapsed) && elapsed > 0 ? Math.max(elapsed / budget, 1 / JOB_LEDS) : 0, null,
             "Harness time used of the wall-clock budget");
  box.querySelector(".job-time").textContent = `${clock(elapsed)} / ${clock(budget)}`;
  const stats = run.status === "live" ? `${tokLine(server, hosted)} · wall ${clock(run.wall_s)}` + (run.resumes ? ` · resumed ${run.resumes}× (last: ${run.resume_reason || "?"})` : "") : endLine(run);
  box.querySelector(".job-stats").textContent = stats;
  box.querySelector(".job-line").textContent = run.status === "live" ? (run.last_line || "") : "";
  box.classList.toggle("ended", run.status !== "live");
}

function paintActiveItem(box, host, item) {
  if (item.kind === "run") {
    paintRunItem(box, host, item.run);
    return;
  }
  box.classList.remove("ended");
  if (item.kind === "capture") {
    const capture = item.capture;
    const server = serverFor(host.host, capture.preset);
    const decoded = server?.decoded, remain = server?.remain;
    const total = num(remain) && remain >= 0 && num(decoded) ? decoded + remain : capture.max_tokens;
    box.querySelector(".job-title").textContent = `Capture · ${capture.preset} · ${capture.title}`;
    box.querySelector(".chips").replaceChildren(chip("phase", "capture"),
      server?.stage ? chip("stage " + server.stage.split(" ")[0], STAGE_TEXT[server.stage] || server.stage, STAGE_TITLE) : "");
    paintStrip(box.querySelector('[data-meter="job"]'), num(decoded) && total ? decoded / total : 0, null, "Generated / max tokens (llama-server /slots)");
    box.querySelector(".job-time").textContent = `${num(decoded) ? decoded : "—"} / ${total} tokens`;
    box.querySelector(".job-stats").textContent = `${tokLine(server, false)} · elapsed ${clock(capture.elapsed_s)}`;
    box.querySelector(".job-line").textContent = "";
    return;
  }
  if (item.kind === "ext") {
    const busySrv = item.server;
    box.querySelector(".job-title").textContent = `External inference · ${busySrv.alias || ":" + busySrv.port}`;
    box.querySelector(".chips").replaceChildren(
      chip("phase harness", "external"),
      busySrv.stage ? chip("stage " + busySrv.stage.split(" ")[0], STAGE_TEXT[busySrv.stage] || busySrv.stage, STAGE_TITLE) : "",
    );
    const frac = busySrv.stage === "prefill" && num(busySrv.prompt_progress)
      ? busySrv.prompt_progress
      : (num(busySrv.decoded) && num(busySrv.remain) && busySrv.decoded + busySrv.remain > 0
          ? busySrv.decoded / (busySrv.decoded + busySrv.remain) : 0);
    paintStrip(box.querySelector('[data-meter="job"]'), frac, null, "Live llama-server slot progress");
    box.querySelector(".job-time").textContent = busySrv.stage === "prefill" && num(busySrv.prompt_progress)
      ? `${Math.round(busySrv.prompt_progress * 100)}% prefill`
      : (num(busySrv.decoded) ? `${busySrv.decoded.toLocaleString()} tok` : "active");
    box.querySelector(".job-stats").textContent = tokLine(busySrv, false);
    box.querySelector(".job-line").textContent = "External client on inference server (token text is not exposed by /slots).";
    return;
  }
  if (item.kind === "rpc") {
    const p = item.pair;
    box.querySelector(".job-title").textContent = `Two-box GPU worker · ${p.preset}`;
    box.querySelector(".chips").replaceChildren(chip("phase harness", "rpc worker"), chip("harness", `→ ${p.main}`));
    paintStrip(box.querySelector('[data-meter="job"]'), 1, null, "Lending GPU memory over Thunderbolt");
    box.querySelector(".job-time").textContent = "linked";
    box.querySelector(".job-stats").textContent = `Lending GPU to ${p.main} for ${p.preset} over Thunderbolt`;
    box.querySelector(".job-line").textContent = "";
    return;
  }
  box.querySelector(".job-title").textContent = item.label;
  box.querySelector(".chips").replaceChildren(chip("phase harness", item.kind === "smoke" ? "smoke" : (item.action || item.auto?.kind || "active")));
  paintStrip(box.querySelector('[data-meter="job"]'), 0.4, null, item.label);
  box.querySelector(".job-time").textContent = "active";
  box.querySelector(".job-stats").textContent = item.kind === "smoke"
    ? "Running routing smoke test prompt…"
    : `Dashboard task running on ${host.host}`;
  box.querySelector(".job-line").textContent = "";
}

function paintJob(card, host) {
  const box = card.querySelector(".job");
  if (!host.online) { box.hidden = true; return; }
  box.hidden = false;
  const active = activeJobsFor(host);

  if (active.length > 0) {
    const stackKey = "multi:" + active.map(a => a.key).join("|");
    if (box.dataset.key !== stackKey) {
      box.dataset.key = stackKey;
      const children = [];
      if (active.length >= 2) {
        const gpuCount = active.filter(a => a.gpu).length;
        children.push(node("div", { className: "job-multi-head" },
          node("span", { className: "job-multi-count", textContent: `${active.length} concurrent jobs on ${host.host}` }),
          gpuCount >= 2 ? node("span", { className: "job-multi-warn", textContent: `⚠ ${gpuCount} GPU workloads active` }) : null));
      }
      const stack = node("div", { className: "job-stack" },
        ...active.map(item => makeJobItem(item.key, item.kind === "run" ? () => lab.openSession?.(item.run.run_id) : null)));
      children.push(stack);
      box.replaceChildren(...children);
    }
    const items = box.querySelectorAll(".job-item");
    active.forEach((item, idx) => {
      if (items[idx]) paintActiveItem(items[idx], host, item);
    });
    box.classList.remove("ended");
    box.classList.toggle("multi", active.length >= 2);
    return;
  }

  // No live jobs — show most recent ended/stale run if present, else idle links
  const lastRun = runFor(host.host);
  if (lastRun) {
    const key = "ended:" + lastRun.run_id;
    if (box.dataset.key !== key) {
      box.dataset.key = key;
      box.replaceChildren(makeJobItem(key, () => lab.openSession?.(lastRun.run_id)));
    }
    paintRunItem(box.querySelector(".job-item"), host, lastRun);
    box.classList.add("ended");
    box.classList.remove("multi");
    return;
  }

  const emptyKey = "none:" + (window.plain?.on ? "p" : "t");
  if (box.dataset.key !== emptyKey) {
    box.dataset.key = emptyKey;
    box.replaceChildren(node("div", { className: "job-idle-row" },
      node("p", { className: "job-none", textContent: PT("No benchmark run or capture on this machine.", "Nothing running on this computer right now.") }),
      node("div", { className: "job-idle-links" },
        node("button", { type: "button", className: "mini ghost", textContent: PT("Browse models", "Browse AI Models"), onclick: () => lab.navigateTo?.("models") }),
        node("button", { type: "button", className: "mini ghost", textContent: PT("Past sessions", "Past tests"), onclick: () => lab.navigateTo?.("session") }))));
  }
  box.classList.remove("ended", "multi");
}

const OVERVIEW_TASKS = {
  "last-shift-fps": "build a playable sci-fi shooter",
  "comfy-golf": "create a playable island golf hole",
  "cpp-typing-tutor": "build a typing tutor with practice and replay",
  "cpp-pinball": "build a playable pinball table",
  "cpp-voxel": "build a voxel terrain and shelter challenge",
  "cpp-synth": "build a music sequencer that exports audio",
  "clockwork-rescue": "build a short platformer rescue scene",
  "prism-live-mix": "build a rhythm puzzle with reactive music",
  "sand-machine": "build a falling-sand sorting game",
  "dungeon-daily": "build a replayable dungeon escape game",
  "lantern-workshop": "turn a lantern sketch into a 3D prop",
  "noir-dead-air": "build an interactive sci-fi mystery",
  "strategy-crisis": "build a strategy game about managing a storm",
  "tombstone-run": "build an obstacle course that remembers failed attempts",
  "kanban-board": "build a production planning board",
  "gameplay-qa": "find and repair a game bug using a replay",
  "ad-in-a-minute": "create a short trailer from supplied assets",
  "noisy-subtitles": "build a workflow for reviewing and exporting captions",
  "character-voice": "build a branching dialogue scene with voices and captions",
  "two-box-finale": "build a batch runner for video and caption workloads",
  "godot-blackout": "build a playable underground station scene in Godot",
  "godot-golf": "build a playable golf challenge in Godot",
  "comfyui-game-trailer": "create a consistent teaser from gameplay stills",
  "comfyui-damage-states": "create image workflows for flooded and damaged scenes",
  "last-train-below-trailer": "produce a 45-second sci-fi movie trailer",
};
function describeOverviewJob(job) {
  if (job.kind === "run") {
    const run = job.run;
    if (run.comfyui?.up) {
      const c = run.comfyui;
      const name = c.tree || "default";
      const progress = num(c.step_cur) && num(c.step_tot) ? ` Step ${c.step_cur} of ${c.step_tot}.` : "";
      return { title: `ComfyUI workspace · ${name}`, detail: c.running ?
        `An image and video workflow app, running ${c.running} ${c.running === 1 ? "workflow" : "workflows"}${c.pending ? `; ${c.pending} waiting` : ""}.${progress}` :
        `An image and video workflow app; this workspace is ready${c.pending ? ` with ${c.pending} queued` : " and waiting for a request"}.` };
    }
    if (run.kind === "sandbox") return { title: "Isolated workspace running", detail: `${run.title || run.model || "Unnamed container"} · the task using it is not identified.` };
    if (run.synthetic) return { title: "GPU reserved", detail: `${run.title || run.harness || "Another job"} holds the GPU lock; more details are unavailable.` };
    const elapsed = num(run.elapsed_s) ? ` · ${Math.floor(run.elapsed_s / 60)} min elapsed` : "";
    const budget = num(run.budget_s) && run.budget_s > 0 ? ` of ${Math.round(run.budget_s / 60)} min limit` : "";
    const goal = OVERVIEW_TASKS[run.benchmark];
    return { title: run.title || "Benchmark running", detail: `Testing ${run.preset || run.model || "the model"}${goal ? `: attempting to ${goal}` : " on this task to compare its performance"}${elapsed}${budget}.` };
  }
  if (job.kind === "capture") return { title: "Recording a model response", detail: `${job.capture.preset || "Model"} is generating a response and any available timing measurements.` };
  if (job.kind === "smoke") return { title: "Checking model connectivity", detail: "Sending a short prompt to check that the selected model responds." };
  if (job.kind === "ext") return { title: "Model answering a request", detail: `${job.server.alias || `Port ${job.server.port}`} is processing a request; its source is not reported.` };
  if (job.kind === "rpc") return { title: "Sharing GPU resources", detail: `Helping ${job.pair.main} run ${job.pair.preset} across both machines.` };
  if (job.kind === "op" || job.kind === "auto") {
    const act = job.action || job.auto?.kind;
    const verb = { load: "Loading", unload: "Unloading", record: "Checking", stage: "Preparing", offload: "Moving" }[act] || "Working on";
    return { title: `${verb} ${job.target || job.auto?.preset || "model"}`, detail: "Preparing or managing the model on this machine." };
  }
  return { title: job.label, detail: "Additional details are not reported." };
}

function previewControl(el, paused) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", paused ? "M8 5l11 7-11 7z" : "M8 5v14M16 5v14");
  svg.append(path); el.replaceChildren(svg, node("span", { textContent: paused ? "Resume" : "Pause" }));
}

function setOverviewText(element, value) {
  if (element.textContent !== value) element.textContent = value;
}

function renderOverviewHosts() {
  const box = $("#overview-hosts");
  if (!box || !state.data) return;
  const hosts = state.data.hosts || [];
  const cards = [...box.querySelectorAll(".overview-host")];
  if (cards.length !== hosts.length || !hosts.every((host, i) => cards[i].dataset.host === host.host)) {
    box.replaceChildren(...hosts.map(host => {
      const metrics = node("div", { className: "overview-host-metrics" },
        ...["CPU", "RAM available", "GPU pool free", "Storage free"].map(label => node("div", { className: "overview-metric" },
          node("span", { textContent: label }),
          node("div", { className: "ov-meter", ariaHidden: "true" }, node("i")),
          node("strong", { textContent: "—" }))));
      const preview = node("div", { className: "overview-session-preview", ariaLabel: `Live session preview for ${host.host}` },
        node("div", { className: "overview-preview-head" }, node("span", { className: "overview-session-label", textContent: "Live session" }),
          node("button", { type: "button", className: "mini ghost overview-preview-pause", textContent: "Pause preview", ariaLabel: `Pause live preview for ${host.host}`, onclick: event => {
            const paused = card.dataset.previewPaused !== "true";
            card.dataset.previewPaused = String(paused);
            previewControl(event.currentTarget, paused);
            event.currentTarget.setAttribute("aria-label", `${paused ? "Resume" : "Pause"} live preview for ${host.host}`);
            card.querySelector(".overview-preview-paused").hidden = !paused;
            if (!paused) { renderOverviewHosts(); updateOverviewPreviews(); }
          }})),
        node("span", { className: "overview-preview-paused", textContent: "Preview paused", hidden: true }),
        node("pre", { textContent: "Checking live activity…", tabIndex: 0, ariaLabel: `Recent activity for ${host.host}` }),
        node("span", { className: "overview-preview-hint", textContent: "Recent highlights · updates pause while reading" }));
      const card = node("article", { className: "overview-host" },
        node("div", { className: "overview-host-head" },
          node("h3", {}, node("span", { className: "ov-make", textContent: "BOSGAME M5" }), node("span", { className: "ov-name", textContent: host.host })),
          node("span", { className: "ov-badge ov-os" }),
          node("span", { className: "overview-host-state" })),
        node("p", { className: "overview-host-freshness" }),
        node("p", { className: "overview-host-warning", hidden: true }),
        node("div", { className: "overview-host-body" },
          node("div", { className: "ov-photo" },
            node("img", { src: "/assets/bosgame-m5.png", alt: "BOSGAME M5 mini PC", loading: "lazy" }),
            node("span", { className: "ov-photo-tag", textContent: "M5 · 128 GB unified" })),
          node("div", { className: "ov-vitals" }, metrics, node("p", { className: "ov-threads" }))),
        node("div", { className: "overview-host-work" },
          node("div", { className: "overview-jobs-head" }, node("strong", { className: "overview-jobs-count", textContent: "Current work" }),
            node("button", { type: "button", className: "mini ghost overview-jobs-pause", textContent: "Pause updates", ariaLabel: `Pause job updates for ${host.host}`, onclick: event => {
              card.dataset.jobsPaused = card.dataset.jobsPaused === "true" ? "false" : "true";
              const paused = card.dataset.jobsPaused === "true";
              event.currentTarget.textContent = paused ? "Resume updates" : "Pause updates";
              event.currentTarget.setAttribute("aria-label", `${paused ? "Resume" : "Pause"} job updates for ${host.host}`);
              if (paused) card.querySelector(".overview-jobs-count").textContent += " · paused";
              renderOverviewHosts();
            }})),
          node("ul", { className: "overview-jobs-list" })),
        node("p", { className: "overview-host-model" }),
        node("div", { className: "overview-host-badges" }),
        node("div", { className: "overview-host-actions" },
          node("div", { className: "overview-action" }, node("button", { type: "button", className: "primary overview-icon-action", onclick: () => {
            if (history.replaceState) history.replaceState(null, "", "#regular");
            lab.navigateTo?.("regular");
            window.codeWorkspace?.setTarget?.(host.host);
            window.codeWorkspace?.setMode?.("write");
          }}, node("span", { textContent: "Open coding space" })), node("span", { textContent: "Write code with a local model" })),
          node("div", { className: "overview-action" }, node("button", { type: "button", className: "mini ghost overview-icon-action overview-open-session", onclick: () => {
            const run = card.dataset.previewRun ? { run_id: card.dataset.previewRun } : null;
            if (history.replaceState) history.replaceState(null, "", "#session");
            if (run) lab.openSession?.(run.run_id);
            else lab.navigateTo?.("session");
          }}, node("span", { textContent: "Watch live activity" })), node("span", { textContent: "Read-only events and files" })),
          node("div", { className: "overview-action" }, node("button", { type: "button", className: "mini ghost overview-icon-action", ariaLabel: `Open terminal workspace for ${host.host}`, onclick: () => {
            if (history.replaceState) history.replaceState(null, "", "#regular");
            lab.navigateTo?.("regular");
            lab.selectTerminalHost?.(host.host);
            window.codeWorkspace?.setMode?.("terminal");
          }}, terminalIcon(), node("span", { textContent: "Open command line" })), node("span", { textContent: "Interactive shell on this machine" }))),
        preview);
      card.dataset.host = host.host;
      previewControl(card.querySelector(".overview-preview-pause"), false);
      const previewBody = card.querySelector(".overview-session-preview pre");
      previewBody.addEventListener("mouseleave", () => { if (document.activeElement !== previewBody) renderOverviewHosts(); });
      previewBody.addEventListener("blur", () => { if (!previewBody.matches(":hover")) renderOverviewHosts(); });
      return card;
    }));
    if (!hosts.length) box.append(node("p", { textContent: "No machines available. Check the host connection." }));
  }
  [...box.querySelectorAll(".overview-host")].forEach((card, i) => {
    const host = hosts[i], v = liveVitals(host) || host;
    const stateEl = card.querySelector(".overview-host-state");
    setOverviewText(stateEl, host.online ? "Online" : "Offline");
    stateEl.classList.toggle("off", !host.online);
    const sample = liveHost(host.host)?.latest;
    const age = num(sample?.t) ? Math.max(0, Math.floor(Date.now() / 1000 - sample.t)) : null;
    card.querySelector(".overview-host-freshness").textContent = !host.online ? "Telemetry unavailable while offline" : age == null ? "Waiting for telemetry" :
      age < 15 ? `Telemetry updated ${age}s ago` : `Telemetry may be stale · ${age}s old`;
    const disk = num(v.disk_free_gib) ? v.disk_free_gib : host.health?.disk_root?.free_gib;
    const diskPct = num(v.disk_used_pct) ? v.disk_used_pct : host.health?.disk_root?.used_pct;
    const warning = card.querySelector(".overview-host-warning");
    const warningHidden = !host.online || !num(diskPct) || diskPct < 90;
    if (warning.hidden !== warningHidden) warning.hidden = warningHidden;
    setOverviewText(warning, warningHidden ? "" : `Storage ${diskPct}% full${num(disk) ? ` · ${disk.toFixed(1)} GiB free` : ""}`);
    if (card.dataset.jobsPaused !== "true") {
      const jobs = activeJobsFor(host);
      const descriptions = host.online ? jobs.map(describeOverviewJob) : [{ title: "Machine offline", detail: "Current work is unknown until it reconnects." }];
      if (host.online && !descriptions.length) descriptions.push({ title: "No active jobs reported", detail: "No work is currently detected by the dashboard." });
      const list = card.querySelector(".overview-jobs-list"), signature = JSON.stringify(descriptions);
      if (list.dataset.signature !== signature) {
        list.replaceChildren(...descriptions.map(item => node("li", {}, node("strong", { textContent: item.title }), node("span", { textContent: item.detail }))));
        list.dataset.signature = signature;
      }
      setOverviewText(card.querySelector(".overview-jobs-count"), host.online ? `Current work · ${jobs.length} ${jobs.length === 1 ? "activity" : "activities"}` : "Current work");
    }
    const running = (host.models || []).filter(m => m.state === "running").map(m => m.preset);
    setOverviewText(card.querySelector(".overview-host-model"), !host.online ? "Host unavailable" : running.length ? `Loaded: ${running.join(", ")}` : "No model reported as loaded");
    const values = card.querySelectorAll(".overview-metric strong");
    values[0].textContent = host.online && num(v.cpu_pct) ? `${v.cpu_pct}%` : "—";
    values[1].textContent = host.online && num(v.ram_used_gib) && num(v.ram_total_gib) ? `${Math.max(0, v.ram_total_gib - v.ram_used_gib).toFixed(1)} GiB` : "—";
    values[2].textContent = host.online && num(v.gtt_used_gib) && num(v.gtt_total_gib) ? `${Math.max(0, v.gtt_total_gib - v.gtt_used_gib).toFixed(1)} GiB` : "—";
    values[3].textContent = host.online && num(disk) ? `${disk.toFixed(1)} GiB` : "—";
    const rocm = v.rocm || host.health?.llama_tuning?.rocm || host.installed_engines?.["llama.cpp"]?.backend?.match(/ROCm\s+[\d.]+/)?.[0];
    card.querySelector(".ov-os").textContent = rocm ? (String(rocm).startsWith("ROCm") ? rocm : `ROCm ${rocm}`) : (host.online ? "Local" : "Offline");
    const hours = Math.round((v.uptime_s || 0) / 3600);
    card.querySelector(".ov-threads").textContent = PT(
      `${v.cpus ?? "—"} threads · ${hours ? `up ${hours} h` : "just started"}`,
      `${v.cpus ?? "—"} CPU threads · ${hours ? `on for ${hours} hours` : "just started"}`);
    const pcts = [
      num(v.cpu_pct) ? v.cpu_pct : 0,
      num(v.ram_used_gib) && num(v.ram_total_gib) ? 100 * v.ram_used_gib / v.ram_total_gib : 0,
      num(v.gtt_used_gib) && num(v.gtt_total_gib) ? 100 * v.gtt_used_gib / v.gtt_total_gib : 0,
      num(diskPct) ? diskPct : 0,
    ];
    card.querySelectorAll(".ov-meter i").forEach((bar, i) => {
      bar.style.width = `${Math.min(100, Math.max(0, pcts[i] || 0))}%`;
    });
    const active = (host.models || []).find(m => m.state === "running");
    const engineName = active?.engine?.name || "";
    const quant = active ? (lab.quantText?.(active) || "") : "";
    const badgeSig = [host.online, engineName, quant, active?.preset || ""].join("|");
    const badgeBox = card.querySelector(".overview-host-badges");
    if (badgeBox.dataset.sig !== badgeSig) {
      badgeBox.dataset.sig = badgeSig;
      badgeBox.replaceChildren(...[
        node("span", { className: "ov-status", textContent: host.online ? (active ? "Serving" : "Idle") : "Offline" }),
        engineName ? node("span", { className: "ov-badge", textContent: engineName }) : null,
        quant ? node("span", { className: "ov-badge", textContent: quant }) : null,
      ].filter(Boolean));
    }
    const run = overviewRun(host.host), preview = overviewPreviews.get(host.host);
    const previewArea = card.querySelector(".overview-session-preview");
    const previewBody = previewArea.querySelector("pre");
    const readingPreview = previewBody.matches(":hover") || document.activeElement === previewBody;
    if (card.dataset.previewPaused !== "true" && (!readingPreview || previewBody.textContent === "Checking live activity…")) {
      card.dataset.previewRun = run?.run_id || "";
      setOverviewText(card.querySelector(".overview-session-label"), run ? `Live · ${run.title || run.model || "Session"}` : "Live session · none running");
      const previewText = !run ? "No live session on this machine." :
        (preview?.id === run.run_id && preview.text) || run.last_line || "Waiting for live activity…";
      if (previewBody.textContent !== previewText) {
        const scrollTop = previewBody.scrollTop;
        previewBody.textContent = previewText;
        previewBody.scrollTop = scrollTop;
      }
      setOverviewText(card.querySelector(".overview-open-session"), run ? "Watch live activity" : "Browse sessions");
    }
  });
}

const overviewPreviews = new Map();
function overviewRun(host) {
  const runs = liveRunsFor(host);
  return runs.find(r => !r.synthetic) || runs.find(r => r.transcript_bytes) || runs[0] || null;
}
async function updateOverviewPreviews() {
  if (document.hidden || state.activeView !== "machines") return;
  await Promise.all((state.data?.hosts || []).map(async host => {
    const card = [...document.querySelectorAll(".overview-host")].find(el => el.dataset.host === host.host);
    if (card?.dataset.previewPaused === "true") return;
    const run = overviewRun(host.host);
    if (!run || !run.transcript_bytes) { overviewPreviews.delete(host.host); return; }
    try {
      const offset = Math.max(0, run.transcript_bytes - 16384);
      const part = await lab.request(`/run/${encodeURIComponent(run.run_id)}/transcript?offset=${offset}`);
      if (card?.dataset.previewPaused === "true" || overviewRun(host.host)?.run_id !== run.run_id) return;
      const highlights = (part.events || []).filter(event => ["text", "thinking", "tool", "result", "error"].includes(event.k));
      const chosen = highlights.length ? highlights.slice(-3) : (part.events || []).slice(-3);
      const lines = chosen.map(event => {
        const label = { text: "Message", thinking: "Thinking", tool: "Tool", result: "Result", error: "Error" }[event.k] || "Activity";
        let content = event.k === "tool" ? [event.name, event.summary].filter(Boolean).join(" · ") : event.text || event.summary || event.name || "";
        content = String(content).replace(/\x1b\[[0-9;?]*[A-Za-z]/g, "").replace(/\\n/g, " ").replace(/\\"/g, '"').replace(/\s+/g, " ").trim();
        if (content.length > 180) content = content.slice(0, 177) + "…";
        return content ? `${label}: ${content}` : "";
      }).filter(Boolean);
      overviewPreviews.set(host.host, { id: run.run_id, text: lines.join("\n\n") });
    } catch { overviewPreviews.delete(host.host); }
  }));
  renderOverviewHosts();
}
setInterval(updateOverviewPreviews, 5000);

function renderMachines() {
  const box = $("#machines");
  const hosts = state.data.hosts;
  renderOverviewHosts();
  let heading = box.querySelector(":scope > h2.machines-title");
  if (!heading) {
    heading = node("h2", { className: "machines-title" });
    box.prepend(heading);
  }
  heading.textContent = PT("Machines", "Computers");
  const cards = [...box.querySelectorAll(":scope > .machine")];
  const same = cards.length === hosts.length && hosts.every((host, index) => cards[index].dataset.host === host.host);
  if (!same) box.replaceChildren(heading, ...hosts.map(machineCard));
  const painted = box.querySelectorAll(":scope > .machine");
  hosts.forEach((host, index) => paintMachine(painted[index], host));
  const online = hosts.filter(host => host.online).length;
  const net = $("#network");
  net.title = `${online} of ${hosts.length} machines online`;
  net.replaceChildren(node("i", { className: "dot " + (online ? "on" : "off") }),
    PT(`${online}/${hosts.length} online`, `${online}/${hosts.length} ready`));
  renderFleetHealth();
  renderHealthAlerts();
}

let lastAlertsSig = "";
function renderHealthAlerts() {
  const health = state.data?.health;
  const list = $("#health-alert-list"), count = $("#health-alert-count");
  if (!list || !count) return;
  const warnings = (health?.warnings || []).filter(w => w.level === "error" || w.level === "warn");
  const sig = JSON.stringify([!!health, warnings.map(w => [w.level, w.host, w.text])]);
  if (sig === lastAlertsSig) return;
  lastAlertsSig = sig;
  count.textContent = String(warnings.length);
  count.hidden = !warnings.length;
  $("#health-alerts summary")?.setAttribute("aria-label", health ? `Health alerts: ${warnings.length} ${warnings.length === 1 ? "warning" : "warnings"}` : "Health alerts: checking");
  if (!health) list.replaceChildren(node("p", { textContent: "Host health is not available yet." }));
  else if (!warnings.length) list.replaceChildren(node("p", { textContent: "No current health warnings reported." }));
  else list.replaceChildren(...warnings.map(w => node("div", { className: "health-alert-item" },
    node("strong", { textContent: w.level === "error" ? "Needs attention" : "Warning" }),
    node("p", { textContent: w.text || `${w.host || "Host"}: health warning` }))));
}
$("#health-alert-details")?.addEventListener("click", () => {
  $("#health-alerts").open = false;
  if (history.replaceState) history.replaceState(null, "", "#machines");
  lab.navigateTo?.("machines");
  const healthDetails = $("#fleet-health details");
  if (healthDetails) {
    healthDetails.open = true;
    requestAnimationFrame(() => healthDetails.scrollIntoView({ behavior: "smooth", block: "start" }));
  }
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && $("#health-alerts")?.open) {
    $("#health-alerts").open = false;
    $("#health-alerts summary")?.focus();
  }
});

let lastHealthSig = "";
function renderFleetHealth(force) {
  const box = $("#fleet-health");
  const health = state.data?.health;
  if (!box || !health) return;
  const storage = state.data?.storage || null;
  const store = state.data?.store || null;
  const sig = JSON.stringify({
    pl: !!window.plain?.on,
    h: health,
    st: store ? [store.runs, store.scored_runs, store.telemetry_points, store.sweeps, store.postmortems, store.last_nas_backup] : null,
    vg: storage ? [storage.total_reclaimable_gib, storage.vault?.count, storage.cold_archive?.count, (storage.reclaim || []).length] : null,
  });
  if (!force && sig === lastHealthSig) return;
  lastHealthSig = sig;
  const wasOpen = box.querySelector("details")?.open || false;
  const watchOnly = lab.isWatchOnly?.();

  const warns = health.warnings || [];
  const infoCount = warns.filter(w => w.level === "info").length;

  const pills = [];
  for (const w of warns.filter(x => x.level === "error" || x.level === "warn").slice(0, 3)) {
    pills.push(node("span", { className: "hl-pill " + w.level, textContent: (w.level === "error" ? "✕ " : "⚠ ") + w.text }));
  }
  if (!pills.length) {
    pills.push(node("span", { className: "hl-pill ok", textContent: PT("All hosts healthy · firewall active", "All computers healthy") }));
  }
  if (storage && storage.total_reclaimable_gib >= 20) {
    pills.push(node("span", { className: "hl-pill info", textContent: PT(`~${storage.total_reclaimable_gib} GiB reclaimable via NAS`, `~${storage.total_reclaimable_gib} GB freeable via NAS`) }));
  }
  if (store?.initialized) {
    pills.push(node("span", { className: "hl-pill ok", textContent: `SQLite · ${store.runs} runs · ${store.telemetry_points} tele pts` }));
  }
  if (infoCount) {
    pills.push(node("span", { className: "hl-pill info", textContent: PT(`${infoCount} tuning / freshness note${infoCount === 1 ? "" : "s"}`, `${infoCount} speed tip${infoCount === 1 ? "" : "s"}`) }));
  }

  const flagTag = (ok, label, tip) => node("span", {
    className: "hl-flag " + (ok ? "on" : "off"),
    title: tip || "",
    textContent: (ok ? "✓ " : "· ") + label,
  });

  const hostCards = (health.hosts || []).map(h => {
    if (!h.online) {
      return node("div", { className: "hl-host-card" },
        node("div", { className: "hl-host-head" }, node("strong", { textContent: h.host }), node("span", { className: "hl-pill error", textContent: "Offline" })));
    }
    const d = h.disk_root || {};
    const diskWarn = typeof d.used_pct === "number" && d.used_pct >= 90;
    const lt = h.llama_tuning || {};
    return node("div", { className: "hl-host-card" },
      node("div", { className: "hl-host-head" },
        node("strong", { textContent: h.host }),
        node("span", { className: "hl-disk " + (diskWarn ? "warn" : ""), textContent: d.total_gib != null ? `Disk: ${d.free_gib} GiB free (${d.used_pct}% used)` : "Disk: —" })),
      node("div", { className: "hl-row" },
        node("span", { className: "hl-k", textContent: PT("Kernel & Power", "System Settings") }),
        node("div", { className: "hl-flags" },
          flagTag(h.firewall_on, "ufw DROP", "Incoming firewall enabled with default DROP"),
          flagTag(!h.temp_sudo, h.temp_sudo ? "temp sudo ACTIVE" : "no temp sudo"),
          h.ttm_limit_gib ? flagTag(true, `TTM ${h.ttm_limit_gib} GiB`, "Linux GPU-addressable GTT page limit") : null,
          h.cpu_governor ? flagTag(h.cpu_governor === "performance", `CPU ${h.cpu_governor}`) : null,
          h.tb_mtu != null ? flagTag(h.tb_mtu >= 65000, `TB4 MTU ${h.tb_mtu}`, "thunderbolt0 MTU (65520 recommended for 2-box RPC)") : null,
          flagTag(h.iommu_pt || h.amd_iommu_off,
            h.iommu_pt ? "iommu=pt" : (h.amd_iommu_off ? "amd_iommu=off" : "IOMMU translated"),
            "iommu=pt cuts GPU translation overhead (~10-15% prefill) while keeping USB4 DMA isolation"))),
      node("div", { className: "hl-row" },
        node("span", { className: "hl-k", textContent: PT("llama.cpp Tuning", "Engine Flags") }),
        node("div", { className: "hl-flags" },
          flagTag(lt.hip, `HIP ${lt.gpu_target || "gfx1151"}${lt.rocm ? " · ROCm " + lt.rocm : ""}`),
          flagTag(lt.rocwmma_fattn, "WMMA FlashAttn", "Native AMD WMMA FlashAttention (GGML_CUDA_FA=ON for gfx1151)"),
          flagTag(lt.hip_graphs, "HIP Graphs", "GGML_HIP_GRAPHS=ON in CMakeCache.txt"),
          flagTag(lt.hipblaslt_env, "ROCBLAS_USE_HIPBLASLT=1", "Checked live on running llama-server environment"),
          flagTag(lt.vulkan_build, "Vulkan RADV build", "Alternate ~/.local/src/llama.cpp/build-vk binary present"),
          flagTag(lt.rpc, "RPC enabled"))),
      (h.cli_tools || []).length ? node("div", { className: "hl-row" },
        node("span", { className: "hl-k", textContent: PT("Installed CLIs", "Tools Ready") }),
        node("div", { className: "hl-flags" }, ...h.cli_tools.map(t => node("span", { className: "hl-cli", textContent: t })))) : null);
  });

  const snapLine = (health.snapshots || []).map(s => {
    const age = s.age_hours == null ? "?" : s.age_hours < 24 ? `${s.age_hours.toFixed(0)}h ago` : `${(s.age_hours / 24).toFixed(1)}d ago`;
    return `${s.file} (${age}${s.stale ? " · stale" : ""})`;
  }).join(" · ");

  // Canonical Store (~/bench-data/lab.sqlite) & NAS Model Vault panel
  const storeAction = (label, action, btnCls) => {
    const b = node("button", {
      type: "button",
      className: "mini " + (btnCls || "ghost"),
      textContent: label,
      disabled: !!watchOnly,
      title: watchOnly ? "Disabled in --watch-only mode" : "",
      onclick: async () => {
        const old = b.textContent;
        b.disabled = true;
        b.textContent = "Working…";
        try {
          const res = await lab.post("/store/sync", { action });
          lab.toast?.(action === "backup" ? `Backed up ~/bench-data to ${res.target}` : `Synced ${res.counts?.runs ?? 0} runs & ${res.counts?.sweeps ?? 0} sweeps to lab.sqlite`, "ok", 3800);
          lab.start?.();
        } catch (err) {
          lab.toast?.("Store action failed: " + err.message, "error", 4200);
        } finally {
          b.disabled = !!watchOnly;
          b.textContent = old;
        }
      },
    });
    return b;
  };

  const storeCard = store ? node("div", { className: "hl-host-card" },
    node("div", { className: "hl-host-head" },
      node("strong", { textContent: PT("Canonical Store (~/bench-data)", "Central Lab Database") }),
      node("span", { className: "hl-disk", textContent: store.initialized ? `lab.sqlite · ${store.db_kb} KB` : "Not initialized yet" })),
    store.initialized ? node("div", { className: "hl-flags" },
      flagTag(true, `${store.runs} runs (${store.scored_runs} scored)`),
      flagTag(true, `${store.sweeps} sweeps`),
      flagTag(true, `${store.captures} captures`),
      flagTag(true, `${store.receipts} receipts`),
      flagTag(true, `${store.postmortems} postmortems`),
      flagTag(store.telemetry_points > 0, `${store.telemetry_points} telemetry pts`),
      flagTag(!!store.last_nas_backup, store.last_nas_backup ? `NAS backup ${store.last_nas_backup.slice(0, 10)}` : "No NAS backup yet")) : null,
    node("div", { className: "hl-actions" },
      storeAction("Sync SQLite index", "sync", "test-btn"),
      storeAction("Backup to NAS", "backup", "ghost"))) : null;

  const vaultCard = storage ? node("div", { className: "hl-host-card" },
    node("div", { className: "hl-host-head" },
      node("strong", { textContent: PT("NAS Model Vault & Reclaim", "NAS Model Storage") }),
      node("span", { className: "hl-disk", textContent: storage.vault?.disk ? `/mnt/nas: ${storage.vault.disk.free_gib} GiB free` : "/mnt/nas" })),
    node("div", { className: "hl-flags" },
      flagTag(!!storage.vault?.disk, `Vault: ${storage.vault?.count ?? 0} models`),
      flagTag(!!storage.cold_archive?.online, `Cold archive (/volume3): ${storage.cold_archive?.count ?? 0} models`),
      flagTag(storage.total_reclaimable_gib < 100, `~${storage.total_reclaimable_gib} GiB duplicates / staging`)),
    (storage.reclaim || []).length ? node("div", { className: "hl-reclaim-list" },
      ...(storage.reclaim || []).slice(0, 5).map(item => {
        const dryBtn = node("button", {
          type: "button",
          className: "mini ghost",
          textContent: "Copy CLI cmd",
          title: "Copy verified CLI reclaim command (local deletes are CLI-only after rsync --checksum)",
          onclick: () => lab.copyText?.(item.action + " --apply", dryBtn),
        });
        return node("div", { className: "hl-reclaim-row" },
          node("span", { className: "mono-cell", textContent: `${item.host} · ${item.gib} GiB` }),
          node("span", { className: "hl-rec-name", title: `${item.rel} (${item.reason}; verified_on=${item.verified_on})`, textContent: item.rel }),
          dryBtn);
      })) : null) : null;

  const details = node("details", { className: "health-bar", open: wasOpen },
    node("summary", { className: "health-summary" },
      node("span", { className: "hl-title", textContent: PT("Fleet health & tuning", "Computer Health & Speed Settings") }),
      node("span", { className: "hl-pills" }, ...pills)),
    node("div", { className: "health-body" },
      node("div", { className: "hl-grid" }, ...hostCards),
      (storeCard || vaultCard) ? node("div", { className: "hl-grid hl-store-grid" }, storeCard, vaultCard) : null,
      snapLine ? node("p", { className: "hint hl-snap", textContent: `Inventory snapshots: ${snapLine}` }) : null));
  box.replaceChildren(details);
}

// ---- live data ingestion (pushed from SSE /events, or fallback /live poller) ----------------------------------
function merge(body) {
  for (const [name, view] of Object.entries(body.hosts || {})) {
    const series = live.series[name] || (live.series[name] = []);
    let last = live.lastT[name] || 0;
    for (const p of view.series || []) if (num(p.t) && p.t > last) { series.push(p); last = p.t; }
    live.lastT[name] = last;
    while (series.length && series[0].t < last - WINDOW_S) series.shift();
  }
}

function applyLive(body) {
  if (!body) return;
  merge(body);
  live.data = body;
  live.failures = 0;
  if (state.data) {
    renderOverviewHosts();
    for (const card of $("#machines").querySelectorAll(":scope > .machine")) {
      const host = state.data.hosts.find(h => h.host === card.dataset.host);
      if (host) paintMachine(card, host);
    }
    lab.renderFleetStrip?.();
    lab.updateNavBadges?.();
  }
  lab.renderCharts?.();
  lab.onLive?.();
}

async function poll() {
  clearTimeout(live.timer);
  if (live.sseActive) return; // SSE /events is pushing live updates directly
  if (!document.hidden && state.data) {
    try {
      const known = Object.values(live.lastT);
      const since = known.length ? Math.min(...known) : null;
      const body = await lab.request("/live" + (since ? `?since=${since}` : ""));
      applyLive(body);
    } catch {
      live.failures += 1;
    }
  }
  live.timer = setTimeout(poll, document.hidden ? 15000 : 1500);
}

function setSseActive(active) {
  live.sseActive = !!active;
  if (active) clearTimeout(live.timer);
  else poll();
}

document.addEventListener("visibilitychange", () => {
  if (!document.hidden && !live.sseActive) poll();
  for (const card of $("#machines")?.children || []) {
    const h = card.dataset.host;
    if (!h || !desktopPreview[h]?.open) continue;
    if (document.hidden) detachDesktopStream(card, h);
    else attachDesktopStream(card, h);
  }
});

Object.assign(lab, {
  ledStrip, paintStrip, renderMachines, renderFleetHealth, clock, rate, num, kTok, tokLine, endLine, chip,
  STAGE_TEXT, STAGE_TITLE, pollLive: poll, applyLive, setSseActive, openHostWebUi,
});
})();
