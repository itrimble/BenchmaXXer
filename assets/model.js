"use strict";
(function () {
const lab = window.lab;
const HEADROOM = lab.HEADROOM || 10; // same allowance fleet.load uses; an estimate, not a measurement
let lastTrigger = null;
let drawerSig = "";

function billions(n) {
  if (typeof n !== "number" || !Number.isFinite(n) || n <= 0) return "—";
  if (n >= 1e9) return (n / 1e9).toFixed(n >= 1e11 ? 0 : 1) + "B";
  if (n >= 1e6) return Math.round(n / 1e6) + "M";
  return String(n);
}

function fmtRate(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  return value.toLocaleString(undefined, { maximumFractionDigits: 3 });
}

function allowanceOf(model) {
  const n = model && model.mem_headroom_gib;
  return typeof n === "number" && Number.isFinite(n) ? n : HEADROOM;
}

function formatOf(model) {
  const base = String(model.file || "").split("/").pop();
  if (base.endsWith(".hgn")) return "HGN1 checkpoint";
  if (model.recipe_engine === "libstrix") return "Safetensors checkpoint (libstrix)";
  if (model.recipe_engine === "StrixFold") return "EXL3 pack (StrixFold)";
  if (!base.toLowerCase().endsWith(".gguf")) return model.recipe_engine ? `${model.recipe_engine} preset` : "Format not reported";
  const found = base.match(/(UD-IQ\d[\w]*|UD-Q\d[\w]*|IQ\d[\w]*|Q\d[\w]*|BF16|F16|F32)/);
  const shard = base.match(/-of-(\d+)/);
  const parts = [];
  if (found) parts.push(found[1]);
  parts.push("GGUF");
  if (shard) parts.push("(" + Number(shard[1]) + " shards)");
  if (model.vision) parts.push("+ mmproj");
  return parts.join(" ");
}

function folderOf(model) {
  const folder = String(model.file || "").split("/")[0];
  return folder === "official" || folder === "abliterated" || folder === "extras" ? folder : "";
}

function fact(label, value, note) {
  const cell = lab.node("td", {}, typeof value === "string" ? lab.node("span", { textContent: value }) : value);
  if (note) cell.append(lab.node("div", { className: "small", textContent: note }));
  return lab.node("tr", {}, lab.node("th", { scope: "row", textContent: label }), cell);
}

function paramSummary(model) {
  const arch = model.arch || {};
  if (typeof arch.params_total !== "number") return "—";
  return arch.moe
    ? `${billions(arch.params_total)} total / ~${billions(arch.params_active)} active weights`
    : `${billions(arch.params_total)} dense`;
}

function paramFact(model) {
  const arch = model.arch || {};
  if (typeof arch.params_total !== "number") {
    const why = String(model.file || "").endsWith(".hgn")
      ? "An HGN checkpoint has no GGUF header to read."
      : "The GGUF header was not read.";
    return fact("Parameters", "—", why);
  }
  if (arch.moe) {
    return fact("Parameters", billions(arch.params_total) + " total / ~" + billions(arch.params_active) + " active weights",
      arch.experts_used + " of " + arch.experts + " experts selected per token. Estimated from local GGUF tensor shapes, excluding embedding lookups; repeated layers may add computation. Publisher counts may use different definitions.");
  }
  return fact("Parameters", billions(arch.params_total), "Dense. Read from the GGUF header.");
}

function ctxFact(model) {
  const native = model.arch && model.arch.ctx_native;
  const recipe = typeof model.ctx === "number" ? lab.k(model.ctx) : "—";
  if (String(model.file || "").endsWith(".hgn")) {
    return fact("Context", recipe, "Halogen's default context. The server does not read this from a GGUF header.");
  }
  if (typeof native === "number") {
    return fact("Native context", native.toLocaleString() + " tokens",
      "The serving recipe starts at " + recipe + ". Native length is from the GGUF header.");
  }
  return fact("Context", recipe, "Recipe context. The GGUF header did not include a native length.");
}

function memoryFact(model) {
  if (!model.present || typeof model.gib !== "number" || model.gib <= 0) return fact("Memory to run", "—", "The files or their size were not reported on this machine.");
  if (model.boxes === 2) return fact("Memory to run", `~${(model.gib / 2 + 2 * HEADROOM).toFixed(1)} GiB per machine`, "Estimate: half the model size plus 20 GiB headroom per machine; not a measured runtime.");
  const allowance = allowanceOf(model);
  const need = model.gib + allowance;
  if (allowance === 0) {
    if (model.recipe_engine === "libstrix") return fact("Memory to run", "~" + need.toFixed(1) + " GiB", "Estimated vLLM GPU reservation, not disk size or a measured runtime.");
    return fact("Memory to run", "~" + need.toFixed(1) + " GiB",
      "Resident files " + model.gib + " GiB. The 10 GiB llama.cpp allowance is not added. Not a measured runtime.");
  }
  return fact("Memory to run", "~" + need.toFixed(1) + " GiB",
    "Weights " + model.gib + " GiB plus a " + allowance
    + " GiB allowance. An estimate, not a measurement. Live free memory is under Where it runs.");
}

function engineLabel(engine) {
  if (!engine || !engine.name) return "";
  const commit = engine.commit ? " " + String(engine.commit).slice(0, 7) : "";
  const backend = engine.backend ? " · " + engine.backend : "";
  return engine.name + commit + backend;
}

function engineFact(preset, hosts) {
  const lines = [];
  let runningEng = null;
  for (const host of hosts) {
    const model = (host.models || []).find(item => item.preset === preset.preset);
    const label = model && model.state === "running" ? engineLabel(model.engine) : "";
    if (label) {
      lines.push(host.host + ": " + label);
      if (!runningEng) runningEng = model.engine;
    }
  }
  if (lines.length) {
    const wrap = lab.node("div", { className: "engine-fact-val" },
      runningEng ? lab.engineBadge(runningEng, { showBackend: true }) : null,
      lab.node("span", { textContent: lines.join("; ") }));
    return fact("Engine", wrap, "Read live from /proc/<pid>/exe, cmdline and source tree. The process name alone is not the engine.");
  }
  const recipeEng = preset.recipe_engine || "llama.cpp";
  const wrap = lab.node("div", { className: "engine-fact-val" },
    lab.engineBadge({ name: recipeEng }));
  return fact("Engine", wrap, `Configured in presets.tsv (${recipeEng}). Exact build commit and backend appear once loaded.`);
}

function roomFor(host, model) {
  if (!host.online) return ["Unknown", "other", "This machine did not answer.", 0, false];
  if (!model || !model.present) return ["Not installed", "other", "The weight file is not on this machine.", 0, false];
  if (![host.gtt_total_gib, host.gtt_used_gib, host.ram_total_gib, host.ram_used_gib, model.gib].every(Number.isFinite) || host.gtt_total_gib <= 0 || host.ram_total_gib <= 0 || model.gib <= 0) return ["Unknown", "other", "Memory or model size is unavailable.", 0, false];
  const freeG = Math.max(0, host.gtt_total_gib - host.gtt_used_gib);
  const freeR = Math.max(0, host.ram_total_gib - host.ram_used_gib);
  const allowance = allowanceOf(model);
  const need = model.boxes === 2 ? model.gib / 2 + 2 * HEADROOM : model.gib + allowance;
  const extra = model.boxes === 2 ? "half the model plus 20 GiB headroom per machine" : allowance > 0
    ? `weights ${model?.gib ?? "—"} + ${allowance} GiB`
    : model.recipe_engine === "libstrix" ? `estimated vLLM reservation ${model.gib} GiB` : `resident files ${model.gib} GiB; the 10 GiB llama.cpp allowance is not added`;
  const detail = `Free GTT ${freeG.toFixed(1)} GiB · Free RAM ${freeR.toFixed(1)} GiB · Est. need ~${need.toFixed(1)} GiB (${extra}).`;
  const minFree = Math.min(freeG, freeR);
  const ratio = minFree > 0 ? Math.min(100, Math.round(100 * need / Math.max(minFree, need))) : 100;
  if (model.boxes === 2 && model.state !== "running" && model.state !== "loading") {
    return ["Needs both", "other", "Two-box model. " + detail, ratio, false];
  }
  if (model.state === "running") {
    const engine = engineLabel(model.engine) || "Engine not reported.";
    const ctx = model.running_ctx ? ` Running context ${lab.k(model.running_ctx)}.` : "";
    return ["Loaded", "loaded", engine + ctx + " " + detail, 100, false];
  }
  if (model.state === "loading") return ["Loading", "other", detail, ratio, false];
  if (model.state === "failed") return ["Failed", "no-room", detail, ratio, true];
  if (freeG >= need && freeR >= need) return ["Fits", "fits", detail, Math.round(100 * need / Math.max(1, minFree)), false];
  return ["No room", "no-room", detail, 100, true];
}

function measured(preset) {
  return (lab.state.data.artifacts || [])
    .filter(item => item.selected_model === preset)
    .slice()
    .sort((a, b) => (b.saved_at || "").localeCompare(a.saved_at || ""));
}

function rateCell(item, key) {
  if (item.kind !== "capture") return "—";
  const rate = fmtRate(item[key]);
  return rate === "—" ? "—" : rate + " t/s";
}

function findPresetObject(presetName) {
  const hosts = lab.state.data?.hosts || [];
  let chosen = null;
  for (const h of hosts) {
    const m = (h.models || []).find(item => item.preset === presetName);
    if (!m) continue;
    if (!chosen || (!chosen.present && m.present)) chosen = m;
  }
  return chosen;
}

function matchCatalogModel(preset) {
  const meta = lab.state.data?.model_meta;
  if (!meta || !preset) return null;
  const models = meta.models || [];
  const fileLow = String(preset.file || "").toLowerCase();
  const baseLow = fileLow.split("/").pop() || "";
  const presetLow = String(preset.preset || "").toLowerCase();
  return models.find(m =>
    (baseLow && (m.files || []).some(f => f && (String(f).toLowerCase() === fileLow || String(f).toLowerCase().split("/").pop() === baseLow))) ||
    (fileLow && m.path_hint && fileLow === String(m.path_hint).toLowerCase()) ||
    (m.id && presetLow && String(m.id).toLowerCase() === presetLow)
  ) || null;
}

function theoreticalCeiling(preset, bwGbs) {
  if (!preset || !bwGbs || !preset.bytes || preset.arch?.arch === "inkling2_loop") return null;
  const arch = preset.arch || {};
  const total = arch.params_total, active = arch.params_active || total;
  if (!total || !active) return null;
  const bpw = (preset.bytes * 8) / total;
  const activeBytes = (active * bpw) / 8;
  if (activeBytes <= 0) return null;
  const raw = (bwGbs * 1e9) / activeBytes;
  return preset.boxes === 2 ? raw * 0.82 : raw;
}

function bestMeasuredDecode(presetName) {
  const captures = (lab.state.data?.artifacts || [])
    .filter(a => a.kind === "capture" && a.selected_model === presetName && typeof a.predicted_per_second === "number");
  let best = captures.reduce((m, a) => Math.max(m, a.predicted_per_second), 0);
  const sweeps = (lab.state.data?.sweeps || []).filter(s => {
    const sm = String(s.model || "").toLowerCase();
    const pn = String(presetName || "").toLowerCase();
    return sm === pn || sm.includes(pn) || (pn.includes("flash-next") && sm.includes("flash-next"));
  });
  for (const s of sweeps) {
    if (typeof s.decode_0k === "number") best = Math.max(best, s.decode_0k);
  }
  return best > 0 ? best : null;
}

function clientRecipesSection(preset, runningHosts) {
  const first = runningHosts[0];
  const hostObj = first && first.host !== "both" ? (lab.state.data?.hosts || []).find(h => h.host === first.host) : null;
  const runningModel = hostObj ? (hostObj.models || []).find(m => m.preset === preset.preset && m.state === "running") : null;
  const port = runningModel?.port || (preset.recipe_engine === "Halogen" ? 18102 : 18083);
  const hostName = first ? (first.host === "both" ? "strix2" : first.host) : "strix1";
  const modelId = preset.preset;
  const curlCmd = `ssh ${hostName} 'curl -sS http://127.0.0.1:${port}/v1/chat/completions -H "Content-Type: application/json" -d '"'"'{"model":"${modelId}","messages":[{"role":"user","content":"Hello"}],"max_tokens":128}'"'"''`;
  const benchCmd = `ssh ${hostName} 'python3 ~/projects/bosgame/guide/scripts/llm-http-bench.py --base http://127.0.0.1:${port} --model ${modelId} --label "${modelId} (${preset.recipe_engine || "llama.cpp"})" --out /tmp/bench-${modelId}.json'`;

  const row = (label, cmd) => {
    const btn = lab.node("button", { type: "button", className: "mini ghost", textContent: "Copy" });
    btn.onclick = () => lab.copyText(cmd, btn);
    return lab.node("div", { className: "recipe-box" },
      lab.node("div", { className: "recipe-head" }, lab.node("strong", { textContent: label }), btn),
      lab.node("pre", { className: "recipe-code", textContent: cmd }));
  };
  return lab.node("details", { className: "drawer-recipes" },
    lab.node("summary", { textContent: `Copy-paste recipes (loopback ${hostName}:${port})` }),
    row("OpenAI chat check (over SSH)", curlCmd),
    row("Engine-agnostic HTTP benchmark (TTFT + 8K/32K prefill + PPT)", benchCmd));
}

function storageVaultSection(preset) {
  const storage = lab.state.data?.storage;
  if (!storage || !preset?.file) return null;
  const parts = String(preset.file).replace(/^\/+/, "").split("/");
  if (parts.length < 2) return null;
  const rel = `${parts[0]}/${parts[1]}`;
  const entry = (storage.models || []).find(m => m.rel === rel);
  if (!entry) return null;
  const watchOnly = lab.isWatchOnly?.();
  const hosts = (lab.state.data?.hosts || []).map(h => h.host);
  const pills = [
    ...hosts.map(h => {
      const on = Boolean(entry.on_hosts?.[h]);
      return lab.node("span", { className: "hl-flag " + (on ? "on" : "off"), textContent: `${on ? "✓" : "·"} ${h} NVMe` });
    }),
    lab.node("span", { className: "hl-flag " + (entry.on_vault ? "on" : "off"), textContent: `${entry.on_vault ? "✓" : "·"} NAS vault` }),
    lab.node("span", { className: "hl-flag " + (entry.on_cold ? "on" : "off"), textContent: `${entry.on_cold ? "✓" : "·"} Cold archive` }),
  ];
  const actions = [];
  for (const h of hosts) {
    const hm = entry.on_hosts?.[h];
    if (hm && !hm.in_use && !entry.on_vault && !entry.on_cold) {
      const btn = lab.node("button", {
        type: "button",
        className: "mini ghost",
        disabled: !!watchOnly,
        textContent: `Copy to NAS vault (${h})`,
        title: `Copy ${rel} (${hm.gib} GiB) from ${h} to /mnt/nas/models/vault (never deletes local files from the web UI; use CLI --delete-local after checksum verify)`,
        onclick: async () => {
          btn.disabled = true;
          btn.textContent = "Copying to NAS…";
          try {
            await lab.post("/storage/stage", { action: "offload", rel, host: h, dry_run: false });
            lab.toast?.(`Copying ${rel} from ${h} to NAS vault (local copy kept; delete via CLI after checksum verify).`, "ok", 5000);
            lab.start?.();
          } catch (err) {
            lab.toast?.(err.message, "error", 4500);
            btn.disabled = !!watchOnly;
            btn.textContent = `Copy to NAS vault (${h})`;
          }
        },
      });
      actions.push(btn);
    } else if (!hm && (Object.keys(entry.on_hosts || {}).length || entry.on_vault || entry.on_cold)) {
      const btn = lab.node("button", {
        type: "button",
        className: "mini ghost",
        disabled: !!watchOnly,
        textContent: `Stage to ${h}`,
        onclick: async () => {
          btn.disabled = true;
          btn.textContent = "Staging…";
          try {
            await lab.post("/storage/stage", { action: "onload", rel, host: h, source: "auto", dry_run: false });
            lab.toast?.(`Staging ${rel} onto ${h}…`, "ok", 4500);
            lab.start?.();
          } catch (err) {
            lab.toast?.(err.message, "error", 4500);
            btn.disabled = !!watchOnly;
            btn.textContent = `Stage to ${h}`;
          }
        },
      });
      actions.push(btn);
    }
  }
  return lab.node("div", { className: "drawer-storage" },
    lab.node("h3", { textContent: "Storage & NAS Vault" }),
    lab.node("p", { className: "small", textContent: `${rel} · ${entry.gib} GiB (est. ~${entry.stage_nas_min ?? "?"} min over 2.5 GbE, ~${entry.stage_tb4_min ?? "?"} min over TB4).` }),
    lab.node("div", { className: "hl-flags" }, ...pills),
    actions.length ? lab.node("div", { className: "hl-actions" }, ...actions) : null);
}

function fleetCompatibilitySection(preset) {
  const fleetSpecs = lab.state.data?.model_meta?.fleet || [];
  if (!fleetSpecs.length || !preset.present || typeof preset.gib !== "number" || preset.gib <= 0 || preset.boxes === 2) return null;
  const need = preset.gib + allowanceOf(preset);
  const pills = fleetSpecs.map(f => {
    const ok = typeof f.budget_gb === "number" && need <= f.budget_gb;
    const tight = !ok && typeof f.offload_gb === "number" && need <= f.offload_gb;
    const verdict = ok ? "Fits" : tight ? "Tight / offload" : "Too large";
    const cls = ok ? "fits" : tight ? "other" : "no-room";
    const ceil = f.bw_gbs ? theoreticalCeiling({ ...preset, boxes: f.id === "m5x2" ? 2 : 1 }, f.bw_gbs) : null;
    const ceilStr = ceil ? ` · ~${Math.round(ceil)} t/s bandwidth estimate` : "";
    return lab.node("div", { className: "fleet-fit-item", title: `Budget: ${f.budget_gb ?? "?"} GB · Est. need ~${need.toFixed(1)} GiB` },
      lab.node("span", { className: "ff-name", textContent: f.name || f.id }),
      lab.node("span", { className: "fit-pill " + cls, textContent: verdict + ceilStr }));
  });
  return lab.node("div", { className: "drawer-fleet-fit" },
    lab.node("h3", { textContent: "Fleet compatibility & bandwidth ceiling" }),
    lab.node("p", { className: "small", textContent: "Estimate (arithmetic): bandwidth ÷ active weights per token. Real speeds depend on engine, quant and context." }),
    lab.node("div", { className: "fleet-fit-grid" }, ...pills));
}

function openModelDrawer(presetName, triggerEl) {
  if (!presetName) return closeModelDrawer();
  if (triggerEl) lastTrigger = triggerEl;
  const changed = lab.state.model !== presetName;
  lab.state.model = presetName;
  if (changed) lab.state.drawerTab = "card";
  drawerSig = "";
  const drawer = lab.$("#model-drawer");
  const backdrop = lab.$("#drawer-backdrop");
  if (drawer) drawer.hidden = false;
  if (backdrop) backdrop.hidden = false;
  window.lab?.syncModalInert?.();
  renderModelDrawer(true);
  lab.renderLibrary?.(true);
  if (changed) lab.$("#drawer-close")?.focus();
}

function closeModelDrawer() {
  if (!lab.state.model) return;
  const triggerLabel = lastTrigger?.textContent || "";
  lab.state.model = null;
  drawerSig = "";
  const drawer = lab.$("#model-drawer");
  const backdrop = lab.$("#drawer-backdrop");
  if (drawer) drawer.hidden = true;
  if (backdrop) backdrop.hidden = true;
  window.lab?.syncModalInert?.();
  lab.renderLibrary?.(true);
  const fresh = triggerLabel
    ? [...document.querySelectorAll("button.namepick")].find(btn => btn.textContent === triggerLabel)
    : null;
  if (window.plain?.isGlossaryOpen?.()) {
    document.getElementById("glossary-close")?.focus();
  } else if (fresh) {
    fresh.focus();
  } else if (lastTrigger && document.contains(lastTrigger)) {
    lastTrigger.focus();
  }
  lastTrigger = null;
}

function stepModelDrawer(delta) {
  const list = lab.state.visiblePresets || [];
  if (!list.length || !lab.state.model) return;
  const idx = list.indexOf(lab.state.model);
  if (idx < 0) return;
  const next = list[(idx + delta + list.length) % list.length];
  if (next && next !== lab.state.model) {
    lab.state.model = next;
    drawerSig = "";
    renderModelDrawer(true);
    lab.renderLibrary?.(true);
  }
}

function sheetSection(title, ...children) {
  return lab.node("section", { className: "sheet-section" },
    lab.node("h3", { textContent: title }),
    ...children.filter(Boolean));
}

function sheetFacts(rows) {
  const body = lab.node("tbody");
  for (const [key, value] of rows) {
    body.append(lab.node("tr", {},
      lab.node("td", { textContent: key }),
      lab.node("td", {}, typeof value === "string" ? lab.node("span", { textContent: value }) : value)));
  }
  return lab.node("table", { className: "sheet-facts" }, body);
}

function summaryFor(preset, title, hosts, runningHostNames, withFile) {
  const parts = [];
  const params = paramSummary(preset);
  parts.push(params === "—"
    ? `${title} is the ${formatOf(preset)} build.`
    : `${title} is ${params} in ${formatOf(preset)}.`);
  const engine = preset.recipe_engine ? `${preset.recipe_engine}` : "an unreported engine";
  parts.push(`It runs on ${engine}${typeof preset.ctx === "number" ? ` with a ${lab.k(preset.ctx)} context window` : ""}.`);
  if (withFile.length) parts.push(`The weights are on ${withFile.join(" and ")}.`);
  else parts.push("No weight file is recorded on either machine.");
  if (runningHostNames.length) parts.push(`It is loaded on ${runningHostNames.join(" and ")} and answers through the lab router.`);
  return parts.join(" ");
}

function renderModelDrawer(force) {
  const drawer = lab.$("#model-drawer");
  const bodyEl = lab.$("#drawer-body");
  const identEl = lab.$("#drawer-ident");
  const tagsEl = lab.$("#drawer-tags");
  const tabsEl = lab.$("#drawer-tabs");
  if (!drawer || !bodyEl || !lab.state.data) return;
  if (!lab.state.model) {
    drawer.hidden = true;
    const backdrop = lab.$("#drawer-backdrop");
    if (backdrop) backdrop.hidden = true;
    return;
  }

  const preset = findPresetObject(lab.state.model);
  if (!preset) return closeModelDrawer();
  const hosts = lab.state.data.hosts || [];
  const pairs = lab.state.data.pairs || [];
  const rows = measured(preset.preset);
  const captures = rows.filter(item => item.kind === "capture");
  const tab = ["card", "evaluation", "captures"].includes(lab.state.drawerTab) ? lab.state.drawerTab : "card";

  const list = lab.state.visiblePresets || [];
  const idx = list.indexOf(preset.preset);
  const prevBtn = lab.$("#drawer-prev");
  const nextBtn = lab.$("#drawer-next");
  if (prevBtn) prevBtn.disabled = list.length <= 1 || idx < 0;
  if (nextBtn) nextBtn.disabled = list.length <= 1 || idx < 0;

  const sig = JSON.stringify({
    p: preset.preset,
    tab,
    r: rows.map(x => x.id),
    h: hosts.map(h => {
      const m = (h.models || []).find(x => x.preset === preset.preset);
      return [h.host, h.online, h.gtt_used_gib, h.gtt_total_gib, h.ram_total_gib, m?.state, m?.present, m?.running_ctx, m?.engine?.commit];
    }),
    pair: pairs.find(x => x.preset === preset.preset)?.state || null,
  });
  if (!force && sig === drawerSig) return;
  drawerSig = sig;

  const scrollTop = bodyEl.scrollTop;
  const arch = preset.arch || {};
  const title = arch.name || preset.preset;

  const runningHosts = [];
  if (preset.boxes === 2) {
    const pair = pairs.find(x => x.preset === preset.preset && x.state === "running");
    if (pair) runningHosts.push({ host: "both", label: `Loaded on ${pair.main} + ${pair.worker}`, main: pair.main, worker: pair.worker });
  } else {
    for (const h of hosts) {
      const m = (h.models || []).find(x => x.preset === preset.preset && x.state === "running");
      if (m) runningHosts.push({ host: h.host, label: `Loaded on ${h.host}`, model: m });
    }
  }
  const runningHostNames = runningHosts.flatMap(item => item.host === "both" ? [item.main, item.worker] : [item.host]);
  const withFile = hosts.filter(h => (h.models || []).some(m => m.preset === preset.preset && m.present)).map(h => h.host);
  const hostLabel = runningHostNames.length ? runningHostNames.join(" + ") : (withFile[0] || "lab");
  const runningModel = runningHosts.find(item => item.model)?.model || null;
  const presentOn = hosts.filter(h => (h.models || []).some(m => m.preset === preset.preset && m.present));

  const engineText = (runningModel && engineLabel(runningModel.engine))
    || (() => {
      const inst = (hosts[0]?.installed_engines || {})[preset.recipe_engine];
      return preset.recipe_engine ? `${preset.recipe_engine}${inst?.backend ? " · " + inst.backend : ""}` : "";
    })();
  const quant = preset.quant || {};
  const quantText = quant.label ? `${quant.label}${typeof quant.bpw === "number" ? " · " + quant.bpw.toFixed(2) + " bpw" : ""}` : formatOf(preset);
  const ctxText = typeof preset.ctx === "number" ? lab.k(preset.ctx) : "—";
  const rocm = (() => {
    const fromEngine = String(runningModel?.engine?.rocm || runningModel?.engine?.backend || "").match(/ROCm\s+[\d.]+/);
    if (fromEngine) return fromEngine[0];
    const backend = String((hosts[0]?.installed_engines || {})[preset.recipe_engine]?.backend || "");
    const m = backend.match(/ROCm\s+[\d.]+/);
    return m ? m[0] : "";
  })();
  const ramGb = hosts.filter(h => withFile.includes(h.host)).map(h => h.ram_total_gib).find(Number.isFinite);

  // Header: host / preset, copy, and the architecture name underneath.
  const copyBtn = lab.node("button", { type: "button", className: "sheet-copy", textContent: "Copy", title: "Copy model id", ariaLabel: "Copy model id" });
  copyBtn.onclick = () => lab.copyText(preset.preset, copyBtn);
  identEl.replaceChildren(
    lab.node("span", { className: "sheet-avatar", textContent: String(title || preset.preset).slice(0, 1).toUpperCase(), ariaHidden: "true" }),
    lab.node("div", { className: "sheet-ident-text" },
      lab.node("h2", { id: "drawer-title" },
        lab.node("span", { className: "sheet-ident-host", textContent: `${hostLabel} / ` }),
        lab.node("span", { textContent: preset.preset })),
      title === preset.preset ? null : lab.node("span", { className: "sheet-ident-sub", textContent: title })),
    copyBtn);

  // Chips
  const chips = [["Text generation", "var(--teal)"]];
  if (preset.vision) chips.push(["Images", "var(--amber)"]);
  const formatLabel = formatOf(preset);
  const formatChip = quant.label && /GGUF/.test(formatLabel) ? "GGUF" : formatLabel;
  if (formatChip && formatChip !== "Format not reported") chips.push([formatChip, "var(--purple)"]);
  if (preset.recipe_engine) chips.push([preset.recipe_engine, "var(--blue)"]);
  if (rocm) chips.push([rocm, "var(--dim)"]);
  if (quant.label) chips.push([quant.label, "var(--amber)"]);
  chips.push([`${ctxText} context`, "var(--green)"]);
  if (hostLabel !== "lab") chips.push([hostLabel, "var(--teal)"]);
  tagsEl.replaceChildren(...chips.map(([text, color]) => lab.node("span", { className: "drawer-tag" },
    lab.node("i", { style: `background:${color}` }), text)));

  // Tabs
  const tabDefs = [["card", "Model card", null], ["evaluation", "Evaluation", rows.length], ["captures", "Captures", captures.length]];
  tabsEl.replaceChildren(...tabDefs.map(([id, label, count]) => {
    const button = lab.node("button", {
      type: "button",
      className: "drawer-tab",
      role: "tab",
      textContent: count == null ? label : `${label} (${count})`,
    });
    button.dataset.tab = id;
    button.id = `drawer-tab-${id}`;
    button.setAttribute("aria-controls", "drawer-panel");
    button.setAttribute("aria-selected", String(tab === id));
    button.onclick = () => {
      lab.state.drawerTab = id;
      renderModelDrawer(true);
      requestAnimationFrame(() => lab.$(`#drawer-tabs [data-tab="${id}"]`)?.focus());
    };
    return button;
  }));
  tabsEl.onkeydown = event => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    const tabs = [...tabsEl.querySelectorAll(".drawer-tab")];
    const index = tabs.indexOf(document.activeElement);
    if (index < 0) return;
    event.preventDefault();
    const next = event.key === "Home" ? 0
      : event.key === "End" ? tabs.length - 1
      : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
    tabs[next].focus();
    tabs[next].click();
  };

  // Model card tab
  const summarySection = sheetSection("Model summary",
    lab.node("p", { className: "sheet-summary", textContent: summaryFor(preset, title, hosts, runningHostNames, withFile) }));

  const machineText = withFile.length
    ? `${withFile.join(" · ")}${Number.isFinite(ramGb) ? ` · ${Math.round(ramGb)} GB unified` : ""}`
    : "No file recorded";
  const detailRows = [
    ["Model ID", preset.preset],
    ["Engine", engineText || "Not reported"],
    ["Quantization", quantText],
    ["Context window", ctxText],
    ["Machine", machineText],
    ["Address", "http://127.0.0.1:18150/v1"],
  ];
  const detailsSection = sheetSection("Details", sheetFacts(detailRows));

  const snippet = [
    "curl http://127.0.0.1:18150/v1/chat/completions \\",
    '  -H "Content-Type: application/json" \\',
    `  -d '{"model":"${preset.preset}","messages":[{"role":"user","content":"Hello"}]}'`,
  ].join("\n");
  const snippetPre = lab.node("pre", { className: "sheet-code", textContent: snippet });
  const snippetCopy = lab.node("button", { type: "button", className: "sheet-copy", textContent: "Copy command" });
  snippetCopy.onclick = () => lab.copyText(snippet, snippetCopy);
  const usageSection = sheetSection("How to use",
    lab.node("span", { className: "sheet-note", textContent: "Any OpenAI-compatible client works through the lab router. Benchmarks take priority; while one owns a box, its requests return 503." }),
    snippetPre, snippetCopy);

  // Evaluation tab
  const bench = lab.node("div", { className: "sheet-section" });
  bench.append(lab.node("h3", { textContent: `Measured here (${rows.length})` }));
  if (!rows.length) {
    bench.append(lab.node("p", { className: "sheet-empty", textContent: "No capture is saved for this preset yet. A routing reply is not a speed test." }));
  } else {
    const table = lab.node("table", { className: "facts" });
    table.append(lab.node("thead", {}, lab.node("tr", {},
      ...["Task", "Machine", "Kind", "Prefill", "Decode", "Saved"].map(label => lab.node("th", { scope: "col", textContent: label })))));
    const listed = lab.node("tbody");
    for (const item of rows) {
      const open = lab.node("button", { type: "button", className: "namepick", textContent: item.title || item.benchmark });
      open.onclick = () => {
        closeModelDrawer();
        window.openArtifact?.(item);
      };
      const kind = lab.node("div", { textContent: item.kind === "capture" ? "capture" : "routing reply" });
      const bits = [];
      if (item.kind === "capture" && typeof item.prompt_n === "number" && typeof item.predicted_n === "number") {
        bits.push(item.prompt_n.toLocaleString() + " prompt tok, " + item.predicted_n.toLocaleString() + " gen");
      }
      if (item.finish_reason === "length") bits.push("Cut off by token cap.");
      if (typeof item.cache_n === "number" && item.cache_n > 0) bits.push("Warm prompt cache.");
      listed.append(lab.node("tr", {},
        lab.node("td", {}, open),
        lab.node("td", { textContent: item.host || "—" }),
        lab.node("td", {}, kind, bits.length ? lab.node("div", { className: "small", textContent: bits.join(" ") }) : null),
        lab.node("td", { textContent: rateCell(item, "prompt_per_second") }),
        lab.node("td", { textContent: rateCell(item, "predicted_per_second") }),
        lab.node("td", { textContent: (item.saved_at || "").replace("T", " ").replace("Z", " UTC") })));
    }
    table.append(listed);
    bench.append(table, lab.node("p", { className: "sheet-empty", textContent: "Prefill and decode appear only when the model server reported them on a capture. Routing replies are not a speed test." }));
  }

  const catMeta = matchCatalogModel(preset);
  const preflight = lab.state.data?.preflights?.[preset.preset] || null;
  const tuning = lab.state.data?.model_meta?.tuning?.[preset.family] || null;
  const m5Ceil = theoreticalCeiling(preset, 215);
  const runningProps = hosts.map(h => {
    const m = (h.models || []).find(item => item.preset === preset.preset && item.state === "running");
    return m && (m.chat_template_sha256 || m.build_info) ? { host: h.host, tpl: m.chat_template_sha256, build: m.build_info } : null;
  }).filter(Boolean);

  const licenseRow = catMeta && (catMeta.license || catMeta.hf_url) ? fact(
    "License & source",
    lab.node("div", { className: "engine-fact-val" },
      catMeta.license ? lab.node("span", {
        className: "fit-pill " + (catMeta.commercial === false ? "no-room" : "fits"),
        textContent: catMeta.license,
      }) : null,
      catMeta.hf_url ? lab.node("a", {
        href: catMeta.hf_url, target: "_blank", rel: "noopener noreferrer",
        className: "hf-link", textContent: "Hugging Face ↗",
      }) : null),
    catMeta.license_note || (catMeta.commercial === false ? "Non-commercial license." : "From aimodels-site/data/catalog.json.")
  ) : null;

  const preflightRow = preflight ? fact(
    "Tool-call preflight",
    lab.node("span", {
      className: "fit-pill " + (preflight.passed ? "fits" : "no-room"),
      textContent: `${preflight.result} (${preflight.date || "?"})`,
    }),
    preflight.notes || "From hermesai/benchmarks/luke-coding/receipts/preflight.csv."
  ) : null;

  const ceilRow = m5Ceil ? fact(
    "Bandwidth-only estimate",
    `~${m5Ceil.toFixed(1)} tok/s`,
    "Illustrative calculation using 215 GB/s divided by estimated active weight bytes; not a measured speed or a guaranteed ceiling."
  ) : null;

  const propsRow = runningProps.length ? fact(
    "Runtime /props pin",
    runningProps.map(r => `${r.host}: tpl ${r.tpl || "—"}` + (r.build ? ` · ${r.build}` : "")).join("; "),
    "SHA-256 prefix of the live server's chat_template + build_info (detects template drift that breaks tool calling)."
  ) : null;

  const tuningRow = tuning ? fact("Tuning hints", tuning.tips, `Source: ${tuning.source}`) : null;

  const facts = lab.node("table", { className: "facts" },
    fact("Preset", preset.preset),
    fact("Image input", preset.vision ? "Projector configured" : "Not established", preset.vision ? "The recipe names an image projector; availability and image understanding have not been verified." : "No projector is listed in this recipe."),
    paramFact(preset),
    fact("Format", formatOf(preset)),
    fact("Size on disk", (preset.bytes > 0 ? (preset.bytes / 1073741824).toFixed(1) + " GiB" : "Unknown")
      + (preset.bytes ? " (" + Number(preset.bytes).toLocaleString() + " bytes)" : "")),
    memoryFact(preset),
    ceilRow,
    ctxFact(preset),
    engineFact(preset, hosts),
    propsRow,
    preflightRow,
    licenseRow,
    tuningRow,
    fact("Thinking", typeof arch.thinking === "boolean" ? (arch.thinking ? "Yes" : "No") : "—"),
    fact("Archive folder", folderOf(preset) || "—"),
    fact("Abliterated", preset.abliterated ? "Yes" : "No", preset.abliterated
      ? "These weights live in the abliterated folder. Refusal behaviour was removed or suppressed."
      : "Original weights."),
    preset.note ? fact("Notes", preset.note) : null,
    preset.file ? fact("Weights", lab.node("code", { textContent: preset.file })) : null);

  const fitCards = lab.node("div", { className: "fit-cards" });
  for (const host of hosts) {
    const model = (host.models || []).find(item => item.preset === preset.preset) || null;
    const [verdict, pillCls, detail, fillPct, isOver] = roomFor(host, model);
    fitCards.append(lab.node("div", { className: "fit-card" },
      lab.node("div", { className: "fit-card-head" },
        lab.node("strong", { textContent: host.host }),
        lab.node("span", { className: "fit-pill " + pillCls, textContent: verdict })),
      lab.node("div", { className: "room-bar", ariaHidden: "true" },
        lab.node("i", { className: isOver ? "over" : "", style: `width:${Math.min(100, Math.max(0, fillPct))}%` })),
      lab.node("div", { className: "small", textContent: detail })));
  }

  const extra = lab.node("details", { className: "sheet-details" },
    lab.node("summary", { textContent: "Fit, storage and copy-paste recipes" }),
    lab.node("p", { className: "sheet-empty", textContent: "Live memory check, an estimate and not a throughput test." }),
    fitCards,
    storageVaultSection(preset),
    fleetCompatibilitySection(preset),
    clientRecipesSection(preset, runningHosts));

  // Captures tab
  const capturesSection = lab.node("section", { className: "sheet-section" });
  capturesSection.append(lab.node("h3", { textContent: `Captures (${captures.length})` }));
  if (!captures.length) {
    capturesSection.append(lab.node("p", { className: "sheet-empty", textContent: "No captures saved for this model. Load it, then use Capture under Run a model." }));
  } else {
    const table = lab.node("table", { className: "facts" });
    table.append(lab.node("thead", {}, lab.node("tr", {},
      ...["Task", "Machine", "Prefill", "Decode", "Saved"].map(label => lab.node("th", { scope: "col", textContent: label })))));
    const listed = lab.node("tbody");
    for (const item of captures) {
      const open = lab.node("button", { type: "button", className: "namepick", textContent: item.title || item.benchmark });
      open.onclick = () => { closeModelDrawer(); window.openArtifact?.(item); };
      listed.append(lab.node("tr", {},
        lab.node("td", {}, open),
        lab.node("td", { textContent: item.host || "—" }),
        lab.node("td", { textContent: rateCell(item, "prompt_per_second") }),
        lab.node("td", { textContent: rateCell(item, "predicted_per_second") }),
        lab.node("td", { textContent: (item.saved_at || "").replace("T", " ").replace("Z", " UTC") })));
    }
    table.append(listed);
    capturesSection.append(table, lab.node("p", { className: "sheet-empty", textContent: "Tokens per second appear only when the model server reported its own timings." }));
  }

  // Right rail
  const busyJob = (lab.state.data?.jobs || {})[preset.key];
  const busy = busyJob?.state === "working";
  const stateKind = busy ? "loading" : runningHosts.length ? "running" : "stopped";
  const stateLabel = busy ? (busyJob.action === "unload" ? "Unloading" : "Loading") : runningHosts.length ? "running" : "not loaded";
  const primary = lab.node("button", { type: "button", className: "primary sheet-action" });
  if (busy) {
    primary.textContent = stateLabel + "…";
    primary.disabled = true;
  } else if (runningHosts.length) {
    primary.textContent = "Unload";
    primary.onclick = async () => {
      primary.disabled = true;
      const port = runningModel?.port;
      try {
        await lab.postConfirming("/unload", { model: preset.preset, ...(port ? { port } : {}) }, preset.preset);
      } finally {
        renderModelDrawer(true);
      }
    };
  } else if (presentOn.length) {
    primary.textContent = "Load";
    primary.onclick = async () => {
      primary.disabled = true;
      try {
        await lab.loadModel(preset.preset);
      } finally {
        renderModelDrawer(true);
      }
    };
  } else {
    primary.textContent = "Files not on this machine";
    primary.disabled = true;
  }
  const tryBtn = lab.node("button", { type: "button", className: "outline sheet-action", textContent: "Try it in coding space" });
  tryBtn.disabled = !runningHosts.length;
  if (!runningHosts.length) tryBtn.title = "Load the model first";
  tryBtn.onclick = () => {
    closeModelDrawer();
    window.openCodingSession?.(runningHostNames[0] || "strix1", preset.preset, title);
  };
  const statusCard = lab.node("div", { className: "sheet-card" },
    lab.node("div", { className: "sheet-status " + stateKind },
      lab.node("i"),
      lab.node("b", { textContent: stateLabel }),
      lab.node("span", { textContent: runningHosts.length ? `on ${hostLabel}` : "on " + (withFile[0] || "no machine") })),
    primary,
    lab.node("span", { className: "sheet-note", textContent: `${ctxText} context · ${formatOf(preset)}` }),
    tryBtn);

  const memCard = lab.node("div", { className: "sheet-card" }, lab.node("b", { textContent: "Memory on each machine" }));
  for (const host of hosts) {
    const model = (host.models || []).find(item => item.preset === preset.preset);
    const text = !host.online
      ? "This machine did not answer."
      : !model || !model.present
        ? "Model file not recorded on this machine."
        : `${model.gib.toFixed(1)} GiB model · ${Number(host.gtt_used_gib).toFixed(1)} / ${Number(host.gtt_total_gib).toFixed(0)} GiB GPU memory in use`;
    memCard.append(lab.node("div", { className: "sheet-mem" },
      lab.node("b", { textContent: host.host }), lab.node("span", { textContent: text })));
  }

  const stats = [
    ["Runs", String(rows.length)],
    ["Captures", String(captures.length)],
    ["Context", ctxText],
    ["Machine", withFile.length === 2 ? "both" : (withFile[0] || "—")],
  ];
  const statsCard = lab.node("div", { className: "sheet-card" },
    lab.node("div", { className: "sheet-stats" },
      ...stats.map(([label, value]) => lab.node("div", {},
        lab.node("b", { textContent: value }), lab.node("span", { textContent: label })))),
    rows.length ? null : lab.node("span", { className: "sheet-badge", textContent: "not measured" }));

  const rail = lab.node("aside", { className: "sheet-rail", ariaLabel: "Status and memory" },
    statusCard, memCard, statsCard);

  const main = lab.node("div", { className: "sheet-main", role: "tabpanel", id: "drawer-panel" });
  main.setAttribute("aria-labelledby", `drawer-tab-${tab}`);
  if (tab === "evaluation") main.append(bench, sheetSection("Specifications", facts), extra);
  else if (tab === "captures") main.append(capturesSection);
  else main.append(summarySection, detailsSection, usageSection);

  bodyEl.replaceChildren(lab.node("div", { className: "sheet-cols" }, main, rail));
  bodyEl.scrollTop = scrollTop;
}

lab.$("#drawer-close")?.addEventListener("click", closeModelDrawer);
lab.$("#drawer-backdrop")?.addEventListener("click", closeModelDrawer);
lab.$("#drawer-prev")?.addEventListener("click", () => stepModelDrawer(-1));
lab.$("#drawer-next")?.addEventListener("click", () => stepModelDrawer(1));

window.openModelDrawer = openModelDrawer;
window.closeModelDrawer = closeModelDrawer;
window.stepModelDrawer = stepModelDrawer;
window.renderModelDrawer = renderModelDrawer;
})();
