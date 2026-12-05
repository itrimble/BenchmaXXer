"use strict";
const $ = selector => document.querySelector(selector);
const ACCENTS = ["var(--teal)", "var(--purple)", "var(--blue)", "var(--amber)"];
const STATE_LABEL = { running: "Loaded", stopped: "Available", loading: "Loading…", failed: "Failed" };
const HEADROOM = 10; // same allowance fleet.load uses; an estimate, not a measurement
const VIEWS = ["machines", "session", "telemetry", "leaderboard", "breakdown", "serving", "models", "run", "benchmarks", "judge", "regular", "showcase", "labmap"];
const PT = (tech, simple) => (window.plain ? window.plain.t(tech, simple) : tech);
const VIEW_TITLES = {
  machines: ["Overview", "Computers"],
  session: ["Live Sessions", "Watch AI Work"],
  telemetry: ["Telemetry", "Speed & Heat"],
  leaderboard: ["Leaderboard", "Rankings"],
  breakdown: ["Technical breakdown", "Technical breakdown"],
  serving: ["Serving", "One box vs every box"],
  models: ["Model Library", "AI Models"],
  run: ["Run a Model", "Try a Model"],
  benchmarks: ["Benchmarks", "Tests & Results"],
  judge: ["Blind judging", "Blind Judging"],
  regular: ["Terminal workspace", "Terminal workspace"],
  showcase: ["Showcase", "See What They Built"],
  labmap: ["Lab map", "How It's Built"],
};
const viewTitle = v => {
  const pair = VIEW_TITLES[v];
  return pair ? PT(pair[0], pair[1]) : PT("BenchmaXXer · Overview", "BenchmaXXer · Your AI Computers");
};
const NARROW_MQ = window.matchMedia("(max-width: 1200px)");

function readPref(key, fallback) {
  try {
    const val = localStorage.getItem(key);
    return val == null ? fallback : val;
  } catch {
    return fallback;
  }
}
function writePref(key, value) {
  try { localStorage.setItem(key, value); } catch { /* ignore storage errors */ }
}

const THEMES = {
  dark: { label: "Night", color: "#0b0f14", light: false },
  light: { label: "Day", color: "#edf3f4", light: true },
  industry: { label: "Industry", color: "#f2f2f3", light: true },
  "industry-dark": { label: "Industry dark", color: "#161d25", light: false },
};
function currentTheme() {
  const name = document.documentElement.dataset.theme;
  return THEMES[name] ? name : "dark";
}
function closeThemeMenu() {
  const menu = $("#theme-menu");
  const button = $("#theme-toggle");
  if (!menu || menu.hidden) return;
  menu.hidden = true;
  button?.setAttribute("aria-expanded", "false");
}
function syncThemeButton() {
  const button = $("#theme-toggle");
  if (!button) return;
  const name = currentTheme();
  const label = button.querySelector("#theme-label");
  if (label) label.textContent = THEMES[name].label;
  button.setAttribute("aria-label", `Theme: ${THEMES[name].label}`);
  button.title = `Theme: ${THEMES[name].label}`;
  const menu = $("#theme-menu");
  for (const opt of menu?.querySelectorAll("[data-theme-opt]") || []) {
    opt.setAttribute("aria-checked", opt.dataset.themeOpt === name ? "true" : "false");
  }
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", THEMES[name].color);
  syncLabMapTheme();
}
function syncLabMapTheme() {
  const frame = document.getElementById("labmap-frame");
  if (!frame) return;
  const theme = THEMES[currentTheme()].light ? "light" : "dark";
  try {
    const url = new URL(frame.src, location.origin);
    if (url.searchParams.get("theme") !== theme) frame.src = `/lab-map?theme=${theme}&t=${Date.now()}`;
  } catch { /* leave the default frame */ }
}
function applyTheme(name) {
  if (!THEMES[name]) return;
  document.documentElement.dataset.theme = name === "dark" ? "" : name;
  writePref("lab.theme", name);
  syncThemeButton();
  const frame = document.getElementById("labmap-frame");
  if (frame && frame.contentWindow) frame.src = `/lab-map?theme=${THEMES[name].light ? "light" : "dark"}&t=${Date.now()}`;
  window.lab?.renderCharts?.();
}
$("#theme-toggle")?.addEventListener("click", event => {
  const menu = $("#theme-menu");
  if (!menu) return;
  const open = menu.hidden;
  menu.hidden = !open;
  event.currentTarget.setAttribute("aria-expanded", open ? "true" : "false");
  if (open) menu.querySelector('[aria-checked="true"]')?.focus();
});
$("#theme-menu")?.addEventListener("click", event => {
  const opt = event.target.closest("[data-theme-opt]");
  if (!opt) return;
  applyTheme(opt.dataset.themeOpt);
  closeThemeMenu();
});
document.addEventListener("pointerdown", event => {
  if (!event.target.closest(".theme-wrap")) closeThemeMenu();
});
document.addEventListener("keydown", event => {
  const menu = $("#theme-menu");
  if (!menu || menu.hidden) return;
  const items = [...menu.querySelectorAll("[data-theme-opt]")];
  const index = items.indexOf(document.activeElement);
  if (event.key === "Escape") { closeThemeMenu(); $("#theme-toggle")?.focus(); }
  else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault();
    const step = event.key === "ArrowDown" ? 1 : -1;
    items[(index + step + items.length) % items.length]?.focus();
  } else if (event.key === "Tab") closeThemeMenu();
});
syncThemeButton();

const state = {
  data: null,
  drawerTab: "card",
  smoking: new Set(),
  armed: null,
  armedUntil: 0,
  armedTimer: null,
  prompts: {},
  timer: null,
  focus: null,
  model: null,
  visiblePresets: [],
  libQuery: "",
  libFilters: new Set(),
  hideAbliterated: false,
  libSort: readPref("lab.lib.sort", "loaded"),
  layoutMode: "tabs",
  sidebarPref: readPref("lab.sidebar", ""),
  sidebarCollapsed: false,
  activeView: "machines",
  benchTab: "coverage",
  promptExpanded: false,
  errors: {},
};

const renderSig = { library: "", board: "" };

function node(tag, props, ...children) {
  const item = Object.assign(document.createElement(tag), props || {});
  for (const child of children) if (child != null && child !== false) item.append(child);
  return item;
}
async function request(path, options) {
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}
const post = (path, body) => request(path, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

async function postStream(path, body, onDelta) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const ctype = response.headers.get("Content-Type") || "";
  if (!response.ok || !ctype.includes("text/event-stream") || !response.body) {
    const data = await response.json().catch(() => ({ error: `HTTP ${response.status}` }));
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    return data;
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  let donePayload = null;
  let streamError = null;
  const dispatch = block => {
    let evName = "message";
    const dataLines = [];
    for (const raw of block.split("\n")) {
      const line = raw.replace(/\r$/, "");
      if (line.startsWith("event:")) evName = line.slice(6).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
    }
    if (!dataLines.length) return;
    let parsed = null;
    try { parsed = JSON.parse(dataLines.join("\n")); } catch { return; }
    if (evName === "delta") onDelta?.(parsed);
    else if (evName === "done") donePayload = parsed;
    else if (evName === "error") streamError = new Error(parsed.error || "Stream error");
  };
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      if (block.trim()) dispatch(block);
    }
  }
  if (buf.trim()) dispatch(buf);
  if (streamError) throw streamError;
  if (donePayload == null) throw new Error("Stream ended without a final response.");
  return donePayload;
}

const pct = (used, total) => total ? Math.min(100, Math.round(100 * used / total)) : 0;
const k = ctx => ctx >= 1024 ? Math.round(ctx / 1024) + "K" : String(ctx);
const isWatchOnly = () => !!state.data?.auto?.watch_only;

function toast(message, tone = "info", durationMs = 3200) {
  const stack = $("#toast-stack");
  if (!stack || !message) return;
  const item = node("div", { className: "toast " + tone, role: tone === "error" ? "alert" : "status" },
    node("i", { className: "toast-dot" }),
    node("span", { textContent: String(message) }));
  stack.append(item);
  while (stack.childElementCount > 4) stack.firstElementChild.remove();
  setTimeout(() => {
    item.classList.add("out");
    setTimeout(() => item.remove(), 220);
  }, durationMs);
}

async function copyText(text, btn, doneLabel = "Copied") {
  const old = btn.textContent;
  try {
    await navigator.clipboard.writeText(text);
    btn.textContent = doneLabel;
    toast("Copied to clipboard", "ok", 1800);
  } catch {
    btn.textContent = "Copy failed";
    toast("Clipboard copy failed", "error", 2400);
  }
  setTimeout(() => { btn.textContent = old; }, 1400);
}

function pulseElement(el) {
  if (!el) return;
  el.classList.remove("flash");
  void el.offsetWidth;
  el.classList.add("flash");
}

function jumpToHost(hostName) {
  const run = window.lab?.runFor?.(hostName);
  if (run && run.status === "live") {
    window.lab?.openSession?.(run.run_id);
  } else {
    navigateTo("machines");
    const card = document.querySelector(`.machine[data-host="${CSS.escape(hostName)}"]`);
    if (card) {
      card.scrollIntoView({ behavior: "smooth", block: "nearest" });
      pulseElement(card);
    }
  }
}

function engineSlug(name) {
  const s = String(name || "").toLowerCase();
  if (s.includes("halogen")) return "halogen";
  if (s.includes("strixfold")) return "strixfold";
  if (s.includes("tensorfold")) return "tensorfold";
  if (s.includes("strata")) return "strata";
  if (s.includes("llama")) return "llama";
  if (s.includes("hosted") || s.includes("cloud") || s.includes("api")) return "cloud";
  return "other";
}

function inferModelFamily(name) {
  const raw = String(name || "").trim();
  if (!raw) return null;
  const clean = raw.replace(/^local\//i, "");
  const catalog = state.data?.catalog || [];
  for (const p of catalog) {
    if (p.family && (p.preset === clean || p.preset === raw || p.name === clean)) return p.family;
  }
  const s = clean.toLowerCase();
  if (s.includes("glm")) return "glm";
  if (s.includes("qwen") || s.includes("flash-next")) return "qwen";
  if (s.includes("inkling")) return "inkling";
  if (s.includes("deepseek") || s.includes("dsv41")) return "deepseek";
  if (s.includes("gemma")) return "gemma";
  if (s.includes("mellum")) return "mellum";
  return null;
}

function modelIconFor(name, sizeClass = "icon-sm") {
  const clean = String(name || "").replace(/^local\//i, "").trim();
  if (!clean) return null;
  const fam = inferModelFamily(clean);
  if (fam) {
    return node("img", {
      className: `icon ${sizeClass}`,
      src: `/assets/icon-${fam}.png`,
      alt: `${fam} logo`,
    });
  }
  return node("span", {
    className: `icon ${sizeClass} none`,
    textContent: clean[0].toUpperCase(),
    ariaHidden: "true",
  });
}

function effectiveTps(srv) {
  if (!srv) return null;
  if (typeof srv.tg_3s === "number" && Number.isFinite(srv.tg_3s) && srv.tg_3s > 0) {
    return { tps: srv.tg_3s, kind: "live", label: `${srv.tg_3s.toFixed(1)} t/s` };
  }
  if (typeof srv.gen_tps === "number" && Number.isFinite(srv.gen_tps) && srv.gen_tps > 0) {
    return { tps: srv.gen_tps, kind: "live", label: `${srv.gen_tps.toFixed(1)} t/s` };
  }
  if (typeof srv.last_request?.gen_tps === "number" && Number.isFinite(srv.last_request.gen_tps) && srv.last_request.gen_tps > 0) {
    return { tps: srv.last_request.gen_tps, kind: "last", label: `${srv.last_request.gen_tps.toFixed(1)} t/s` };
  }
  if (typeof srv.metrics_gen_avg_tps === "number" && Number.isFinite(srv.metrics_gen_avg_tps) && srv.metrics_gen_avg_tps > 0) {
    return { tps: srv.metrics_gen_avg_tps, kind: "avg", label: `${srv.metrics_gen_avg_tps.toFixed(1)} t/s` };
  }
  return null;
}

function cleanBackendLabel(backend) {
  if (!backend) return "";
  return String(backend).replace(/\bcontainer\s+[0-9a-f]{24,}\b/i, m => m.slice(0, 22));
}

function engineBadge(eng, opts = {}) {
  if (!eng) return null;
  const obj = typeof eng === "string" ? { name: eng } : eng;
  if (!obj.name) return null;
  const slug = engineSlug(obj.name);
  const parts = [obj.name];
  if (opts.showCommit && obj.commit) parts.push(String(obj.commit).slice(0, 7));
  if (opts.showBackend && obj.backend) parts.push(cleanBackendLabel(obj.backend));
  const tipParts = [obj.name];
  if (obj.commit) tipParts.push(`build ${obj.commit}`);
  if (obj.backend) tipParts.push(obj.backend);
  if (opts.note) tipParts.push(opts.note);
  return node("span", {
    className: `eng-pill eng-${slug}` + (opts.compact ? " compact" : ""),
    title: tipParts.join(" · "),
    textContent: parts.join(" · "),
  });
}

// The weight format a model runs at ("UD-IQ2_XXS", "Q8_0", "EXL3 2.9 bpw" ...), from fleet.quant_info.
function quantText(m) {
  const q = m?.quant;
  if (!q?.label) return "";
  return q.bpw && !/bpw/.test(q.label) ? `${q.label} · ${q.bpw} bpw` : q.label;
}

function quantBadge(m) {
  const text = quantText(m);
  if (!text) return null;
  return node("span", {
    className: "eng-pill compact quant-pill",
    title: "Weight quantization, from the model file name. bpw = file size × 8 ÷ parameters (an average over every tensor).",
    textContent: text,
  });
}

function modelOnHost(host, preset) {
  return (host?.models || []).find(m => m.preset === preset) || null;
}

function activeEnginesForHost(host) {
  if (!host) return [];
  const found = [];
  const seen = new Set();
  for (const m of host.models || []) {
    if (m.state === "running" && m.engine?.name) {
      const k = `${m.engine.name}@${m.port || m.preset}`;
      if (!seen.has(k)) {
        seen.add(k);
        found.push({ model: m.preset, port: m.port, engine: m.engine });
      }
    }
  }
  for (const ex of host.extra_servers || []) {
    if (ex.engine?.name) {
      const k = `${ex.engine.name}@${ex.port || ex.model}`;
      if (!seen.has(k)) {
        seen.add(k);
        found.push({ model: ex.model || ex.engine.name, port: ex.port, engine: ex.engine });
      }
    }
  }
  const liveSrvs = window.lab?.live?.data?.hosts?.[host.host]?.servers || [];
  for (const s of liveSrvs) {
    if (s.engine) {
      const k = `${s.engine}@${s.port || s.alias}`;
      if (!seen.has(k)) {
        seen.add(k);
        found.push({ model: s.alias || s.engine, port: s.port, engine: { name: s.engine, backend: s.backend, commit: s.build } });
      }
    }
  }
  return found;
}

function setRunTarget(hostName) {
  navigateTo("run");
  requestAnimationFrame(() => {
    const select = $("#machine");
    if (!select) return;
    if ([...select.options].some(option => option.value === hostName)) {
      select.value = hostName;
      select.dispatchEvent(new Event("change", { bubbles: true }));
    }
    toast(`Run target: ${hostName}`, "ok", 1600);
  });
}

// Compact sticky fleet strip (reconciled in place, updated on /catalog and /live / SSE)
function fleetChip(host, index) {
  const chip = node("button", {
    type: "button",
    className: "fleet-chip",
    style: `--accent:${ACCENTS[index % ACCENTS.length]}`,
    title: `Set ${host.host} as the run target`,
    onclick: () => setRunTarget(host.host),
  },
    node("i", { className: "dot" }),
    node("strong", { textContent: host.host }),
    node("span", { className: "f-models" }),
    node("span", { className: "f-eng" }),
    node("span", { className: "f-rate" }),
    node("span", { className: "f-metrics" }));
  chip.dataset.host = host.host;
  return chip;
}

function paintFleetChip(chip, host) {
  chip.querySelector(".dot").className = "dot " + (host.online ? "on" : "off");
  const modelsEl = chip.querySelector(".f-models");
  const engEl = chip.querySelector(".f-eng");
  const rateEl = chip.querySelector(".f-rate");
  const metricsEl = chip.querySelector(".f-metrics");
  if (!host.online) {
    modelsEl.textContent = "Offline";
    modelsEl.className = "f-models idle";
    engEl.textContent = "";
    engEl.className = "f-eng";
    rateEl.textContent = "";
    metricsEl.textContent = "";
    chip.title = `${host.host} · Offline`;
    return;
  }
  const liveView = window.lab?.live?.data?.hosts?.[host.host];
  const latest = liveView?.online ? liveView.latest : null;
  const run = window.lab?.runFor?.(host.host);
  const running = (host.models || []).filter(m => m.state === "running").map(m => m.preset);
  const activeEngs = activeEnginesForHost(host);
  const primaryEng = activeEngs[0]?.engine || null;
  const lent = (state.data.pairs || []).find(p => p.worker === host.host && p.state === "running");

  const gttUsed = latest?.gtt_used ?? host.gtt_used_gib;
  const gttTotal = latest?.gtt_total ?? host.gtt_total_gib;
  const freeG = Math.max(0, (gttTotal || 0) - (gttUsed || 0));
  const ppt = latest?.ppt != null ? Math.round(latest.ppt) : (host.ppt_w != null ? Math.round(host.ppt_w) : null);
  const edge = latest?.edge != null ? Math.round(latest.edge) : (host.edge_c != null ? Math.round(host.edge_c) : null);

  const setModelsWithIcon = (modelName, displayText, cls) => {
    const ico = modelName ? modelIconFor(modelName, "icon-xs") : null;
    modelsEl.className = cls;
    modelsEl.replaceChildren(...(ico ? [ico, node("span", { className: "f-mtxt", textContent: displayText })] : [displayText]));
  };

  let statusTitle = "Idle";
  let shownEng = primaryEng;
  const activeJobs = window.lab?.activeJobsFor?.(host) || [];
  if (activeJobs.length >= 2) {
    const firstRun = activeJobs.find(j => j.kind === "run")?.run || null;
    const primaryLabel = activeJobs[0].label;
    setModelsWithIcon(firstRun?.preset || firstRun?.model || null, `${primaryLabel} (+${activeJobs.length - 1})`, "f-models bench");
    rateEl.textContent = `${activeJobs.length} jobs`;
    rateEl.className = "f-rate live multi";
    rateEl.title = activeJobs.map(j => j.label).join("\n");
    statusTitle = `${activeJobs.length} ACTIVE JOBS: ${activeJobs.map(j => j.label).join(" + ")}`;
    if (firstRun?.synthetic) shownEng = firstRun.comfyui?.up ? { name: "ComfyUI" } : { name: "Multi" };
  } else if (run && run.status === "live") {
    const srv = run.preset ? window.lab?.serverFor?.(host.host, run.preset) : null;
    if (run.synthetic) shownEng = run.comfyui?.up ? { name: "ComfyUI", backend: run.comfyui.tree || "local :8188" } : { name: "Host GPU" };
    else if (srv?.engine) shownEng = { name: srv.engine, backend: srv.backend };
    else if (!run.preset) shownEng = { name: "Cloud" };
    const eff = effectiveTps(srv);
    const stageStr = srv?.stage === "prefill" && srv?.prompt_progress != null
      ? `pp ${Math.round(srv.prompt_progress * 100)}%`
      : eff ? eff.label : (srv?.stage || run.phase);
    const modelLabel = run.preset || run.model;
    setModelsWithIcon(modelLabel, modelLabel, "f-models bench");
    rateEl.textContent = stageStr;
    rateEl.className = "f-rate live";
    rateEl.title = eff?.kind === "avg" ? "Server-reported session average from /metrics"
      : eff?.kind === "last" ? "Last completed turn speed from server"
      : "";
    statusTitle = `LIVE ${modelLabel} (${stageStr})`;
  } else if (lent) {
    shownEng = lent.engine || { name: "llama.cpp", backend: "RPC worker" };
    setModelsWithIcon(lent.preset, `RPC → ${lent.main}`, "f-models");
    rateEl.textContent = "";
    rateEl.className = "f-rate";
    statusTitle = `RPC worker for ${lent.main}`;
  } else if (running.length) {
    setModelsWithIcon(running[0], running.join(", "), "f-models");
    rateEl.textContent = PT(`${freeG.toFixed(0)}G free`, `${freeG.toFixed(0)} GB free`);
    rateEl.className = "f-rate";
    statusTitle = running.join(", ");
  } else if (activeEngs.length) {
    setModelsWithIcon(activeEngs[0].model, activeEngs.map(a => a.model).join(", "), "f-models");
    rateEl.textContent = PT(`${freeG.toFixed(0)}G free`, `${freeG.toFixed(0)} GB free`);
    rateEl.className = "f-rate";
    statusTitle = activeEngs.map(a => `${a.model} (${a.engine.name})`).join(", ");
  } else {
    shownEng = null;
    setModelsWithIcon(null, PT("Idle", "Ready"), "f-models idle");
    rateEl.textContent = PT(`${freeG.toFixed(0)}G free`, `${freeG.toFixed(0)} GB free`);
    rateEl.className = "f-rate";
  }

  if (shownEng?.name) {
    const shownPreset = (run && run.status === "live") ? run.preset : (running[0] || activeEngs[0]?.model);
    const q = quantText(modelOnHost(host, shownPreset));
    engEl.textContent = q ? `${shownEng.name} · ${q}` : shownEng.name;
    engEl.className = `f-eng eng-${engineSlug(shownEng.name)}`;
  } else {
    engEl.textContent = "";
    engEl.className = "f-eng";
  }

  const engTip = shownEng?.name ? ` · Engine: ${shownEng.name}${shownEng.backend ? " (" + shownEng.backend + ")" : ""}` : "";
  const mParts = [];
  if (ppt != null) mParts.push(`${ppt}W`);
  if (edge != null) mParts.push(`${edge}°C`);
  metricsEl.textContent = mParts.join(" · ");
  chip.title = `${host.host} · ${statusTitle}${engTip} · GTT ${gttUsed}/${gttTotal} GiB (${freeG.toFixed(0)} free)${ppt != null ? ` · ${ppt} W` : ""}${edge != null ? ` · ${edge} °C` : ""}`;
}

function renderFleetStrip() {
  const strip = $("#fleet-strip");
  if (!strip || !state.data) return;
  const hosts = state.data.hosts || [];
  const same = strip.children.length === hosts.length
    && hosts.every((host, index) => strip.children[index].dataset.host === host.host);
  if (!same) strip.replaceChildren(...hosts.map(fleetChip));
  hosts.forEach((host, index) => paintFleetChip(strip.children[index], host));
  renderRailHosts();
  renderEnginesPanel();
  renderLibCapacity();
  renderLibrary();
  renderRunAdvisory();
}

let lastEnginesSig = "";
function renderEnginesPanel(force) {
  const box = $("#engines-panel");
  if (!box || !state.data) return;
  const engines = state.data.engines || [];
  const hosts = state.data.hosts || [];
  if (!engines.length) { box.replaceChildren(); return; }
  const sig = JSON.stringify({
    pl: !!window.plain?.on,
    q: state.libQuery.trim().toLowerCase(),
    e: engines.map(e => [e.id, Object.entries(e.hosts || {}).map(([h, v]) => [h, v.status, v.commit, v.backend, (v.running || []).map(r => r.model)])]),
  });
  if (!force && sig === lastEnginesSig) return;
  lastEnginesSig = sig;

  const statusText = info => {
    if (!info) return "—";
    if (info.status === "running") {
      const m = (info.running || []).map(r => r.model).filter(Boolean).join(", ");
      return m ? `Running · ${m}` : "Running";
    }
    if (info.status === "built") return info.backend ? `Built · ${info.backend}` : "Built";
    if (info.status === "image") return info.commit ? `Image ${info.commit}` : "Image pulled";
    if (info.status === "offline") return "Offline";
    if (info.status === "removed") return "Removed";
    return "Not installed";
  };

  const activeCount = engines.reduce((n, e) => n + (e.active?.length || 0), 0);
  const cards = engines.map(eng => {
    const isRunning = (eng.active || []).length > 0;
    const slug = engineSlug(eng.name);
    const activeFilter = state.libQuery.trim().toLowerCase() === eng.name.toLowerCase();
    const hostChips = hosts.map(h => {
      const info = eng.hosts?.[h.host];
      const st = info?.status || "not_installed";
      const cls = st === "running" ? "running" : (st === "built" || st === "image") ? "ready" : "dim";
      const commitBit = info?.commit && st !== "image" ? ` (${String(info.commit).slice(0, 7)})` : "";
      return node("div", { className: "eng-host-line " + cls, title: `${h.host}: ${statusText(info)}${commitBit}` },
        node("i", { className: "eng-dot" }),
        node("strong", { textContent: h.host }),
        node("span", { textContent: statusText(info) }));
    });
    return node("button", {
      type: "button",
      className: `eng-card eng-${slug}` + (isRunning ? " active-run" : "") + (activeFilter ? " selected" : ""),
      ariaPressed: activeFilter ? "true" : "false",
      title: `${eng.name}: ${eng.summary} (Click to filter models by ${eng.name})`,
      onclick: () => {
        const input = $("#lib-search");
        const next = activeFilter ? "" : eng.name;
        state.libQuery = next;
        if (input) input.value = next;
        renderEnginesPanel(true);
        renderLibrary(true);
      },
    },
      node("div", { className: "eng-card-head" },
        engineBadge({ name: eng.name }, { compact: true }),
        isRunning ? node("span", { className: "eng-live-tag", textContent: "ACTIVE" }) : null),
      node("div", { className: "eng-card-fmt", textContent: eng.formats }),
      node("div", { className: "eng-card-hosts" }, ...hostChips));
  });

  box.replaceChildren(
    node("div", { className: "engines-head" },
      node("strong", { textContent: PT("Inference Engines", "AI Engines Installed") }),
      node("span", { className: "muted", textContent: activeCount
        ? PT(`${activeCount} active across fleet · click an engine to filter models`, `${activeCount} running right now · click an engine to filter`)
        : PT("Detected live from /proc/<pid>/exe, source trees & Podman · click to filter", "Live check of installed AI engines · click to filter") })),
    node("div", { className: "engines-grid" }, ...cards));
}

function renderLibCapacity() {
  const box = $("#lib-capacity");
  if (!box || !state.data) return;
  const hosts = state.data.hosts || [];
  const items = hosts.map((h, i) => {
    const liveView = window.lab?.live?.data?.hosts?.[h.host];
    const latest = liveView?.online ? liveView.latest : null;
    const gpuLock = liveView?.gpu_lock || h.gpu_lock;
    const gttUsed = latest?.gtt_used ?? h.gtt_used_gib;
    const gttTotal = latest?.gtt_total ?? h.gtt_total_gib;
    const ramUsed = latest?.mem_used ?? h.ram_used_gib;
    const ramTotal = latest?.mem_total ?? h.ram_total_gib;
    const known = [gttUsed, gttTotal, ramUsed, ramTotal].every(Number.isFinite) && gttTotal > 0 && ramTotal > 0;
    const gttFree = Math.max(0, gttTotal - gttUsed);
    const ramFree = Math.max(0, ramTotal - ramUsed);
    const loaded = (h.models || []).filter(m => m.state === "running").length;
    const usedPct = ramTotal ? Math.min(100, Math.round(100 * ramUsed / ramTotal)) : 0;
    const gttPct = gttTotal ? Math.min(100, Math.round(100 * gttUsed / gttTotal)) : 0;
    const tight = h.online && known && Math.min(gttFree, ramFree) < 20;
    return node("div", { className: "cap-pill" + (tight ? " tight" : ""), style: `--accent:${ACCENTS[i % ACCENTS.length]}` },
      node("div", { className: "cap-head" },
        node("span", { className: "cap-host" },
          node("i", { className: "dot " + (h.online ? "on" : "off") }),
          node("strong", { textContent: h.host })),
        node("span", { className: "cap-loaded", textContent: h.online ? `${loaded} model${loaded === 1 ? "" : "s"} loaded` : "Offline" })),
      gpuLock?.held ? node("span", { className: "cap-meta", textContent: "GPU reserved by a workload · check before loading" }) : null,
      h.online && known
        ? node("div", { className: "cap-bars" },
            node("span", { className: "cap-meta", textContent: `RAM: ${ramFree.toFixed(1)} GiB free of ${ramTotal} GiB` }),
            node("div", { className: "cap-track", title: `RAM ${usedPct}% used` }, node("i", { className: "cap-ram", style: `width:${usedPct}%` })),
            node("span", { className: "cap-meta", textContent: `GPU-addressable memory: ${gttFree.toFixed(1)} GiB free of ${gttTotal} GiB` }),
            node("div", { className: "cap-track", title: `GPU-addressable memory ${gttPct}% used` }, node("i", { className: "cap-gtt", style: `width:${gttPct}%` })))
        : node("span", { className: "cap-meta", textContent: h.online ? "Memory information unavailable" : "Computer is offline" }));
  });
  box.replaceChildren(...items);
  renderLibDaily();
}

/* The everyday model (models/recipes.json "daily", 4 Dec 2026): which model is kept on every coding box, how many
   boxes run it right now, and a switch to pin it (the loader will not evict it; each box's router reloads it when the
   box is empty) or let boxes swap it like any other model. One box simply means a fleet of one. */
/* Benchmark batches: split one model's tasks across every box with a running queue worker (recipes.json
   benchmark.split_across_boxes, on by default). One box online gets every task. */
function renderBenchSplit() {
  const box = $("#bench-split");
  const settings = state.data?.lab_settings;
  if (!box || !settings || !settings.benchmark) return;
  const online = (state.data.hosts || []).filter(h => h.online).length;
  const split = settings.benchmark.split_across_boxes !== false;
  const toggle = node("button", { type: "button", className: "mini" + (split ? " active" : ""),
    textContent: split ? "Split across boxes: on" : "Split across boxes: off" });
  toggle.addEventListener("click", async () => {
    toggle.disabled = true;
    try {
      await post("/lab/daily", { split_across_boxes: !split });
      toast(split ? "Batches now run one model per box" : "Batches now split each model across boxes");
      await refresh();
    } catch (error) {
      toast(error.message || "Could not change the setting", "error");
    } finally { toggle.disabled = false; }
  });
  box.replaceChildren(node("strong", { textContent: "Benchmark batches: " }), toggle,
    node("small", { className: "muted", textContent: split
      ? ` Each model's tasks are dealt across every box with a running queue worker (${online} online now); one box gets them all.`
      : " Each box benchmarks a different model." }));
}

function renderLibDaily() {
  renderBenchSplit();
  const box = $("#lib-daily");
  if (!box || !state.data) return;
  const hosts = (state.data.hosts || []).filter(h => h.online);
  // The Mac's recipes.json (lab_settings) is the source of truth; box probes see a change a few seconds later.
  const daily = (state.data.lab_settings?.daily?.model ? state.data.lab_settings.daily : null)
    || hosts.map(h => h.daily).find(d => d && d.model);
  if (!daily) { box.replaceChildren(); return; }
  const running = hosts.filter(h => (h.models || []).some(m => m.preset === daily.model && m.state === "running"));
  const pinned = daily.pin_all_boxes === true;
  const toggle = node("button", { type: "button", className: "mini" + (pinned ? " active" : ""),
    textContent: pinned ? "Pinned on every box" : "Not pinned",
    title: pinned ? "Click to let boxes swap the everyday model out for another model on request."
                  : "Click to keep the everyday model loaded on every box." });
  toggle.addEventListener("click", async () => {
    toggle.disabled = true;
    try {
      await post("/lab/daily", { pin_all_boxes: !pinned });
      toast(pinned ? "Boxes may now swap the everyday model" : "Everyday model pinned on every box");
      await refresh();
    } catch (error) {
      toast(error.message || "Could not change pinning", "error");
    } finally { toggle.disabled = false; }
  });
  box.replaceChildren(
    node("strong", { textContent: "Everyday model: " }),
    node("span", { textContent: `${daily.model} · running on ${running.length} of ${hosts.length} box${hosts.length === 1 ? "" : "es"}` }),
    toggle,
    node("small", { className: "muted", textContent: hosts.length > 1
      ? " Coding requests are shared across every box that runs it; a conversation stays on its box."
      : " One box online: requests go to it." }));
}

// Instrument Rail live host micro-readouts (expanded rows + collapsed 6-segment vertical S1/S2 LED meters)
function hostRailAction(hostName) {
  jumpToHost(hostName);
}

function renderRailHosts() {
  const box = $("#rail-hosts");
  if (!box || !state.data) return;
  const hosts = state.data.hosts || [];
  const hostSig = hosts.map(h => h.host).join(",");
  if (box.dataset.hosts !== hostSig) {
    box.dataset.hosts = hostSig;
    const rows = hosts.map((h, i) => {
      const btn = node("button", {
        type: "button",
        className: "rail-host-row",
        style: `--accent:${ACCENTS[i % ACCENTS.length]}`,
        onclick: () => hostRailAction(h.host),
      },
        node("i", { className: "rh-dot" }),
        node("span", { className: "rh-name", textContent: h.host }),
        node("span", { className: "rh-val", textContent: "—" }));
      btn.dataset.host = h.host;
      return btn;
    });
    const vmeters = node("div", { className: "rail-vmeters" }, ...hosts.map((h, i) => {
      const bars = node("div", { className: "rail-vm-bars", ariaHidden: "true" });
      for (let b = 0; b < 6; b++) bars.append(node("i"));
      const short = h.host.replace(/^strix/i, "S").slice(0, 3).toUpperCase();
      const vm = node("button", {
        type: "button",
        className: "rail-vm",
        style: `--accent:${ACCENTS[i % ACCENTS.length]}`,
        ariaLabel: `${h.host} live telemetry`,
        onclick: () => hostRailAction(h.host),
      }, bars, node("span", { textContent: short }));
      vm.dataset.host = h.host;
      return vm;
    }));
    box.replaceChildren(...rows, vmeters);
  }

  hosts.forEach(host => {
    const liveView = window.lab?.live?.data?.hosts?.[host.host];
    const latest = liveView?.online ? liveView.latest : null;
    const run = window.lab?.runFor?.(host.host);
    const srv = run?.preset ? window.lab?.serverFor?.(host.host, run.preset) : null;
    const ppt = latest?.ppt != null ? Math.round(latest.ppt) : (host.ppt_w != null ? Math.round(host.ppt_w) : null);
    const edge = latest?.edge != null ? Math.round(latest.edge) : (host.edge_c != null ? Math.round(host.edge_c) : null);
    const gttUsed = latest?.gtt_used ?? host.gtt_used_gib;
    const gttTotal = latest?.gtt_total ?? host.gtt_total_gib;
    const isLive = !!(run && run.status === "live");
    const eff = effectiveTps(srv);
    const running = (host.models || []).filter(m => m.state === "running").map(m => m.preset);
    const activeEngs = activeEnginesForHost(host);
    const activeModel = isLive ? (run.preset || run.model) : (running[0] || activeEngs[0]?.model || null);

    let valText = "Offline";
    let tipText = `${host.host} · Offline`;
    if (host.online) {
      if (isLive) {
        const rateTxt = srv?.stage === "prefill" && srv?.prompt_progress != null
          ? `pp ${Math.round(srv.prompt_progress * 100)}%`
          : (eff ? eff.label : run.phase);
        valText = `${rateTxt}${ppt != null ? ` · ${ppt}W` : ""}`;
        tipText = `${host.host} · LIVE ${run.preset || run.model} · ${rateTxt} · GTT ${gttUsed}/${gttTotal}G${ppt != null ? ` · ${ppt}W` : ""}${edge != null ? ` · ${edge}°C` : ""}`;
      } else {
        valText = `${activeModel || PT("Idle", "Ready")}${ppt != null ? ` · ${ppt}W` : ""}`;
        tipText = `${host.host} · ${running.length ? running.join(", ") : (activeModel || PT("Idle", "Ready"))} · ${PT("GTT", "AI mem")} ${gttUsed}/${gttTotal}G${ppt != null ? ` · ${ppt}W` : ""}${edge != null ? ` · ${edge}°C` : ""}`;
      }
    }

    const row = box.querySelector(`.rail-host-row[data-host="${CSS.escape(host.host)}"]`);
    if (row) {
      row.classList.toggle("off", !host.online);
      row.classList.toggle("live", isLive);
      row.title = tipText;
      const valEl = row.querySelector(".rh-val");
      const ico = host.online && activeModel ? modelIconFor(activeModel, "icon-xs rh-ico") : null;
      valEl.replaceChildren(...(ico ? [ico, node("span", { textContent: valText })] : [valText]));
    }

    const vm = box.querySelector(`.rail-vm[data-host="${CSS.escape(host.host)}"]`);
    if (vm) {
      vm.dataset.tip = tipText;
      const frac = !host.online ? 0 : ppt != null ? Math.min(1, ppt / 120) : (gttTotal ? Math.min(1, gttUsed / gttTotal) : 0);
      const bars = vm.querySelectorAll(".rail-vm-bars i");
      const lit = !host.online ? 0 : Math.max(isLive ? 1 : 0, Math.round(bars.length * frac));
      bars.forEach((bar, idx) => {
        const on = idx < lit;
        bar.classList.toggle("on", on);
        bar.classList.toggle("warm", on && idx === 4);
        bar.classList.toggle("hot", on && idx >= 5);
      });
    }
  });
}

function updateNavBadges() {
  if (!state.data) return;
  const loaded = (state.data.hosts || []).reduce((sum, h) => sum + (h.models || []).filter(m => m.state === "running").length, 0);
  const loadedBadge = $("#nav-loaded-count");
  if (loadedBadge) {
    loadedBadge.textContent = String(loaded);
    loadedBadge.hidden = loaded === 0;
  }
  const artifacts = state.data.artifacts || [];
  const artBadge = $("#nav-artifact-count");
  if (artBadge) {
    artBadge.textContent = String(artifacts.length);
    artBadge.hidden = artifacts.length === 0;
  }
  const tabCount = $("#btab-outputs-count");
  if (tabCount) tabCount.textContent = String(artifacts.length);
  const capTimed = artifacts.filter(a => a.kind === "capture" && (typeof a.predicted_per_second === "number" || typeof a.prompt_per_second === "number")).length;
  const timCount = $("#btab-timings-count");
  if (timCount) timCount.textContent = String(capTimed);
  const liveRuns = (window.lab?.live?.data?.runs || []).filter(r => r.status === "live").length;
  const liveBadge = $("#nav-live-count");
  if (liveBadge) {
    liveBadge.textContent = String(liveRuns);
    liveBadge.hidden = liveRuns === 0;
  }
  syncFocusBarCounts({ session: liveRuns, models: loaded, benchmarks: artifacts.length });
}

const billions = n => n >= 1e9 ? (n / 1e9).toFixed(n >= 1e11 ? 0 : 1) + "B" : n >= 1e6 ? Math.round(n / 1e6) + "M" : "—";
// Vision and tools icons are from Lucide (ISC); see assets/lucide-LICENSE.txt.
// Icons are decorative; every badge and control also has a visible text label.
function libraryIcon(name) {
  const paths = {
    vision: ["m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21"],
    tools: ["M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.106-3.105c.32-.322.863-.22.983.218a6 6 0 0 1-8.259 7.057l-7.91 7.91a1 1 0 0 1-2.999-3l7.91-7.91a6 6 0 0 1 7.057-8.259c.438.12.54.662.219.984z"],
    loaded: ["M5 12l4 4L19 6", "M4 4h16v16H4z"],
    installed: ["M4 5h16v14H4z", "M8 9h8M8 13h5"],
    missing: ["M4 5h16v14H4z", "M8 12h8"],
    offline: ["M5 5l14 14M4 12a11 11 0 0 1 3-3M10 7a11 11 0 0 1 10 3M9 14a5 5 0 0 1 5 0M12 18h.01"],
    progress: ["M12 3a9 9 0 1 0 9 9", "M12 7v5l3 2"],
    warning: ["M12 3L2 21h20L12 3z", "M12 9v5m0 3h.01"],
    play: ["M8 5l11 7-11 7z"],
    load: ["M12 3v12m-4-4l4 4 4-4", "M4 17v3h16v-3"],
    unload: ["M12 16V4m-4 4l4-4 4 4", "M4 17v3h16v-3"],
  };
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true"); svg.classList.add("library-icon");
  if (name === "vision") {
    const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    for (const [key, value] of Object.entries({ x: 3, y: 3, width: 18, height: 18, rx: 2, ry: 2 })) rect.setAttribute(key, value);
    const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    for (const [key, value] of Object.entries({ cx: 9, cy: 9, r: 2 })) circle.setAttribute(key, value);
    svg.append(rect, circle);
  }
  for (const d of paths[name] || []) {
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path"); path.setAttribute("d", d); svg.append(path);
  }
  return svg;
}
function libraryBadge(icon, label, title) {
  return node("span", { className: "library-badge library-badge-" + icon, title }, libraryIcon(icon), label);
}
/* A model's serving recipe (models/recipes.json): what it runs with when a client sends no sampling settings, which is
   every coding client we use. card = the model card; community = a vetted published recipe; tuned = our own deviation;
   engine = no published values. */
function recipeBadge(r) {
  const s = r.sampling || {};
  const parts = [["temp", s.temperature], ["top-p", s.top_p], ["top-k", s.top_k], ["min-p", s.min_p]]
    .filter(([, v]) => v !== undefined && v !== null).map(([k, v]) => `${k} ${v}`);
  if (r.max_tokens_default) parts.push(`replies up to ${Number(r.max_tokens_default).toLocaleString()} tokens`);
  const label = { card: "Model card settings", community: "Community recipe", tuned: "Tuned settings", engine: "Engine defaults" }[r.source] || "Settings";
  const title = [`${label}${parts.length ? ": " + parts.join(", ") : ""}.`,
    r.deviations?.length ? `Deviations: ${r.deviations.join("; ")}.` : "",
    r.applied_by === "engine" ? "Applied by the engine itself." : "Applied by the server when a request sends none; a request's own settings win.",
    r.source_url ? `Source: ${r.source_url} (checked ${r.checked || "?"}).` : ""].filter(Boolean).join(" ");
  const badge = libraryBadge("tools", label, title);
  badge.classList.add("library-badge-recipe", "recipe-" + (r.source || "unknown"));
  if (!r.source_url) return badge;
  const link = node("a", { href: r.source_url, target: "_blank", rel: "noopener noreferrer", className: "recipe-link", title });
  link.append(badge);
  return link;
}

function archLine(m) {
  const a = m.arch;
  if (!a || !a.params_total) return null;
  const facts = [a.moe ? "MoE" : "Dense"];
  facts.push(a.moe && a.params_active ? `${billions(a.params_total)} total · ~${billions(a.params_active)} active weights` : `${billions(a.params_total)} parameters`);
  if (a.moe && Number.isFinite(a.experts_used) && Number.isFinite(a.experts) && a.experts > 0) facts.push(`${a.experts_used} of ${a.experts} experts`);
  return node("div", { className: "library-architecture", title: a.moe ? "GGUF tensor estimate for active weights per token: embedding lookups are excluded, and repeated layers may add computation. Authors may use a different definition." : "Parameter count from the local GGUF tensor headers; publisher totals may include other components." }, ...facts.map((fact, i) => node("span", { className: i === 0 ? "library-arch-type" : "", textContent: fact })));
}

function modelDiskSize(model) {
  return Number.isFinite(model?.bytes) && model.bytes > 0 ? `${(model.bytes / 1073741824).toFixed(1)} GiB` : "File size unknown";
}

function modelCapabilities(model, preflight, hosts) {
  const badges = [];
  const versions = (hosts || []).flatMap(h => (h.models || []).filter(m => m.preset === model.preset));
  const reported = (hosts || []).some(h => h.online && (h.models || []).some(m => m.preset === model.preset && m.state === "running" && m.vision_live === true));
  const configured = versions.some(m => m.vision === true) || model.vision === true;
  const imageBadge = libraryBadge("vision", reported ? "Image input reported" : configured ? "Image input configured" : "Image input unknown", reported
    ? "A running server reports image input enabled. This is not an image-understanding test; check each machine's status."
    : configured ? "At least one machine's preset names an image projector. The files, running server, and image understanding have not been verified by this label."
    : "No image capability is reported by the current preset or a running server. The underlying model may still support images.");
  if (!reported && !configured) imageBadge.classList.add("library-badge-unknown");
  badges.push(imageBadge);
  const recipe = versions.map(m => m.recipe).find(Boolean);
  if (recipe) badges.push(recipeBadge(recipe));
  if (preflight?.passed) badges.push(libraryBadge("tools", "Tool calls checked", `Historical preflight passed ${preflight.date || "on an unknown date"} using ${preflight.provider || "an unspecified provider"}${preflight.candidate ? ` (${preflight.candidate})` : ""}. This is not a test of the current server. ${preflight.notes || ""}`));
  return badges.length ? node("div", { className: "library-capabilities" }, ...badges) : null;
}

function modelIcon(model) {
  const fam = model.family || inferModelFamily(model.preset || model.name);
  return fam ? node("img", { className: "icon", src: `/assets/icon-${fam}.png`, alt: fam + " logo" })
             : node("span", { className: "icon none", textContent: (model.preset || model.name || "?")[0].toUpperCase(), ariaHidden: "true" });
}

function engineNote(e) {
  if (!e || !e.name) return null;
  return node("div", { className: "engine-row" },
    engineBadge(e, { compact: true }),
    node("small", { className: "engine", title: e.exe || "", textContent: `${e.commit ? e.commit.slice(0, 7) + " · " : ""}${e.backend || ""}` }));
}

function hostMemSnapshot(host) {
  const liveView = window.lab?.live?.data?.hosts?.[host.host];
  const latest = liveView?.online ? liveView.latest : null;
  const gttTotal = latest?.gtt_total ?? host.gtt_total_gib;
  const gttUsed = latest?.gtt_used ?? host.gtt_used_gib;
  const ramTotal = latest?.mem_total ?? host.ram_total_gib;
  const ramUsed = latest?.mem_used ?? host.ram_used_gib;
  return {
    gttTotal, gttUsed, gttFree: Number.isFinite(gttTotal) && Number.isFinite(gttUsed) && gttTotal > 0 ? Math.max(0, gttTotal - gttUsed) : NaN,
    ramTotal, ramUsed, ramFree: Number.isFinite(ramTotal) && Number.isFinite(ramUsed) && ramTotal > 0 ? Math.max(0, ramTotal - ramUsed) : NaN,
  };
}

function fitAllowance(model) {
  const n = model && model.mem_headroom_gib;
  return typeof n === "number" && Number.isFinite(n) ? n : HEADROOM;
}

function fitInfo(host, model) {
  if (!host || !host.online || !model || !model.present || typeof model.gib !== "number") return null;
  const mem = hostMemSnapshot(host);
  if (!Number.isFinite(mem.gttFree) || !Number.isFinite(mem.ramFree)) return null;
  const freeG = mem.gttFree;
  const freeR = mem.ramFree;
  const free = Math.min(freeG, freeR);
  const allowance = fitAllowance(model);
  const need = model.gib + allowance;
  const title = allowance > 0
    ? PT(
      `Estimate: ${model.gib} GiB weights + ${allowance} GiB allowance (~${need.toFixed(0)} GiB). Free GTT ${freeG.toFixed(1)} GiB, free RAM ${freeR.toFixed(1)} GiB.`,
      `Needs roughly ${Math.ceil(need)} GB of memory (${model.gib} GB model file + ${allowance} GB working room). This computer currently has ${Math.floor(free)} GB free.`
    )
    : model.recipe_engine === "libstrix"
      ? `Estimated vLLM GPU reservation: ${model.gib} GiB. Free GTT ${freeG.toFixed(1)} GiB, free RAM ${freeR.toFixed(1)} GiB. Not a file size or measured runtime.`
      : `Resident files ${model.gib} GiB. The 10 GiB llama.cpp allowance is not added. Free GTT ${freeG.toFixed(1)} GiB, free RAM ${freeR.toFixed(1)} GiB.`;
  if (free >= need + 10) return { ok: true, cls: "ok", text: PT(`Fits (~${Math.ceil(need)} GiB · ${Math.floor(free)} free)`, `Fits easily (~${Math.ceil(need)} GB needed · ${Math.floor(free)} GB free)`), title };
  if (free >= need) return { ok: true, cls: "tight", text: PT(`Tight (~${Math.ceil(need)} GiB · ${Math.floor(free)} free)`, `Tight fit (~${Math.ceil(need)} GB needed · ${Math.floor(free)} GB free)`), title };
  return { ok: false, cls: "no", text: PT(`Needs ~${Math.ceil(need)} GiB (${Math.floor(free)} free)`, `Too big right now (~${Math.ceil(need)} GB needed · ${Math.floor(free)} GB free)`), title };
}

function pairFitInfo(pair) {
  if (!pair || !pair.main || !pair.worker || typeof pair.gib !== "number") return null;
  const hosts = state.data?.hosts || [];
  const main = hosts.find(h => h.host === pair.main);
  const worker = hosts.find(h => h.host === pair.worker);
  if (!main?.online || !worker?.online) return null;
  const mMem = hostMemSnapshot(main);
  const wMem = hostMemSnapshot(worker);
  if (![mMem.gttFree, mMem.ramFree, wMem.gttFree, wMem.ramFree].every(Number.isFinite)) return null;
  const share = pair.gib / 2 + 2 * HEADROOM;
  const minFree = Math.min(mMem.gttFree, mMem.ramFree, wMem.gttFree, wMem.ramFree);
  const title = PT(
    `Two-box estimate: ~${Math.ceil(share)} GiB free needed on each machine (half weights + 20 GiB headroom). Lowest current free: ${Math.max(0, minFree).toFixed(1)} GiB.`,
    `Giant model split across both PCs over cable: needs ~${Math.ceil(share)} GB free on each computer. Lowest free right now: ${Math.max(0, minFree).toFixed(1)} GB.`
  );
  if (minFree >= share) return { ok: true, cls: "ok", text: PT(`Fits (~${Math.ceil(share)} GiB/box)`, `Fits across both PCs (~${Math.ceil(share)} GB each)`), title };
  return { ok: false, cls: "no", text: PT(`Needs ~${Math.ceil(share)} GiB/box (${Math.max(0, Math.floor(minFree))} min free)`, `Needs ~${Math.ceil(share)} GB per PC (${Math.max(0, Math.floor(minFree))} GB free)`), title };
}

function armAction(key) {
  clearArmed(false);
  state.armed = key;
  state.armedUntil = Date.now() + 5000;
  renderSig.library = "";
  renderLibrary();
  state.armedTimer = setInterval(() => {
    const remain = Math.ceil((state.armedUntil - Date.now()) / 1000);
    if (remain <= 0) {
      clearArmed(true);
      return;
    }
    const span = document.querySelector(`[data-arm-countdown="${CSS.escape(key)}"]`);
    if (span) span.textContent = ` (${remain}s)`;
  }, 250);
}

function clearArmed(rerender = true) {
  if (state.armedTimer) {
    clearInterval(state.armedTimer);
    state.armedTimer = null;
  }
  const had = state.armed !== null;
  state.armed = null;
  state.armedUntil = 0;
  if (rerender && had) {
    renderSig.library = "";
    renderLibrary();
  }
}

function confirmButtons(key, baseLabel, confirmLabel, baseCls, title, onConfirm) {
  const watchOnly = isWatchOnly();
  if (state.armed !== key) {
    const btn = node("button", {
      type: "button",
      className: "mini hit " + (baseCls || ""),
      textContent: baseLabel,
      title: watchOnly ? "Disabled in --watch-only mode" : (title || ""),
      disabled: watchOnly,
    });
    btn.onclick = () => armAction(key);
    return btn;
  }
  const remain = Math.max(1, Math.ceil((state.armedUntil - Date.now()) / 1000));
  const countdown = node("span", { textContent: ` (${remain}s)` });
  countdown.dataset.armCountdown = key;
  const confirm = node("button", { type: "button", className: "mini hit danger" }, confirmLabel, countdown);
  confirm.onclick = () => { clearArmed(false); onConfirm(); };
  const cancel = node("button", { type: "button", className: "mini ghost", textContent: "Cancel" });
  cancel.onclick = () => clearArmed(true);
  return node("span", { className: "confirm-group" }, confirm, cancel);
}

function selectModelToRun(hostName, preset) {
  if (state.layoutMode === "tabs") setView("run");
  const machineEl = $("#machine");
  const modelEl = $("#model");
  if (machineEl && [...machineEl.options].some(o => o.value === hostName)) {
    machineEl.value = hostName;
    renderRun();
  }
  if (modelEl && [...modelEl.options].some(o => o.value === preset)) {
    modelEl.value = preset;
    renderRun();
  }
  const runCard = $("#run");
  if (runCard) {
    runCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
    runCard.classList.remove("flash");
    void runCard.offsetWidth;
    runCard.classList.add("flash");
  }
  $("#go")?.focus({ preventScroll: true });
}

function hostCell(host, model) {
  const job = state.data.jobs[model.key];
  const working = job?.state === "working";
  const watchOnly = isWatchOnly();
  const stateText = stateName => {
    if (!window.plain?.on) return STATE_LABEL[stateName] || stateName;
    return { running: "Running", stopped: "Ready to load", loading: "Loading…", failed: "Failed" }[stateName] || stateName;
  };
  const statusKind = working || model.state === "loading" ? "progress" : !host.online ? "offline" : model.state === "failed" ? "warning" : model.state === "running" ? "loaded" : model.present ? "installed" : "missing";
  const line = node("div", { className: "line" },
    node("span", { className: "state model-state model-state-" + statusKind + " " + (working ? "working" : model.state) }, libraryIcon(statusKind),
      working ? { load: "Loading…", reload: "Reloading…", unload: "Unloading…" }[job.action] : !host.online ? "Machine offline" : model.state === "stopped" && !model.present ? "Files not on this machine" : model.state === "stopped" ? "Installed · not loaded" : stateText(model.state)));
  const btns = node("div", { className: "btns" });
  const cell = node("div", { className: "cell model-host-cell model-host-" + statusKind }, line, btns);
  if (model.ctx_mismatch && !working) {
    line.append(node("span", { className: "flag", title: `Recipe asks for ${k(model.ctx)}`, textContent: `running at ${k(model.running_ctx)}` }));
  }
  const act = (label, path, cls, extra) => {
    const button = node("button", {
      type: "button",
      className: "mini " + (cls || ""),
      textContent: label,
      title: watchOnly ? "Disabled in --watch-only mode" : "",
    });
    button.disabled = watchOnly;
    button.onclick = () => postConfirming(path, { model: model.key, ...extra }, model.key);
    return button;
  };
  if (!working && host.online && model.state === "stopped") {
    const fit = fitInfo(host, model);
    const button = act("Load", "/load");
    button.classList.add("hit");
    button.classList.add("model-load-action");
    button.onclick = () => loadModel(model.key);
    button.disabled = watchOnly || !model.present || !host.online;
    if (fit && !fit.ok && !watchOnly) button.title = fit.title;
    if (model.present && host.online) btns.append(button);
    if (fit) cell.append(node("small", { className: "fit-note " + fit.cls, textContent: `Memory estimate: ${fit.text}`, title: fit.title }));
    else if (model.present && host.online) cell.append(node("small", { className: "fit-note", textContent: "Memory estimate unavailable" }));
  } else if (!working && host.online && model.state === "running") {
    const testBtn = node("button", {
      type: "button",
      className: "mini test-btn",
      textContent: "Try model",
      title: `Select ${model.preset} on ${host.host} in ${PT("Run a Model", "Try a Model")}`,
    });
    testBtn.prepend(libraryIcon("play"));
    testBtn.onclick = () => selectModelToRun(host.host, model.preset);
    btns.append(testBtn);
    if (model.ctx_mismatch) btns.append(act("Reload", "/reload", "warn"));
    const unload = confirmButtons(model.key, "Unload", "Confirm unload", "", "Unload this running model", () => {
      postConfirming("/unload", { model: model.key, port: model.port }, model.key);
    });
    if (unload.tagName === "BUTTON") unload.prepend(libraryIcon("unload"));
    btns.append(unload);
  } else if (!working && host.online && model.state === "failed") {
    btns.append(act("Clear", "/unload", "", { port: model.port }));
  }
  if (host.online && model.state === "running") {
    cell.append(node("small", { className: "model-image-status", textContent: model.vision_live === true ? "Images: enabled by server" : model.vision_live === false ? "Images: disabled by server" : "Images: server status unknown", title: "Reported by the running server; this is not a test of image understanding." }));
    cell.append(engineNote(model.engine));
  } else if (host.online && model.state === "stopped" && model.vision === true) {
    cell.append(node("small", { className: "model-image-status", textContent: "Image projector configured", title: "The preset names an image projector. This does not confirm that the file is present or that image input works." }));
  }
  const message = state.errors?.[model.key] || job?.error;
  if (message) cell.append(node("span", { className: "err", textContent: message }));
  if (host.online && !model.present) {
    const relParts = String(model.file || "").replace(/^\/+/, "").split("/");
    const rel = relParts.length >= 2 ? `${relParts[0]}/${relParts[1]}` : null;
    const stEntry = rel ? (state.data.storage?.models || []).find(m => m.rel === rel) : null;
    const stageJob = rel ? state.data.jobs?.[`stage:${host.host}:${rel}`] : null;
    const peerHost = stEntry ? Object.keys(stEntry.on_hosts || {}).find(h => h !== host.host) : null;
    const canStage = stEntry && (peerHost || stEntry.on_vault || stEntry.on_cold);
    if (stageJob?.state === "working") {
      cell.append(node("span", { className: "stage-tag", textContent: stageJob.action === "onload" ? "Staging to NVMe…" : "Offloading to NAS…" }));
    } else if (canStage) {
      const viaPeer = Boolean(peerHost);
      const est = viaPeer ? stEntry.stage_tb4_min : stEntry.stage_nas_min;
      const srcLabel = viaPeer ? `On ${peerHost} (~${est ?? "?"}m TB4)` : (stEntry.on_vault ? `On NAS (~${est ?? "?"}m)` : `Cold archive (~${est ?? "?"}m)`);
      const stageBtn = node("button", {
        type: "button",
        className: "mini ghost",
        textContent: `Copy to ${host.host}`,
        disabled: watchOnly || !host.online,
        title: watchOnly ? "Disabled in --watch-only mode" : `Stage ${rel} onto ${host.host} NVMe`,
        onclick: async () => {
          stageBtn.disabled = true;
          stageBtn.textContent = "Staging…";
          try {
            await post("/storage/stage", { action: "onload", rel, host: host.host, source: "auto", dry_run: false });
            toast(`Staging ${rel} onto ${host.host}…`, "ok", 4000);
            refresh();
          } catch (err) {
            showError(model.key, err.message);
            stageBtn.disabled = watchOnly || !host.online;
            stageBtn.textContent = `Copy to ${host.host}`;
          }
        },
      });
      cell.append(node("div", { className: "stage-row" },
        node("span", { className: "stage-tag", textContent: srcLabel }),
        stageBtn));
    } else if (host.online) {
      cell.append(node("span", { className: "err", textContent: "Files missing on this host." }));
    }
  }
  return node("td", {}, cell);
}

// Load a model; if the server warns that Halogen would share the box, ask before loading anyway.
function loadModel(key, extra = {}) {
  return postConfirming("/load", { model: key, ...extra }, key);
}

// POST a load/reload/unload. The server answers some with a prompt to confirm (Halogen would share the box, or the
// host is marked for regular coding); ask, then send again with that flag added, so both prompts can stack.
const CONFIRMS = [
  { prefix: "HALOGEN_SHARED:", flag: "confirm_shared", title: "Halogen is running on this computer" },
  { prefix: "REGULAR_MODE:", flag: "confirm_regular", title: "This computer is marked for regular coding" },
];
const ANYWAY = { "/load": "Load anyway", "/reload": "Reload anyway", "/unload": "Unload anyway" };

function postConfirming(path, body, key) {
  return post(path, body).then(refresh, e => {
    const msg = String(e.message || "");
    const hit = CONFIRMS.find(c => msg.startsWith(c.prefix) && !body[c.flag]);
    if (hit) return confirmBox(hit.title, msg.slice(hit.prefix.length).trim(), ANYWAY[path] || "Continue",
      () => postConfirming(path, { ...body, [hit.flag]: true }, key));
    showError(key, msg);
  });
}

function confirmBox(title, message, okLabel, onOk) {
  document.querySelector(".shared-warning")?.remove();
  const box = node("div", { className: "shared-warning", role: "alertdialog", ariaLabel: title },
    node("strong", { textContent: title }),
    node("p", { textContent: message }),
    node("div", { className: "shared-warning-btns" },
      node("button", { type: "button", className: "mini", textContent: "Cancel", onclick: () => box.remove() }),
      node("button", { type: "button", className: "mini warn", textContent: okLabel,
        onclick: () => { box.remove(); onOk(); } })));
  document.body.append(box);
  box.querySelector("button")?.focus();
}

function showError(key, message) {
  state.errors = { ...state.errors, [key]: message };
  renderSig.library = "";
  renderLibrary();
  toast(`${key}: ${message}`, "error", 4800);
}

function presetRunningState(preset, hosts, pairs) {
  if (preset.boxes === 2) {
    const p = pairs.find(x => x.preset === preset.preset);
    return p?.state === "running" ? 2 : p?.state === "loading" ? 1 : 0;
  }
  let score = 0;
  for (const h of hosts) {
    const m = (h.models || []).find(x => x.preset === preset.preset);
    if (m?.state === "running") score = Math.max(score, 2);
    else if (m?.state === "loading") score = Math.max(score, 1);
  }
  return score;
}

function presetFitsNow(preset, hosts, pairs) {
  if (preset.boxes === 2) {
    const p = pairs.find(x => x.preset === preset.preset);
    if (!p) return false;
    if (p.state === "running") return true;
    const fit = pairFitInfo(p);
    return !!(fit && fit.ok);
  }
  return hosts.some(h => {
    const m = (h.models || []).find(x => x.preset === preset.preset);
    if (!m || !h.online || !m.present) return false;
    if (m.state === "running") return true;
    const fit = fitInfo(h, m);
    return !!(fit && fit.ok);
  });
}

function librarySignature(hosts, pairs) {
  return JSON.stringify({
    pl: !!window.plain?.on,
    q: state.libQuery,
    f: [...state.libFilters].sort(),
    na: state.hideAbliterated,
    s: state.libSort,
    m: state.model,
    a: state.armed,
    w: isWatchOnly(),
    e: state.errors,
    j: state.data.jobs,
    preflights: state.data.preflights,
    h: hosts.map(h => {
      const mem = hostMemSnapshot(h);
      return [
        h.host, h.online, (window.lab?.live?.data?.hosts?.[h.host]?.gpu_lock || h.gpu_lock)?.held,
        Math.floor(mem.gttFree),
        Math.floor(mem.ramFree),
        (h.models || []).map(x => [x.preset, x.state, x.port, x.present, x.ctx_mismatch, x.running_ctx, x.gib, x.bytes, x.ctx, x.boxes, x.abliterated, x.agent_ready, x.vision, x.vision_live, x.arch, x.engine?.commit]),
        (h.other || []).map(o => [o.name, o.gib]),
      ];
    }),
    p: pairs.map(p => [p.key, p.state, p.main, p.worker, p.ready, p.error, p.engine?.commit]),
  });
}

function libraryEmptyText(q) {
  if (state.libFilters.size || state.hideAbliterated) return "No models match all selected filters.";
  const eng = (state.data?.engines || []).find(item => item.name.toLowerCase() === q);
  if (!eng) return "No models match the current filter.";
  if (eng.name === "StrixFold") {
    return "StrixFold has the DeepSeek EXL3 weights and a serve script, but no library preset. This table does not start it.";
  }
  if (eng.name === "TensorFold") {
    return "TensorFold is built on these machines and has no local checkpoint, so it has no preset.";
  }
  return `No ${eng.name} preset is in the library.`;
}

function renderLibrary(force) {
  if (!state.data) return;
  const hosts = state.data.hosts;
  const pairs = state.data.pairs || [];
  const sig = librarySignature(hosts, pairs);
  if (!force && sig === renderSig.library) return;
  renderSig.library = sig;

  $("#libhead").replaceChildren(
    node("th", { scope: "col", textContent: "Model" }),
    ...hosts.map(h => node("th", { scope: "col", textContent: h.host })),
    node("th", { scope: "col", textContent: "Both machines" })
  );

  const allPresets = [];
  for (const host of hosts) for (const m of host.models) {
    const i = allPresets.findIndex(p => p.preset === m.preset);
    if (i < 0) allPresets.push(m);
    else if (!allPresets[i].present && m.present) allPresets[i] = m;
  }

  const q = state.libQuery.trim().toLowerCase();
  const filtered = allPresets.filter(p => {
    if (state.hideAbliterated && p.abliterated) return false;
    if (state.libFilters.has("loaded") && presetRunningState(p, hosts, pairs) === 0) return false;
    if (state.libFilters.has("fits") && !presetFitsNow(p, hosts, pairs)) return false;
    if (state.libFilters.has("two-box") && p.boxes !== 2) return false;
    if (state.libFilters.has("agent-ready") && !p.agent_ready) return false;
    if (state.libFilters.has("tools") && !state.data.preflights?.[p.preset]?.passed) return false;
    if (state.libFilters.has("vision") && !hosts.some(h => (h.models || []).some(m => m.preset === p.preset && (m.vision === true || (h.online && m.state === "running" && m.vision_live === true))))) return false;
    if (q) {
      const runEngs = hosts.map(h => (h.models || []).find(x => x.preset === p.preset)?.engine?.name).filter(Boolean);
      const hay = [p.preset, p.family, p.note, p.file, p.recipe_engine, ...runEngs, p.arch?.name, p.arch?.moe ? "moe" : "dense", p.vision ? "vision" : ""]
        .filter(Boolean).join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  filtered.sort((a, b) => {
    if (state.libSort === "loaded") {
      const ra = presetRunningState(a, hosts, pairs);
      const rb = presetRunningState(b, hosts, pairs);
      if (ra !== rb) return rb - ra;
      if (a.boxes !== b.boxes) return a.boxes - b.boxes;
      return (a.gib || 0) - (b.gib || 0) || a.preset.localeCompare(b.preset);
    }
    if (state.libSort === "size-asc" || state.libSort === "size-desc") {
      const aKnown = Number.isFinite(a.bytes) && a.bytes > 0, bKnown = Number.isFinite(b.bytes) && b.bytes > 0;
      if (aKnown !== bKnown) return aKnown ? -1 : 1;
      return (aKnown ? (state.libSort === "size-asc" ? a.bytes - b.bytes : b.bytes - a.bytes) : 0) || a.preset.localeCompare(b.preset);
    }
    if (state.libSort === "ctx-desc") return (b.ctx || 0) - (a.ctx || 0) || a.preset.localeCompare(b.preset);
    return a.preset.localeCompare(b.preset);
  });

  state.visiblePresets = filtered.map(p => p.preset);

  const countTag = $("#lib-count");
  if (countTag) {
    countTag.textContent = filtered.length === allPresets.length
      ? `${allPresets.length} models`
      : `${filtered.length} of ${allPresets.length}`;
  }

  const rows = [];
  if (!filtered.length) {
    const reset = node("button", {
      type: "button",
      className: "mini ghost",
      textContent: "Reset filters",
      onclick: resetLibraryFilters,
    });
    rows.push(node("tr", { className: "empty-row" },
      node("td", { colSpan: hosts.length + 2 }, libraryEmptyText(q), reset)));
  } else {
    for (const p of filtered) {
      const open = state.model === p.preset;
      const isRunning = presetRunningState(p, hosts, pairs) === 2;
      const name = node("button", {
        type: "button",
        className: "namepick",
        textContent: p.preset,
        title: "Open model details drawer",
        ariaExpanded: open ? "true" : "false",
      });
      name.onclick = event => window.openModelDrawer?.(p.preset, event.currentTarget);
      rows.push(node("tr", { className: (open ? "row-selected " : "") + (isRunning ? "row-running" : "") },
        node("td", {}, node("div", { className: "mname" }, modelIcon(p),
          node("div", { className: "library-model-info" }, name,
            node("small", { className: "library-model-spec", textContent: `${modelDiskSize(p)} · ${k(p.ctx)} recipe context`, title: p.note || "" }),
            modelCapabilities(p, state.data.preflights?.[p.preset], hosts), archLine(p),
            node("div", { className: "library-formats" },
            engineBadge({ name: p.recipe_engine || "llama.cpp" }, { compact: true, note: "Configured engine in presets.tsv" }), " ",
            quantBadge(p), " ",
            p.abliterated && node("span", {
              className: "flag abl",
              title: PT("Weights in the abliterated folder. Refusal behaviour was removed or suppressed.", "Safety refusals were removed from this copy by a third party."),
              textContent: PT("Abliterated", "Uncensored"),
            }),
            !p.agent_ready && node("span", { className: "flag dim", title: PT("Agent runs need at least 64K of context", "Short memory window (< 64K tokens); only for quick checks, not full coding tests."), textContent: PT("smoke tests only", "short chats only") }))))),
        ...hosts.map(h => {
          const m = h.models.find(x => x.preset === p.preset);
          if (m && m.boxes === 2) return node("td", {}, node("span", { className: "flag dim", textContent: m.present ? PT("needs both", "needs both PCs") : PT("not on this machine", "not installed here") }));
          return m ? hostCell(h, m) : node("td", { textContent: h.online ? "Not installed" : "—" });
        }),
        p.boxes === 2 ? pairCell(pairs.find(x => x.preset === p.preset)) : node("td", { className: "muted", textContent: "—" })));
    }
  }
  const showOther = state.libFilters.size === 0 && !q;
  $("#library").replaceChildren(...rows, ...(showOther ? otherRows(hosts) : []));
}

function resetLibraryFilters() {
  state.libQuery = "";
  state.libFilters.clear();
  state.hideAbliterated = false;
  const searchEl = $("#lib-search");
  if (searchEl) searchEl.value = "";
  syncFilterChips();
  renderEnginesPanel(true);
  renderLibrary(true);
}

function syncFilterChips() {
  document.querySelectorAll("#lib-filters .filter-chip").forEach(btn => {
    const f = btn.dataset.filter;
    const on = f === "all" ? state.libFilters.size === 0 && !state.hideAbliterated : f === "no-abl" ? state.hideAbliterated : state.libFilters.has(f);
    btn.classList.toggle("active", on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  });
}

function pairCell(pair) {
  if (!pair) return node("td", { textContent: "—" });
  const job = state.data.jobs[pair.key];
  const working = job?.state === "working";
  const watchOnly = isWatchOnly();
  const shown = working ? "working" : pair.state;
  const statusKind = working || shown === "loading" ? "progress" : shown === "running" ? "loaded" : shown === "stopped" ? "installed" : "warning";
  const line = node("div", { className: "line" }, node("span", { className: "state model-state model-state-" + statusKind + " " + (shown === "unavailable" ? "failed" : shown) },
    libraryIcon(statusKind), working ? (job.action === "load" ? "Loading…" : "Unloading…") : pair.state === "stopped" ? "Not loaded on both" : (STATE_LABEL[pair.state] || "Unavailable")));
  const btns = node("div", { className: "btns" });
  const cell = node("div", { className: "cell model-host-cell model-host-" + statusKind }, line, btns);
  if (pair.main) cell.append(node("small", { className: "muted", textContent: `serves on ${pair.main}, ${pair.worker} lends its GPU` }));
  if (pair.state === "running") cell.append(engineNote(pair.engine));
  if (pair.main && !pair.ready) line.append(node("span", { className: "flag", title: `${pair.worker} needs a firewall rule for the Thunderbolt link`, textContent: "firewall rule needed" }));
  if (!working && pair.state === "stopped") {
    const fit = pairFitInfo(pair);
    const button = node("button", {
      type: "button",
      className: "mini hit model-load-action",
      textContent: "Load on both",
      disabled: watchOnly,
      title: watchOnly ? "Disabled in --watch-only mode" : (fit?.title || ""),
    });
    button.onclick = () => loadModel(pair.key);
    const evict = node("button", { type: "button", className: "mini warn", textContent: "Review unloading both…", disabled: watchOnly,
      onclick: () => {
        const running = (state.data.hosts || []).flatMap(h => (h.models || []).filter(m => m.state === "running").map(m => `${h.host}: ${m.preset}`));
        running.push(...(state.data.pairs || []).filter(p => p.state === "running").map(p => `both machines: ${p.preset}`));
        confirmBox("Unload models on both machines?", `This unloads every other model on both machines before loading ${pair.preset}. Currently reported loaded: ${running.length ? running.join(", ") : "none"}. Machine state may change before the request is processed.`, "Unload and load", () => loadModel(pair.key, { evict: true }));
      } });
    btns.append(button, evict);
    if (fit) cell.append(node("small", { className: "fit-note " + fit.cls, textContent: fit.text, title: fit.title }));
  } else if (!working && (pair.state === "running" || pair.state === "failed")) {
    if (pair.state === "running") {
      const testBtn = node("button", {
        type: "button",
        className: "mini test-btn",
        textContent: "Try model",
        title: `Select ${pair.preset} across both machines in Run a Model`,
      });
      testBtn.prepend(libraryIcon("play"));
      testBtn.onclick = () => selectModelToRun("both", pair.preset);
      btns.append(testBtn);
    }
    btns.append(confirmButtons(pair.key, "Unload", "Confirm unload", "", "Unload this two-box model", () => {
      postConfirming("/unload", { model: pair.key }, pair.key);
    }));
  }
  const message = state.errors?.[pair.key] || job?.error || pair.error;
  if (message) cell.append(node("span", { className: "err", textContent: message }));
  return node("td", {}, cell);
}

function otherRows(hosts) {
  const seen = new Map();
  for (const h of hosts) for (const o of h.other || []) {
    if (state.hideAbliterated && o.abliterated) continue;
    const entry = seen.get(o.name) || { ...o, hosts: [] };
    entry.hosts.push(h.host);
    seen.set(o.name, entry);
  }
  if (!seen.size) return [];
  return [node("tr", {}, node("th", { colSpan: hosts.length + 2, className: "subhead", textContent: "Installed, but not servable as a chat model here" })),
    ...[...seen.values()].map(o => node("tr", { className: "other" },
      node("td", {}, node("div", { className: "mname" }, modelIcon({ family: o.family, preset: o.name }),
        node("div", {}, node("b", { textContent: o.name }), node("small", { textContent: `${o.gib} GiB` }), archLine(o),
          o.abliterated && node("span", { className: "flag abl", textContent: "Abliterated" })))),
      ...hosts.map(h => node("td", { className: "muted", textContent: o.hosts.includes(h.host) ? "Installed" : "—" })),
      node("td", { className: "muted", textContent: o.reason })))];
}

function fillSelect(select, options, keep) {
  const previous = keep ?? select.value;
  const same = select.options.length === options.length
    && options.every(([v, l], i) => select.options[i].value === v && select.options[i].textContent === l);
  if (!same) select.replaceChildren(...options.map(([value, label]) => new Option(label, value)));
  if (options.some(([value]) => value === previous)) select.value = previous;
}

function runningOn(hostName) {
  if (hostName === "both") return (state.data.pairs || []).filter(p => p.state === "running").map(p => ({ ...p, ctx_mismatch: false }));
  const host = state.data.hosts.find(h => h.host === hostName);
  return host ? host.models.filter(m => m.state === "running") : [];
}

function renderRun() {
  const hosts = state.data.hosts.filter(h => h.online);
  const machines = hosts.map(h => [h.host, `${h.host} · ${runningOn(h.host).length} loaded`]);
  if (hosts.length > 1) machines.push(["both", `Both machines (Thunderbolt) · ${runningOn("both").length} loaded`]);
  fillSelect($("#machine"), machines);
  const machine = $("#machine").value;
  const models = runningOn(machine);
  const hostObj = machine === "both" ? null : hosts.find(h => h.host === machine);
  // Every installed model on this computer, loaded ones first, so a model can be loaded from here.
  const others = hostObj ? (hostObj.models || []).filter(m => m.present && m.state !== "running") : [];
  const options = [
    ...models.map(m => [m.preset, m.preset + (m.ctx_mismatch ? ` (only ${k(m.running_ctx)} context)` : PT(" · loaded", " · ready"))]),
    ...others.map(m => [m.preset, `${m.preset} · ${m.state === "failed" ? "failed" : PT("not loaded", "load first")} (${m.gib} GB)`]),
  ];
  fillSelect($("#model"), options.length ? options : [["", "No model on this machine"]]);
  const chosen = $("#model").value;
  const chosenModel = hostObj ? (hostObj.models || []).find(m => m.preset === chosen) : null;
  renderRunLoad(hostObj, chosenModel);
  const preset = chosenModel && chosenModel.state !== "running" ? "" : chosen;
  const onBoth = preset && machine !== "both" && hosts.filter(h => runningOn(h.host).some(m => m.preset === preset));
  const watchOnly = isWatchOnly();
  const busy = state.smoking.size > 0;
  $("#go").disabled = watchOnly || !preset || busy;
  const capBtn = $("#capture-btn");
  if (capBtn) {
    capBtn.disabled = watchOnly || !preset || machine === "both" || busy;
    capBtn.title = watchOnly
      ? "Disabled in --watch-only mode"
      : machine === "both"
        ? "Capture runs against a single host's running model."
        : "Streaming 1024-token local capture with server-reported timings. Does not load a model and is not a score.";
  }
  $("#both").disabled = watchOnly || !onBoth || onBoth.length < 2 || busy;
  $("#runhint").textContent = busy
    ? "A check or capture is already in progress."
    : watchOnly
    ? "Watch-only preview: prompts and captures are disabled."
    : !preset && chosenModel ? PT(`Load ${chosenModel.preset} with the button above; Smoke test and Capture unlock when it is ready.`,
        `Load ${chosenModel.preset} with the button above; Quick check and Run & time unlock when it's ready.`)
    : !preset ? PT("Load a model in the library first.", "Go to AI Models and click Load on a computer first.")
    : machine === "both" ? PT(
        `${preset} runs on ${runningOn("both").find(m => m.preset === preset)?.main} with the other machine's GPU over Thunderbolt.`,
        `${preset} teams up both computers over their Thunderbolt cable.`
      )
    : onBoth.length < 2 ? PT(
        `To compare routing checks, load ${preset} on ${hosts.length > 1 ? "the other machine" : "a second machine"} too.`,
        `To compare quick checks, load ${preset} on both computers.`
      )
    : `${preset} is ${PT("loaded", "running")} on ${onBoth.map(h => h.host).join(" and ")}.`;
  renderRunAdvisory();
  ensureRunEmptyState();
}

// Load (or show the load in progress for) the chosen model when it is not running yet.
function renderRunLoad(host, model) {
  let box = $("#run-load");
  if (!box) {
    box = node("div", { id: "run-load", className: "run-load" });
    $("#model")?.closest("label")?.parentElement?.after(box);
  }
  if (!host || !model || model.state === "running") { box.hidden = true; box.replaceChildren(); return; }
  const job = state.data.jobs?.[model.key];
  const working = job?.state === "working";
  const watchOnly = isWatchOnly();
  const fit = fitInfo(host, model);
  const btn = node("button", {
    type: "button", className: "mini hit",
    textContent: working ? PT("Loading…", "Loading…") : PT(`Load ${model.preset} on ${host.host}`, `Load ${model.preset} on ${host.host}`),
    disabled: watchOnly || working || !host.online || (fit && !fit.ok),
    title: watchOnly ? "Disabled in --watch-only mode" : fit && !fit.ok ? fit.title : "Starts the model server; Quick check and Run & time unlock when it is ready.",
  });
  btn.onclick = () => loadModel(model.key);
  const loaded = runningOn(host.host).map(m => m.preset);
  box.hidden = false;
  box.replaceChildren(...[
    node("span", { textContent: `${model.preset} is ${model.state === "failed" ? "in a failed state" : "not loaded"} on ${host.host}.` }),
    btn,
    fit ? node("small", { className: "fit-note " + fit.cls, textContent: fit.text, title: fit.title }) : null,
    loaded.length && fit && !fit.ok ? node("small", { className: "muted", textContent: `Unload ${loaded.join(", ")} in AI Models first to free memory.` }) : null,
    job?.error ? node("small", { className: "fit-note bad", textContent: job.error }) : null].filter(Boolean));
}

function renderRunAdvisory() {
  const box = $("#run-advisory");
  if (!box || !state.data) return;
  const machine = $("#machine")?.value;
  if (!machine) { box.hidden = true; return; }
  const targetHosts = machine === "both"
    ? (state.data.hosts || []).map(h => h.host)
    : [machine];
  const busy = [];
  for (const hName of targetHosts) {
    const run = window.lab?.runFor?.(hName);
    const hostObj = (state.data.hosts || []).find(h => h.host === hName);
    if (run && run.status === "live") {
      busy.push({ host: hName, run, label: `${hName} (${run.harness || "runner"} · ${run.preset || run.model})` });
    } else if (hostObj?.gpu_lock?.held) {
      busy.push({ host: hName, run: null, label: `${hName} (GPU lock: ${hostObj.gpu_lock.owner || "busy"})` });
    }
  }
  if (!busy.length) {
    box.hidden = true;
    box.replaceChildren();
    return;
  }
  box.hidden = false;
  const firstRun = busy.find(b => b.run)?.run;
  const hasBench = busy.some(b => b.run);
  const msg = hasBench
    ? `Live benchmark active on ${busy.map(b => b.label).join(" and ")} — sending a prompt or capture will queue behind its llama-server slot.`
    : `GPU busy on ${busy.map(b => b.label).join(" and ")} — avoid starting heavy GPU jobs until the lock clears.`;
  const watchBtn = firstRun ? node("button", {
    type: "button",
    className: "mini warn",
    textContent: "Watch live session",
    onclick: () => window.lab?.openSession?.(firstRun.run_id),
  }) : null;
  box.replaceChildren(...[
    node("span", { className: "advisory-icon", textContent: "⚠", ariaHidden: "true" }),
    node("span", { className: "advisory-text", textContent: msg }),
    watchBtn,
  ].filter(Boolean));
}

function ensureRunEmptyState() {
  const res = $("#results");
  if (!res) return;
  if (res.childElementCount > 0 && !res.querySelector(".run-empty")) return;
  res.replaceChildren(node("div", { className: "run-empty" },
    node("strong", { textContent: PT("Output & live stream", "Live AI reply") }),
    node("p", { textContent: PT(
      "Run a Smoke test (96 tok routing check) or Capture (up to 1024 tok with server-reported prefill/decode timings) to stream tokens here.",
      "Click Quick check (short reply check) or Run & time (streams up to 1,024 tokens live and records exact reading & writing speeds) to watch the model answer here."
    ) })));
}

const QUEUE_WORD = {
  recording: "Recording", loading: "Loading", unloading: "Unloading", queued: "Queued",
  partial: "Partial", left: "Left", failed: "Failed", done: "Done",
};

function receiptForPreset(entry, preset) {
  const rows = (state.data.archive || []).filter(item => item.benchmark === entry.id && item.selected_model === preset);
  return rows.length ? rows[rows.length - 1] : null;
}

function artifactStatsByBenchmark() {
  const map = new Map();
  for (const item of state.data?.artifacts || []) {
    const id = item.benchmark;
    if (!id) continue;
    const stats = map.get(id) || { captures: 0, replies: 0, total: 0 };
    if (item.kind === "capture") stats.captures += 1;
    else stats.replies += 1;
    stats.total += 1;
    map.set(id, stats);
  }
  return map;
}

// "Nov 26, 3:59 PM" in the viewer's local time; "—" when a receipt has no time.
function whenText(iso) {
  const t = iso ? new Date(iso) : null;
  if (!t || Number.isNaN(t.getTime())) return "—";
  return t.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function lastCheckFor(preset) {
  let last = "";
  for (const item of state.data.archive || []) {
    if (item.selected_model === preset && (item.saved_at || "") > last) last = item.saved_at;
  }
  return last;
}

function tickMarks(item) {
  const skipped = new Set(item.skipped || []);
  const retrying = new Set(item.retrying || []);
  return node("span", { className: "ticks", title: `${item.saved} of ${item.total} saved` },
    ...state.data.benchmarks.map(entry => {
      let kind = "queued";
      if (receiptForPreset(entry, item.preset)) kind = "saved";
      else if (item.state === "recording" && item.benchmark === entry.id) kind = "recording";
      else if (retrying.has(entry.id)) kind = "retrying";
      else if (skipped.has(entry.id)) kind = "skipped";
      return node("i", { className: "tick " + kind, title: entry.title });
    }));
}

function renderBoard(force) {
  if (!state.data) return;
  const archive = state.data.archive || [];
  const auto = state.data.auto || { state: "starting", detail: "Checking the machines.", queue: [] };
  const queue = auto.queue || [];
  const tasks = state.data.benchmarks.length;

  $("#count").textContent = queue.length ? `${queue.length} models · ${tasks} tasks` : `${tasks} tasks`;
  $("#stat-models").textContent = queue.length ? `${auto.models_done || 0}/${queue.length}` : "—";
  $("#stat-saved").textContent = queue.length ? String(auto.saved || 0) : String(archive.length);
  $("#stat-site").textContent = String(archive.filter(item => item.on_site).length);
  const line = $("#auto-line");
  line.className = "auto-line " + (auto.state || "");
  line.textContent = auto.detail || "Checking the machines.";

  const board = $("#saved-board");
  if (!queue.length) {
    const emptySig = `empty:${auto.state}`;
    if (!force && renderSig.board === emptySig) return;
    renderSig.board = emptySig;
    board.replaceChildren(node("p", { className: "hint", textContent: auto.state === "starting"
      ? "Checking the machines." : "No agent-ready model is on the machines." }));
    return;
  }

  if (!state.focus || !queue.some(item => item.preset === state.focus)) {
    const pick = queue.find(item => item.state === "recording")
      || queue.find(item => item.state !== "done")
      || queue[0];
    state.focus = pick.preset;
  }
  const focus = queue.find(item => item.preset === state.focus) || queue[0];
  const artStats = artifactStatsByBenchmark();

  const sig = JSON.stringify({
    focus: focus.preset,
    task: state.task,
    q: queue.map(i => [i.preset, i.saved, i.total, i.state, i.host, i.benchmark, i.skipped, i.retrying, i.error]),
    a: archive.length,
    t: archive.length ? archive[archive.length - 1].saved_at : "",
    r: state.data.benchmarks.map(e => {
      const r = receiptForPreset(e, focus.preset);
      const st = artStats.get(e.id);
      return [e.id, r?.id, r?.on_site, st?.captures || 0, st?.replies || 0];
    }),
  });
  if (!force && sig === renderSig.board) return;
  renderSig.board = sig;

  const headers = ["#", "Task", "Status", "Saved", "Host", "Model", "Prompt hash", "Site copy"];
  const newest = (archive.map(item => item.saved_at || "").sort().pop()) || "";
  const notice = node("div", { className: "board-notice" },
    node("p", {},
      node("strong", { textContent: "This page is the routing checklist, not the coding results. " }),
      `Each check sends a task's prompt to a model and saves a short reply (96 tokens) to prove it arrives. Nothing is built `
      + `and nothing is scored. Newest check: ${whenText(newest)}. The coding runs (the games and apps each model built, `
      + `with their scores, dates and Play/Build buttons) are in Rankings and Watch AI Work.`),
    node("div", { className: "board-notice-actions" },
      node("button", { type: "button", className: "mini", textContent: "Open Rankings (games & apps)",
        onclick: () => navigateTo("leaderboard") }),
      node("button", { type: "button", className: "mini ghost", textContent: "Watch AI Work",
        onclick: () => navigateTo("session") })));
  board.replaceChildren(
    notice,
    node("div", { className: "table-scroll" },
      node("table", { className: "bench-table queue-table" },
        node("thead", {}, node("tr", {}, ...["Model", "Size", "Machine", "Progress", "Tasks", "Last check", "Status"].map(text => node("th", { scope: "col", textContent: text })))),
        node("tbody", {}, ...queue.map(item => {
          const strip = window.lab.ledStrip("progress", `${item.saved} of ${item.total} saved`, "queue", 16);
          window.lab.paintStrip(strip, item.total ? item.saved / item.total : 0, null, `${item.saved} of ${item.total} saved`, false, true);
          return node("tr", { className: item.preset === focus.preset ? "on" : "" },
            node("td", {}, node("button", { type: "button", className: "model-pick" + (item.preset === focus.preset ? " on" : ""), textContent: item.preset,
              onclick: () => { state.focus = item.preset; renderBoard(true); } })),
            node("td", { textContent: `${item.gib} GiB · ${k(item.ctx)}` }),
            node("td", { textContent: item.host || "—" }),
            node("td", {}, `${item.saved}/${item.total}`, strip),
            node("td", {}, tickMarks(item)),
            node("td", { className: "when", textContent: whenText(lastCheckFor(item.preset)) }),
            node("td", {}, node("span", { className: "status " + item.state, textContent: QUEUE_WORD[item.state] || item.state, title: item.error || "" })));
        })))),
    node("p", { className: "task-head", textContent: `Tasks · ${focus.preset} (click a task or badge to inspect its outputs)` }),
    node("div", { className: "table-scroll" },
      node("table", { className: "bench-table" },
        node("thead", {}, node("tr", {}, ...headers.map(text => node("th", { scope: "col", textContent: text })))),
        node("tbody", {}, ...state.data.benchmarks.map(entry => {
          const saved = receiptForPreset(entry, focus.preset);
          const skipped = new Set(focus.skipped || []);
          const retrying = new Set(focus.retrying || []);
          let kind = "queued", label = "Queued";
          if (saved) { kind = "saved"; label = "Saved"; }
          else if (focus.state === "recording" && focus.benchmark === entry.id) { kind = "recording"; label = "Recording"; }
          else if (retrying.has(entry.id)) { kind = "retrying"; label = "Retrying"; }
          else if (skipped.has(entry.id)) { kind = "skipped"; label = "Skipped"; }
          const st = artStats.get(entry.id);
          const openTask = () => {
            window.selectTask?.(entry.id);
            switchBenchTab("outputs", true);
            renderBoard(true);
          };
          const badge = st ? node("button", {
            type: "button",
            className: "art-badge" + (st.captures ? " cap" : ""),
            textContent: st.captures
              ? `${st.captures} capture${st.captures > 1 ? "s" : ""}` + (st.replies ? ` · ${st.replies} repl${st.replies > 1 ? "ies" : "y"}` : "")
              : `${st.replies} repl${st.replies > 1 ? "ies" : "y"}`,
            title: "Open outputs for this task",
            onclick: openTask,
          }) : null;
          return node("tr", { className: kind === "recording" ? "is-recording" : "" },
            node("td", { textContent: entry.prompt.match(/(\d+)-/)?.[1] || "" }),
            node("td", {}, node("div", { className: "task-cell" },
              node("button", {
                type: "button",
                className: "task-pick" + (entry.id === state.task ? " on" : ""),
                textContent: entry.title,
                onclick: openTask,
              }),
              badge)),
            node("td", {}, node("span", { className: "status " + kind, textContent: label })),
            node("td", { className: "when", textContent: saved ? whenText(saved.saved_at) : "—" }),
            node("td", { textContent: saved ? saved.host : (focus.host || "—") }),
            node("td", { textContent: saved ? saved.selected_model : focus.preset }),
            node("td", {}, saved ? node("code", { textContent: String(saved.prompt_sha256 || "").slice(0, 12), title: saved.prompt_sha256 || "" }) : "—"),
            node("td", { textContent: saved ? (saved.on_site ? "In the site repo" : "Lab only") : "—" }));
        })))));
}

async function showPrompt() {
  const id = $("#benchmark").value;
  const entry = state.data?.benchmarks?.find(b => b.id === id);
  const infoEl = $("#prompt-info");
  if (!id) return;
  if (!(id in state.prompts)) {
    if (infoEl) infoEl.textContent = "Loading prompt…";
    state.prompts[id] = await fetch("/prompt/" + id).then(r => r.text());
  }
  const text = state.prompts[id] || "";
  $("#preview").value = text;
  if (infoEl) {
    const num = entry?.prompt?.match(/(\d+)-/)?.[1];
    const lines = text.split("\n").length;
    const kb = (new Blob([text]).size / 1024).toFixed(1);
    const parts = [num ? `#${num} · ${id}` : id, `${kb} KB`, `${lines} lines`];
    if (entry?.fixture) parts.push(`Fixture: ${entry.fixture}`);
    infoEl.textContent = parts.join(" · ");
  }
}

function render() {
  window.lab.renderMachines?.();
  renderFleetStrip();
  updateNavBadges();
  renderLibrary();
  renderRun();
  renderBoard();
  renderRegular();
  window.renderModelDrawer?.();
  window.renderOutputs?.();
  window.renderTimings?.();
  window.renderLeaderboard?.();
  const autoState = state.data.auto?.state;
  const active = (state.data.auto?.active || []).length > 0;
  const live = active || ["starting", "loading", "recording", "failed", "unloading", "waiting", "paused"].includes(autoState);
  const busy = state.smoking.size || Object.values(state.data.jobs).some(j => j.state === "working")
    || state.data.hosts.some(h => h.models.some(m => m.state === "loading"));
  clearTimeout(state.timer);
  const gap = document.hidden ? 15000 : live ? 5000 : busy ? 3000 : 15000;
  state.timer = setTimeout(refresh, gap);
}

function renderRegular() {
  const cards = state.data.hosts.map(host => {
    const models = host.online ? host.models.filter(m => m.state === "running" && Number.isInteger(m.port)) : [];
    const status = host.online ? (host.mode === "regular" ? "Marked regular" : host.mode === "bench" ? "Marked benchmark" : "Mode not set") : "Offline";
    const content = !host.online ? [node("p", { className: "hint", textContent: "Model status unavailable." })]
      : models.length ? models.map(m => node("p", {}, node("b", { textContent: m.preset }), " · ", node("code", { textContent: `http://127.0.0.1:${m.port}/v1` })))
      : [node("p", { className: "hint", textContent: "No running llama-server model reported." })];
    return node("div", { className: "regular-host" }, node("h3", { textContent: host.host }), node("span", { className: "hint", textContent: status }), ...content);
  });
  const box = $("#regular-hosts");
  if (box) box.replaceChildren(...cards);
}

async function refresh() {
  try {
    const first = !state.data;
    state.data = await request("/catalog");
    if (first) {
      fillSelect($("#benchmark"), state.data.benchmarks.map(b => {
        const num = b.prompt.match(/(\d+)-/)?.[1];
        return [b.id, num ? `${num} · ${b.title}` : b.title];
      }));
      showPrompt();
    }
    render();
    if (first && location.hash) {
      const hashView = location.hash.slice(1);
      if (VIEWS.includes(hashView)) {
        if (state.layoutMode === "tabs") setView(hashView);
        else requestAnimationFrame(() => document.getElementById(hashView)?.scrollIntoView());
      }
    }
  } catch (error) {
    $("#network").replaceChildren(node("i", { className: "dot off" }), error.message);
    clearTimeout(state.timer);
    state.timer = setTimeout(refresh, 10000);
  }
}

function receipt(result, index) {
  if (result.error) return node("div", { className: "receipt fail" }, node("b", { textContent: result.host }), result.error);
  const note = result.archived
    ? (result.on_site ? "Saved. A copy is in the site repo." : "Saved in the lab. The site copy did not land.")
    : (result.archive_error || "Not saved.");
  const openBtn = result.artifact ? node("button", {
    type: "button",
    className: "mini ghost",
    textContent: "Open in Outputs",
    onclick: () => window.openArtifact?.({ id: result.artifact, benchmark: result.benchmark }),
  }) : null;
  return node("div", { className: "receipt", style: `--accent:${ACCENTS[index % ACCENTS.length]}` },
    node("div", { className: "receipt-head" },
      node("b", { textContent: `${result.host} · ${result.returned_model}` }),
      result.elapsedText ? node("small", { className: "muted", textContent: result.elapsedText }) : null),
    node("code", { textContent: `${result.benchmark} · prompt sha256 ${result.prompt_sha256}` }),
    node("p", { textContent: result.response }),
    node("div", { className: "receipt-foot" },
      node("p", { className: "hint", textContent: note }),
      openBtn));
}

function startStreamBox(label) {
  const started = performance.now();
  const elapsed = node("span", { className: "elapsed", textContent: "0.0s" });
  const thinkPre = node("pre", { className: "stream-preview think", hidden: true });
  const textPre = node("pre", { className: "stream-preview", hidden: true });
  const box = node("div", { className: "run-pending-wrap" },
    node("div", { className: "run-pending" }, node("i", { className: "spin" }), node("span", { textContent: label }), elapsed),
    thinkPre,
    textPre);
  $("#results").replaceChildren(box);
  const interval = setInterval(() => {
    elapsed.textContent = `${((performance.now() - started) / 1000).toFixed(1)}s`;
  }, 100);
  return {
    append(ev) {
      const target = ev.kind === "thinking" ? thinkPre : textPre;
      if (target.hidden) target.hidden = false;
      target.textContent += ev.text || "";
      target.scrollTop = target.scrollHeight;
    },
    stop() {
      clearInterval(interval);
      return `${((performance.now() - started) / 1000).toFixed(1)}s`;
    },
  };
}

async function smoke(hostNames) {
  const preset = $("#model").value, benchmark = $("#benchmark").value;
  hostNames.forEach(h => state.smoking.add(h));
  render();
  const ui = startStreamBox(`Smoke test (streaming): ${preset} on ${hostNames.join(" and ")}…`);
  let results;
  if (hostNames.length === 1) {
    const host = hostNames[0];
    try {
      const r = await postStream("/smoke/stream", { benchmark, model: `${host}/${preset}` }, ev => ui.append(ev));
      results = [host === "both"
        ? { ...r, archiveHost: r.host, host: `${r.host} + ${runningOn("both").find(m => m.preset === preset)?.worker} GPU` }
        : { ...r, archiveHost: r.host }];
    } catch (error) {
      results = [{ host, error: error.message }];
    }
  } else {
    results = await Promise.all(hostNames.map(host => post("/smoke", { benchmark, model: `${host}/${preset}` })
      .then(r => ({ ...r, archiveHost: r.host }))
      .catch(error => ({ host, error: error.message }))));
  }
  const elapsedText = ui.stop();
  hostNames.forEach(h => state.smoking.delete(h));
  $("#results").replaceChildren(...results.map((r, i) => receipt(
    { ...r, elapsedText },
    Math.max(0, state.data.hosts.findIndex(h => h.host === (r.archiveHost || r.host || hostNames[i])))
  )));
  refresh();
}

async function runCaptureFromPanel() {
  const host = $("#machine").value;
  const preset = $("#model").value;
  const benchmark = $("#benchmark").value;
  if (!host || host === "both" || !preset || !benchmark) return;
  state.smoking.add(host);
  render();
  const ui = startStreamBox(`Streaming up to 1024 tokens from ${preset} on ${host}…`);
  try {
    const record = await postStream("/capture/stream", { benchmark, model: `${host}/${preset}` }, ev => ui.append(ev));
    const elapsedText = ui.stop();
    const summary = { ...record };
    delete summary.output;
    state.data.artifacts = [summary, ...(state.data.artifacts || []).filter(item => item.id !== record.id)];
    const pre = typeof record.prompt_per_second === "number" ? `${record.prompt_per_second.toLocaleString(undefined, { maximumFractionDigits: 3 })} t/s` : "—";
    const dec = typeof record.predicted_per_second === "number" ? `${record.predicted_per_second.toLocaleString(undefined, { maximumFractionDigits: 3 })} t/s` : "—";
    const openBtn = node("button", {
      type: "button",
      className: "mini test-btn",
      textContent: "Open in Outputs",
      onclick: () => window.openArtifact?.(record),
    });
    const hostIndex = Math.max(0, state.data.hosts.findIndex(h => h.host === host));
    $("#results").replaceChildren(node("div", { className: "receipt", style: `--accent:${ACCENTS[hostIndex % ACCENTS.length]}` },
      node("div", { className: "receipt-head" },
        node("b", { textContent: `${host} · ${record.returned_model} · capture` }),
        node("small", { className: "muted", textContent: elapsedText })),
      node("code", { textContent: `Prefill ${pre} · Decode ${dec} (server timings; not a score)` }),
      node("p", { textContent: record.output }),
      node("div", { className: "receipt-foot" },
        node("p", { className: "hint", textContent: "Saved locally in artifacts/. Not copied to the public site." }),
        openBtn)));
  } catch (error) {
    ui.stop();
    $("#results").replaceChildren(receipt({ host, error: error.message }, 0));
  }
  state.smoking.delete(host);
  render();
}

// Layout mode & navigation (All sections vs Focused view + Benchmarks tabs)
const navLinks = () => [...document.querySelectorAll("nav a[data-view]")];
const FOCUS_LABELS = {
  machines: ["Overview", "Computers"],
  session: ["Live session", "Watch AI Work"],
  telemetry: ["Telemetry", "Speed & Heat"],
  leaderboard: ["Leaderboard", "Rankings"],
  breakdown: ["Technical breakdown", "Technical breakdown"],
  serving: ["Serving", "One box vs every box"],
  models: ["Models", "AI Models"],
  run: ["Run a model", "Try a Model"],
  benchmarks: ["Benchmarks", "Tests & Results"],
  judge: ["Blind judging", "Blind Judging"],
  regular: ["Terminal workspace", "Terminal workspace"],
  showcase: ["Showcase", "See What They Built"],
  labmap: ["Lab map", "How It's Built"],
};

// v5 navigation: six primary tabs, one contextual row of section tabs.
const NAV_GROUPS = {
  lab: { label: "Lab", default: "machines", views: ["machines", "session", "telemetry", "labmap"] },
  models: { label: "AI Models", default: "models", views: ["models", "run"] },
  code: { label: "Code", default: "regular", views: ["regular"] },
  tests: { label: "Tests", default: "benchmarks", views: ["benchmarks", "judge"] },
  rankings: { label: "Rankings", default: "leaderboard", views: ["leaderboard", "breakdown", "serving"] },
  showcase: { label: "See What They Built", default: "showcase", views: ["showcase"] },
};

function groupForView(view) {
  return Object.keys(NAV_GROUPS).find(key => NAV_GROUPS[key].views.includes(view)) || "lab";
}

function buildSubnav(view = state.activeView) {
  const bar = $("#subnav");
  if (!bar) return;
  const groupKey = groupForView(view);
  const group = NAV_GROUPS[groupKey];
  bar.dataset.group = groupKey;
  if (bar.dataset.builtFor !== groupKey) {
    bar.dataset.builtFor = groupKey;
    bar.replaceChildren(...group.views.map(v => {
      const pair = FOCUS_LABELS[v] || [v, v];
      const link = node("a", { href: "#" + v, textContent: PT(pair[0], pair[1]) });
      link.dataset.view = v;
      link.addEventListener("click", event => {
        event.preventDefault();
        if (history.replaceState) history.replaceState(null, "", "#" + v);
        navigateTo(v);
      });
      return link;
    }));
  } else {
    bar.querySelectorAll("a[data-view]").forEach(link => {
      const pair = FOCUS_LABELS[link.dataset.view] || [link.dataset.view, link.dataset.view];
      link.textContent = PT(pair[0], pair[1]);
    });
  }
  bar.querySelectorAll("a[data-view]").forEach(link => {
    const on = link.dataset.view === view;
    link.classList.toggle("active", on);
    if (on) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
}

function syncPrimaryNav(view) {
  const groupKey = groupForView(view);
  document.querySelectorAll(".primary-nav a[data-group]").forEach(link => {
    const on = link.dataset.group === groupKey;
    link.classList.toggle("active", on);
    if (on) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
}

function focusHint() {
  return PT(`Focused view · showing 1 of ${VIEWS.length} sections`, `Single view · showing 1 of ${VIEWS.length} areas`);
}

function buildFocusBar() {
  const bar = $("#focus-bar");
  if (!bar) return;
  const tabs = node("div", { className: "focus-tabs" }, ...VIEWS.map((view, idx) => {
    const count = node("span", { className: "focus-pill" + (view === "session" ? " live" : ""), hidden: true });
    count.dataset.focusCount = view;
    const pair = FOCUS_LABELS[view] || [view, view];
    const lbl = node("span", { className: "focus-tab-label", textContent: PT(pair[0], pair[1]) });
    const btn = node("button", {
      type: "button",
      role: "tab",
      id: "ftab-" + view,
      className: "focus-tab",
      ariaSelected: "false",
      ariaControls: view,
      tabIndex: -1,
      onclick: () => {
        if (history.replaceState) history.replaceState(null, "", "#" + view);
        navigateTo(view);
      },
    },
      lbl,
      count,
      node("kbd", { textContent: String(idx + 1) }));
    btn.dataset.focusView = view;
    btn.setAttribute("aria-controls", view);
    return btn;
  }));
  const hint = node("span", { className: "focus-hint", textContent: focusHint() });
  bar.replaceChildren(tabs, hint);
}

function syncFocusBarLabels() {
  const bar = $("#focus-bar");
  if (!bar) return;
  bar.querySelectorAll(".focus-tab").forEach(btn => {
    const pair = FOCUS_LABELS[btn.dataset.focusView];
    const lbl = btn.querySelector(".focus-tab-label");
    if (pair && lbl) lbl.textContent = PT(pair[0], pair[1]);
  });
  const hint = bar.querySelector(".focus-hint");
  if (hint) hint.textContent = focusHint();
}

function syncFocusBarCounts(counts) {
  const bar = $("#focus-bar");
  if (!bar) return;
  for (const [view, n] of Object.entries(counts || {})) {
    const pill = bar.querySelector(`[data-focus-count="${view}"]`);
    if (pill) {
      pill.textContent = String(n);
      pill.hidden = !n;
    }
  }
}

function setNavActive(view) {
  navLinks().forEach(a => a.classList.toggle("active", a.dataset.view === view));
  syncPrimaryNav(view);
  buildSubnav(view);
  const bar = $("#focus-bar");
  if (bar) {
    bar.querySelectorAll(".focus-tab").forEach(btn => {
      const on = btn.dataset.focusView === view;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
      btn.tabIndex = on ? 0 : -1;
    });
  }
  const titleEl = $("#page-title");
  if (titleEl && VIEW_TITLES[view]) {
    titleEl.textContent = viewTitle(view);
  }
}

function applyLayout() {
  const focused = state.layoutMode === "tabs";
  document.body.classList.toggle("layout-tabs", focused);
  document.body.dataset.focusView = focused ? state.activeView : "";

  const focusBar = $("#focus-bar");
  if (focusBar) focusBar.hidden = true;

  const map = {
    machines: $("#machines"),
    overviewSummary: $("#overview-summary"),
    fleetHealth: $("#fleet-health"),
    session: $("#session"),
    telemetry: $("#telemetry"),
    leaderboard: $("#leaderboard"),
    breakdown: $("#breakdown"),
    serving: $("#serving"),
    workspace: $(".split"),
    models: $("#models"),
    run: $("#run"),
    benchmarks: $("#benchmarks"),
    judge: $("#judge"),
    regular: $("#regular"),
    showcase: $("#showcase"),
    labmap: $("#labmap"),
  };

  if (!focused) {
    Object.values(map).forEach(el => el?.removeAttribute("data-view-hidden"));
  } else {
    const v = state.activeView;
    map.machines?.setAttribute("data-view-hidden", v === "machines" ? "false" : "true");
    map.overviewSummary?.setAttribute("data-view-hidden", v === "machines" ? "false" : "true");
    map.fleetHealth?.setAttribute("data-view-hidden", v === "machines" ? "false" : "true");
    map.session?.setAttribute("data-view-hidden", v === "session" ? "false" : "true");
    map.telemetry?.setAttribute("data-view-hidden", v === "telemetry" ? "false" : "true");
    map.leaderboard?.setAttribute("data-view-hidden", v === "leaderboard" ? "false" : "true");
    map.breakdown?.setAttribute("data-view-hidden", v === "breakdown" ? "false" : "true");
    map.serving?.setAttribute("data-view-hidden", v === "serving" ? "false" : "true");
    map.workspace?.setAttribute("data-view-hidden", (v === "models" || v === "run") ? "false" : "true");
    map.models?.setAttribute("data-view-hidden", v === "models" ? "false" : "true");
    map.run?.setAttribute("data-view-hidden", v === "run" ? "false" : "true");
    map.benchmarks?.setAttribute("data-view-hidden", v === "benchmarks" ? "false" : "true");
    map.judge?.setAttribute("data-view-hidden", v === "judge" ? "false" : "true");
    map.regular?.setAttribute("data-view-hidden", v === "regular" ? "false" : "true");
    map.showcase?.setAttribute("data-view-hidden", v === "showcase" ? "false" : "true");
    map.labmap?.setAttribute("data-view-hidden", v === "labmap" ? "false" : "true");
  }
  setNavActive(state.activeView);
}

function setView(view) {
  if (!VIEWS.includes(view)) return;
  state.activeView = view;
  applyLayout();
  if (view === "telemetry") requestAnimationFrame(() => window.lab?.renderCharts?.());
  if (view === "breakdown") requestAnimationFrame(() => window.renderBreakdown?.());
  if (view === "serving") requestAnimationFrame(() => window.renderServing?.());
}

function navigateTo(view) {
  if (!VIEWS.includes(view)) return;
  state.activeView = view;
  if (history.replaceState && location.hash.slice(1) !== view) history.replaceState(null, "", "#" + view);
  if (state.layoutMode === "tabs") {
    applyLayout();
    window.scrollTo({ top: 0, behavior: "smooth" });
    if (view === "telemetry") requestAnimationFrame(() => window.lab?.renderCharts?.());
    if (view === "breakdown") requestAnimationFrame(() => window.renderBreakdown?.());
    if (view === "serving") requestAnimationFrame(() => window.renderServing?.());
  } else {
    setNavActive(view);
    (view === "machines" ? $("#overview-summary") : document.getElementById(view))?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

const guideContent = $("#overview-guide-content"), guideToggle = $("#overview-guide-toggle");
function setGuideOpen(open) {
  if (!guideContent || !guideToggle) return;
  guideContent.hidden = !open;
  guideToggle.setAttribute("aria-expanded", String(open));
  guideToggle.textContent = open ? "Hide guide" : "Show guide";
}
setGuideOpen(readPref("lab.guide.v1", "open") !== "hidden");
guideToggle?.addEventListener("click", () => {
  const open = guideContent.hidden;
  setGuideOpen(open);
  writePref("lab.guide.v1", open ? "open" : "hidden");
});

document.querySelectorAll("[data-overview-view]").forEach(button => button.addEventListener("click", () => {
  const view = button.dataset.overviewView;
  if (history.replaceState) history.replaceState(null, "", "#" + view);
  navigateTo(view);
}));
$("#overview-details-toggle")?.addEventListener("click", event => {
  const expanded = $("#machines").classList.toggle("overview-details-closed") === false;
  event.currentTarget.setAttribute("aria-expanded", String(expanded));
  event.currentTarget.textContent = expanded ? "Hide machine details" : "Show machine details";
});

function switchBenchTab(tab, scrollIntoView) {
  const next = (tab === "outputs" || tab === "timings") ? tab : "coverage";
  state.benchTab = next;
  const tabs = [
    ["coverage", "#btab-coverage", "#saved-board"],
    ["outputs", "#btab-outputs", "#output-library"],
    ["timings", "#btab-timings", "#capture-timings"],
  ];
  let activePanel = null;
  for (const [key, btnSel, panelSel] of tabs) {
    const on = next === key;
    const btn = $(btnSel);
    const panel = $(panelSel);
    btn?.classList.toggle("active", on);
    btn?.setAttribute("aria-selected", on ? "true" : "false");
    if (btn) btn.tabIndex = on ? 0 : -1;
    if (panel) panel.hidden = !on;
    if (on) activePanel = panel;
  }
  if (next === "timings") window.renderTimings?.(true);
  if (scrollIntoView) {
    if (state.layoutMode === "tabs" && state.activeView !== "benchmarks") setView("benchmarks");
    requestAnimationFrame(() => activePanel?.scrollIntoView({ behavior: "smooth", block: "start" }));
  }
}

let scrollRaf = 0;
function updateNavOnScroll() {
  scrollRaf = 0;
  if (state.layoutMode === "tabs") return;
  const anchor = 110;
  const sections = [
    ["machines", $("#overview-summary")],
    ["session", $("#session")],
    ["telemetry", $("#telemetry")],
    ["leaderboard", $("#leaderboard")],
    ["models", $("#models")],
    ["run", $("#run")],
    ["benchmarks", $("#benchmarks")],
    ["judge", $("#judge")],
    ["regular", $("#regular")],
  ].filter(([, el]) => el && el.getAttribute("data-view-hidden") !== "true");
  let active = "machines";
  for (const [id, el] of sections) {
    if (el.getBoundingClientRect().top <= anchor) active = id;
  }
  state.activeView = active;
  setNavActive(active);
}
window.addEventListener("scroll", () => {
  if (!scrollRaf) scrollRaf = requestAnimationFrame(updateNavOnScroll);
}, { passive: true });

$("#runform").addEventListener("submit", event => { event.preventDefault(); smoke([$("#machine").value]); });
$("#capture-btn")?.addEventListener("click", runCaptureFromPanel);
$("#both").addEventListener("click", () => {
  const preset = $("#model").value;
  smoke(state.data.hosts.filter(h => runningOn(h.host).some(m => m.preset === preset)).map(h => h.host));
});
$("#machine").addEventListener("change", renderRun);
$("#model").addEventListener("change", renderRun);
$("#benchmark").addEventListener("change", showPrompt);

$("#prompt-expand")?.addEventListener("click", event => {
  state.promptExpanded = !state.promptExpanded;
  const preview = $("#preview");
  preview.classList.toggle("expanded", state.promptExpanded);
  preview.rows = state.promptExpanded ? 18 : 6;
  event.currentTarget.textContent = state.promptExpanded ? "Collapse" : "Expand";
  event.currentTarget.setAttribute("aria-expanded", state.promptExpanded ? "true" : "false");
});
$("#prompt-copy")?.addEventListener("click", event => {
  copyText($("#preview").value || "", event.currentTarget);
});

$("#lib-search")?.addEventListener("input", event => {
  state.libQuery = event.target.value;
  renderEnginesPanel(true);
  renderLibrary(true);
});
const sortEl = $("#lib-sort");
if (sortEl) {
  sortEl.value = state.libSort;
  sortEl.addEventListener("change", event => {
    state.libSort = event.target.value;
    writePref("lab.lib.sort", state.libSort);
    renderLibrary(true);
  });
}
const libraryDensity = $("#lib-density");
function setLibraryDensity(value) {
  const density = ["comfortable", "compact", "list"].includes(value) ? value : "comfortable";
  const models = $("#models");
  if (models) models.dataset.libraryDensity = density;
  libraryDensity?.querySelectorAll("button[data-density]").forEach(button => {
    button.setAttribute("aria-pressed", String(button.dataset.density === density));
  });
  writePref("lab.lib.density", density);
}
if (libraryDensity) {
  setLibraryDensity(readPref("lab.lib.density", "comfortable"));
  libraryDensity.addEventListener("click", event => {
    const button = event.target.closest("button[data-density]");
    if (button && libraryDensity.contains(button)) setLibraryDensity(button.dataset.density);
  });
}
document.querySelectorAll("#lib-filters .filter-chip").forEach(btn => {
  btn.addEventListener("click", () => {
    const f = btn.dataset.filter;
    if (f === "no-abl") {
      state.hideAbliterated = !state.hideAbliterated;
    } else if (f === "all") {
      state.libFilters.clear();
      state.hideAbliterated = false;
    } else {
      if (state.libFilters.has(f)) state.libFilters.delete(f);
      else state.libFilters.add(f);
    }
    syncFilterChips();
    renderLibrary(true);
  });
});

$("#btab-coverage")?.addEventListener("click", () => switchBenchTab("coverage", false));
$("#btab-outputs")?.addEventListener("click", () => switchBenchTab("outputs", false));
$("#btab-timings")?.addEventListener("click", () => switchBenchTab("timings", false));

document.querySelectorAll(".primary-nav a[data-group]").forEach(link => {
  link.addEventListener("click", event => {
    event.preventDefault();
    const group = NAV_GROUPS[link.dataset.group];
    if (!group) return;
    if (history.replaceState) history.replaceState(null, "", "#" + group.default);
    navigateTo(group.default);
  });
});

function visibleFocusable(root) {
  return [...root.querySelectorAll("a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])")].filter(el => {
    if (el.closest("[hidden]")) return false;
    const style = getComputedStyle(el);
    return style.display !== "none" && style.visibility !== "hidden";
  });
}

function openDialog() {
  if (window.plain?.isGlossaryOpen?.()) return document.getElementById("glossary-modal");
  if (state.model) return document.getElementById("model-drawer");
  return null;
}

function syncModalInert() {
  const open = !!openDialog();
  for (const sel of ["#appbar", "#subnav", ".fleet-bar", "main", "#toast-stack"]) {
    const el = document.querySelector(sel);
    if (el) el.inert = open;
  }
}

function trapTab(event, dialog) {
  const items = visibleFocusable(dialog);
  if (!items.length) {
    event.preventDefault();
    return;
  }
  const first = items[0];
  const last = items[items.length - 1];
  const active = document.activeElement;
  if (event.shiftKey && (active === first || !dialog.contains(active))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (active === last || !dialog.contains(active))) {
    event.preventDefault();
    first.focus();
  }
}

function bindTablist(list) {
  if (!list || list.dataset.tabsBound) return;
  list.dataset.tabsBound = "1";
  list.addEventListener("keydown", event => {
    if (!["ArrowRight", "ArrowLeft", "ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
    const tabs = [...list.querySelectorAll('[role="tab"]')].filter(tab => !tab.disabled && !tab.closest("[hidden]"));
    const index = tabs.indexOf(document.activeElement);
    if (index < 0) return;
    event.preventDefault();
    event.stopPropagation();
    let next = index;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") next = (index + 1) % tabs.length;
    else if (event.key === "ArrowLeft" || event.key === "ArrowUp") next = (index - 1 + tabs.length) % tabs.length;
    else if (event.key === "Home") next = 0;
    else next = tabs.length - 1;
    tabs[next].focus();
    tabs[next].click();
  });
}

document.addEventListener("keydown", event => {
  // Terminal keystrokes belong to the remote shell, including Ctrl+B and Escape.
  if (event.target instanceof Element && event.target.closest(".terminal-screen")) return;
  if (event.key === "Tab") {
    const dialog = openDialog();
    if (dialog) {
      trapTab(event, dialog);
      return;
    }
  }
  const tag = (document.activeElement?.tagName || "").toLowerCase();
  const typing = tag === "input" || tag === "textarea" || tag === "select" || document.activeElement?.isContentEditable;
  if (event.key === "Escape") {
    if (window.plain?.isGlossaryOpen?.()) { window.plain.closeGlossary(); return; }
    if (state.model) { window.closeModelDrawer?.(); return; }
    if (state.armed) { clearArmed(true); return; }
    return;
  }
  if (state.model && !typing) {
    if (event.key === "ArrowLeft") { event.preventDefault(); window.stepModelDrawer?.(-1); return; }
    if (event.key === "ArrowRight") { event.preventDefault(); window.stepModelDrawer?.(1); return; }
  }
  if (typing || event.metaKey || event.ctrlKey || event.altKey) return;
  if (event.key.toLowerCase() === "p") {
    event.preventDefault();
    window.plain?.toggle?.();
  } else if (event.key === "/") {
    event.preventDefault();
    if (state.layoutMode === "tabs") setView("models");
    const input = $("#lib-search");
    if (input) { input.focus(); input.select(); }
  } else if ("123456789".includes(event.key)) {
    const target = VIEWS[Number(event.key) - 1];
    if (target) navigateTo(target);
  }
});

document.addEventListener("visibilitychange", () => {
  if (document.hidden) return;
  clearTimeout(state.timer);
  refresh();
});

buildFocusBar();
document.querySelectorAll('[role="tablist"]').forEach(bindTablist);
applyLayout();
switchBenchTab("coverage", false);

window.plain?.subscribe?.(() => {
  syncFocusBarLabels();
  setNavActive(state.activeView);
  if (state.data) {
    window.lab.renderMachines?.();
    renderFleetStrip();
    renderEnginesPanel(true);
    renderLibrary(true);
    renderRun();
    renderBoard(true);
    window.renderModelDrawer?.(true);
    window.renderOutputs?.(true);
    window.renderTimings?.(true);
    window.renderLeaderboard?.(true);
    window.lab.renderCharts?.();
    window.lab.rerenderSessions?.();
  }
});

// overview.js adds renderMachines/ledStrip/paintStrip/live; session.js (last script) calls start().
window.lab = {
  state, node, $, request, post, postStream, render, renderBoard, renderLibrary, renderFleetStrip,
  renderEnginesPanel, engineBadge, engineSlug, activeEnginesForHost, quantBadge, quantText, modelOnHost, inferModelFamily, modelIconFor, effectiveTps,
  updateNavBadges, pulseElement, toast, k, ACCENTS, HEADROOM, modelIcon, fitInfo, copyText, isWatchOnly,
  selectModelToRun, switchBenchTab, setView, navigateTo, artifactStatsByBenchmark, syncModalInert, start: refresh,
  loadModel, postConfirming, refresh,
};
