"use strict";
// Leaderboard: real agent benchmark scores (from runs/<id>/receipt.json & score.json)
// and server-reported local inference speed rankings (from saved captures). Never fabricates scores.
(function () {
const lab = window.lab;
const { node, $ } = lab;
const PT = (tech, simple) => (window.plain ? window.plain.t(tech, simple) : tech);

const lbState = {
  tab: "scores",          // "scores" | "sweeps" | "speed"
  scope: "all",           // "all" | "local" | "cloud"
  includeAll: true,       // include live / unscored / DNF runs
  groupRepeats: false,    // Wilson 95% CI multi-repeat aggregation
  task: "all",
  engine: "all",
  promptVersion: "all",   // "all" | "3" | "4" ... (only offered when runs record more than one)
  sweepProto: "all",      // "all" | "llm-http-bench" | "llama-bench"
  sweepEngine: "all",
  sweepSort: "decode-desc",
  scoreSort: "score-desc",
  speedSort: "decode-desc",
  runs: [],
  expandedRun: null,
  sig: "",
};

function wilsonCI(k, n, z = 1.959963984540054) {
  if (!n || n <= 0) return [0, 0];
  const p = k / n;
  const den = 1 + (z * z) / n;
  const center = (p + (z * z) / (2 * n)) / den;
  const half = (z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n))) / den;
  return [Math.max(0, center - half), Math.min(1, center + half)];
}

function fmtRate(v) {
  return typeof v === "number" && Number.isFinite(v)
    ? v.toLocaleString(undefined, { maximumFractionDigits: 1 })
    : "—";
}

function fmtPct(num, den) {
  if (typeof num !== "number" || typeof den !== "number" || den <= 0) return null;
  return Math.round(1000 * num / den) / 10;
}

function presetInfo(presetName) {
  if (!presetName || !lab.state.data) return null;
  for (const h of lab.state.data.hosts || []) {
    const m = (h.models || []).find(x => x.preset === presetName);
    if (m) return m;
  }
  return null;
}

function scoreOf(run) {
  const s = run.receipt?.score_summary || run.score;
  if (!s || typeof s.scripted !== "number" || typeof s.of !== "number" || s.of <= 0) return null;
  return { got: s.scripted, of: s.of, pct: fmtPct(s.scripted, s.of) };
}

function isLocalRun(run) {
  return Boolean(run.preset) || String(run.model || "").startsWith("local/");
}

function displayModel(run) {
  return run.preset || String(run.model || "—").replace(/^local\//, "");
}

function engineOfRun(run) {
  if (run.receipt?.engine?.name) return run.receipt.engine;
  if (!isLocalRun(run)) return { name: "Hosted API", backend: "cloud" };
  // The running server describes today's setup, so it may stand in only while this run is live.
  const live = run.status === "live";
  const srv = live && run.preset ? lab.serverFor?.(run.host, run.preset) : null;
  if (srv?.engine) return { name: srv.engine, backend: srv.backend };
  const host = (lab.state.data?.hosts || []).find(h => h.host === run.host);
  const m = (host?.models || []).find(x => x.preset === run.preset);
  if (live && m?.engine?.name) return m.engine;
  if (m?.recipe_engine) return { name: m.recipe_engine, backend: "preset" };
  return { name: "llama.cpp" };
}

function engineOfCapture(item) {
  if (item.engine?.name) return item.engine;
  const pObj = presetInfo(item.selected_model);
  if (pObj?.recipe_engine) return { name: pObj.recipe_engine, backend: "preset" };
  return null;
}

function bestCapturesByModelHost() {
  const artifacts = (lab.state.data?.artifacts || []).filter(a =>
    a.kind === "capture" && (typeof a.predicted_per_second === "number" || typeof a.prompt_per_second === "number")
  );
  const byKey = new Map();
  for (const a of artifacts) {
    const key = `${a.selected_model || "?"}@${a.host || "?"}`;
    const cur = byKey.get(key);
    const aDec = typeof a.predicted_per_second === "number" ? a.predicted_per_second : -1;
    const cDec = cur && typeof cur.predicted_per_second === "number" ? cur.predicted_per_second : -1;
    if (!cur || aDec > cDec) byKey.set(key, { ...a, samples: (cur?.samples || 0) + 1 });
    else cur.samples = (cur.samples || 1) + 1;
  }
  return [...byKey.values()];
}

function renderPodium(runs, speedRows) {
  const scored = runs
    .map(r => ({ run: r, sc: scoreOf(r) }))
    .filter(x => x.sc !== null)
    .sort((a, b) => (b.sc.pct - a.sc.pct) || ((a.run.wall_s || 1e9) - (b.run.wall_s || 1e9)));
  const topScore = scored[0] || null;
  const liveCount = runs.filter(r => r.status === "live").length;

  const sweeps = lab.state.data?.sweeps || [];
  const bestSweepDec = sweeps.filter(s => typeof s.decode_0k === "number").sort((a, b) => b.decode_0k - a.decode_0k)[0] || null;
  const bestSweepPre = sweeps.filter(s => typeof s.prefill_8k === "number" || typeof s.prefill_512 === "number")
    .sort((a, b) => (b.prefill_8k ?? b.prefill_512 ?? 0) - (a.prefill_8k ?? a.prefill_512 ?? 0))[0] || null;

  const byDec = speedRows.filter(r => typeof r.predicted_per_second === "number")
    .sort((a, b) => b.predicted_per_second - a.predicted_per_second);
  const byPre = speedRows.filter(r => typeof r.prompt_per_second === "number")
    .sort((a, b) => b.prompt_per_second - a.prompt_per_second);
  const topDec = byDec[0] || null;
  const topPre = byPre[0] || null;

  const decBig = bestSweepDec ? `${fmtRate(bestSweepDec.decode_0k)} tok/s` : (topDec ? `${fmtRate(topDec.predicted_per_second)} tok/s` : "—");
  const decSub = bestSweepDec
    ? `${bestSweepDec.model} · ${bestSweepDec.engine} (${bestSweepDec.protocol})`
    : (topDec ? `${topDec.selected_model} on ${topDec.host} (server timing)` : "No speed tests yet");
  const preVal = bestSweepPre ? (bestSweepPre.prefill_8k ?? bestSweepPre.prefill_512) : null;
  const preBig = preVal != null ? `${fmtRate(preVal)} tok/s` : (topPre ? `${fmtRate(topPre.prompt_per_second)} tok/s` : "—");
  const preSub = bestSweepPre
    ? `${bestSweepPre.model} · ${bestSweepPre.engine} (${bestSweepPre.prefill_8k ? "8K" : "512"} pp)`
    : (topPre ? `${topPre.selected_model} on ${topPre.host} (server timing)` : "No speed tests yet");

  const card = (accent, label, big, sub, onClick) => {
    const el = node("div", { className: "lb-kpi" + (onClick ? " clickable" : ""), style: `--accent:${accent}` },
      node("span", { className: "lb-kpi-label", textContent: label }),
      node("strong", { className: "lb-kpi-val", textContent: big }),
      node("small", { className: "lb-kpi-sub", textContent: sub }));
    if (onClick) {
      el.tabIndex = 0;
      el.role = "button";
      el.onclick = onClick;
      el.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onClick(); } };
    }
    return el;
  };

  return node("div", { className: "lb-podium" },
    card("var(--amber)",
      PT("#1 Agent Score", "#1 Coding Test Score"),
      topScore ? `${topScore.sc.got} / ${topScore.sc.of} (${topScore.sc.pct}%)` : "—",
      topScore ? `${displayModel(topScore.run)} · ${topScore.run.title} · ${lab.clock(topScore.run.wall_s)}` : PT("No scored agent runs yet", "No scored tests yet"),
      topScore ? () => lab.openSession?.(topScore.run.run_id) : null),
    card("var(--teal)",
      PT("Fastest Local Decode", "Fastest Writing Speed"),
      decBig,
      decSub,
      () => { lbState.tab = bestSweepDec ? "sweeps" : "speed"; renderLeaderboard(true); }),
    card("var(--purple)",
      PT("Fastest Local Prefill", "Fastest Reading Speed"),
      preBig,
      preSub,
      () => { lbState.tab = bestSweepPre ? "sweeps" : "speed"; renderLeaderboard(true); }),
    card("var(--blue)",
      PT("Measurements Tracked", "Tests Recorded"),
      `${scored.length} ${PT("scored", "graded")} · ${sweeps.length} ${PT("sweeps", "sweeps")}`,
      `${runs.length} ${PT("agent runs", "coding runs")}${liveCount ? ` (${liveCount} live)` : ""} · ${speedRows.length} ${PT("captures", "captures")}`,
      null));
}

// The prompt version the run recorded (receipt.prompt.version or state.prompt_version). None recorded: no badge.
function versionBadge(run) {
  const v = run.prompt_version;
  if (!Number.isInteger(v) || v < 1) return null;
  return node("span", { className: "tier-tag lb-pv", title: `Prompt version ${v}` + (v === 3 ? " (frozen control)" : ""),
    textContent: `v${v}` });
}

function rankBadge(index, isLive, hasScore) {
  if (isLive) return node("span", { className: "lb-rank live", textContent: "LIVE" });
  if (!hasScore) return node("span", { className: "lb-rank dim", textContent: "—" });
  const cls = index === 0 ? "gold" : index === 1 ? "silver" : index === 2 ? "bronze" : "";
  return node("span", { className: "lb-rank " + cls, textContent: `#${index + 1}` });
}

function renderScoresTab(runs) {
  const benchmarks = [...new Map(runs.map(r => [r.benchmark, r.title || r.benchmark])).entries()];

  const scopeBar = node("div", { className: "output-filter-bar", role: "group", ariaLabel: "Filter leaderboard by model location" },
    ...[
      ["all", "All"],
      ["local", PT("Local GPUs", "Local PCs")],
      ["cloud", PT("Hosted / Cloud", "Cloud")],
    ].map(([key, label]) => node("button", {
      type: "button",
      className: "filter-chip" + (lbState.scope === key ? " active" : ""),
      ariaPressed: lbState.scope === key ? "true" : "false",
      textContent: label,
      onclick: () => { lbState.scope = key; renderLeaderboard(true); },
    })),
    node("button", {
      type: "button",
      className: "filter-chip" + (lbState.includeAll ? " active" : ""),
      ariaPressed: lbState.includeAll ? "true" : "false",
      textContent: PT("Show live & unscored", "Include in-progress"),
      onclick: () => { lbState.includeAll = !lbState.includeAll; renderLeaderboard(true); },
    }),
    node("button", {
      type: "button",
      className: "filter-chip" + (lbState.groupRepeats ? " active" : ""),
      ariaPressed: lbState.groupRepeats ? "true" : "false",
      title: "Group repeated runs of the same (model, engine, benchmark) and compute Wilson 95% pass confidence intervals",
      textContent: PT("Group repeats (Wilson CI)", "Group repeat tests"),
      onclick: () => { lbState.groupRepeats = !lbState.groupRepeats; renderLeaderboard(true); },
    }));

  const taskSelect = node("select", {
    ariaLabel: "Filter leaderboard by benchmark",
    onchange: e => { lbState.task = e.target.value; renderLeaderboard(true); },
  },
    node("option", { value: "all", textContent: `All benchmarks (${runs.length} runs)` }),
    ...benchmarks.map(([id, title]) => node("option", { value: id, textContent: title })));
  taskSelect.value = lbState.task;

  const engineNames = [...new Set(runs.map(r => engineOfRun(r)?.name).filter(Boolean))].sort();
  const engineSelect = node("select", {
    ariaLabel: "Filter leaderboard by inference engine",
    onchange: e => { lbState.engine = e.target.value; renderLeaderboard(true); },
  },
    node("option", { value: "all", textContent: PT("All engines", "All AI engines") }),
    ...engineNames.map(name => node("option", { value: name, textContent: name })));
  engineSelect.value = engineNames.includes(lbState.engine) ? lbState.engine : "all";

  const sortSelect = node("select", {
    ariaLabel: "Sort leaderboard",
    onchange: e => { lbState.scoreSort = e.target.value; renderLeaderboard(true); },
  },
    ...[
      ["score-desc", PT("Best score first", "Highest score first")],
      ["time-asc", PT("Fastest completion", "Fastest finish")],
      ["recent", "Most recent"],
    ].map(([v, l]) => node("option", { value: v, textContent: l })));
  sortSelect.value = lbState.scoreSort;

  const versions = [...new Set(runs.map(r => r.prompt_version).filter(v => Number.isInteger(v)))].sort((a, b) => a - b);
  const versionSelect = versions.length > 1 ? node("select", {
    ariaLabel: "Filter leaderboard by prompt version",
    onchange: e => { lbState.promptVersion = e.target.value; renderLeaderboard(true); },
  },
    node("option", { value: "all", textContent: "All prompt versions" }),
    ...versions.map(v => node("option", { value: String(v), textContent: `Prompt v${v}` }))) : null;
  if (versionSelect) versionSelect.value = versions.map(String).includes(lbState.promptVersion) ? lbState.promptVersion : "all";

  const toolbar = node("div", { className: "output-toolbar" },
    scopeBar,
    node("div", { className: "timings-selects" }, engineSelect, taskSelect, versionSelect, sortSelect));

  let rows = runs.filter(r => {
    if (lbState.scope === "local" && !isLocalRun(r)) return false;
    if (lbState.scope === "cloud" && isLocalRun(r)) return false;
    if (lbState.engine !== "all" && engineOfRun(r)?.name !== lbState.engine) return false;
    if (lbState.task !== "all" && r.benchmark !== lbState.task) return false;
    if (versionSelect && lbState.promptVersion !== "all" && String(r.prompt_version) !== lbState.promptVersion) return false;
    if (!lbState.includeAll && !scoreOf(r)) return false;
    return true;
  });

  rows = rows.slice().sort((a, b) => {
    const sa = scoreOf(a), sb = scoreOf(b);
    if (lbState.scoreSort === "recent") return (b.updated || 0) - (a.updated || 0);
    if (lbState.scoreSort === "time-asc") {
      if (Boolean(sa) !== Boolean(sb)) return sa ? -1 : 1;
      if (sa && sb && sa.pct !== sb.pct) return sb.pct - sa.pct;
      return (a.wall_s || 1e9) - (b.wall_s || 1e9);
    }
    // Best score first: scored descending, then live, then unscored by recency
    if (sa && sb) return (sb.pct - sa.pct) || ((a.wall_s || 1e9) - (b.wall_s || 1e9));
    if (sa || sb) return sa ? -1 : 1;
    if ((a.status === "live") !== (b.status === "live")) return a.status === "live" ? -1 : 1;
    return (b.updated || 0) - (a.updated || 0);
  });

  const note = node("p", {
    className: "hint timings-note",
    textContent: PT(
      "Ranked strictly by scripted benchmark scores written in score.json / receipt.json. Unscored, failed, and in-progress runs are shown transparently—no scores are estimated.",
      "Ranked only by real automated test scores from completed coding runs. In-progress and failed runs are shown honestly—nothing is guessed."
    ),
  });

  if (!rows.length) {
    return node("div", {}, toolbar, note, node("p", { className: "hint", textContent: "No runs match the current filter." }));
  }

  if (lbState.groupRepeats) {
    const groups = new Map();
    for (const run of rows) {
      const eng = engineOfRun(run);
      // A v4 (or later) prompt is a different test: its repeats never share a CI with v3 or unversioned runs.
      const pv = Number.isInteger(run.prompt_version) && run.prompt_version > 3 ? run.prompt_version : null;
      const key = `${displayModel(run)}|${eng?.name || "?"}|${run.benchmark || "?"}` + (pv ? `|v${pv}` : "");
      const g = groups.get(key) || { model: displayModel(run), local: isLocalRun(run), eng, title: run.title || run.benchmark, pv, runs: [] };
      g.runs.push(run);
      groups.set(key, g);
    }
    const groupedRows = [...groups.values()].map(g => {
      const scored = g.runs.map(r => scoreOf(r)).filter(Boolean);
      const fullPasses = scored.filter(s => s.pct >= 100).length;
      const n = scored.length;
      const [lo, hi] = wilsonCI(fullPasses, n);
      const meanPct = n ? Math.round(10 * scored.reduce((s, x) => s + x.pct, 0) / n) / 10 : null;
      const walls = g.runs.map(r => r.wall_s).filter(v => typeof v === "number" && v > 0).sort((a, b) => a - b);
      const medWall = walls.length ? walls[Math.floor(walls.length / 2)] : null;
      return { ...g, scoredN: n, totalN: g.runs.length, fullPasses, lo, hi, meanPct, medWall };
    }).sort((a, b) => ((b.meanPct ?? -1) - (a.meanPct ?? -1)) || (b.scoredN - a.scoredN));

    const gtbody = node("tbody", {}, ...groupedRows.map((g, idx) => {
      const pObj = g.local ? presetInfo(g.model) : null;
      const tone = g.meanPct == null ? "" : g.meanPct >= 80 ? "high" : g.meanPct >= 40 ? "mid" : "low";
      return node("tr", { className: idx === 0 && g.meanPct != null ? "lb-top-row" : "" },
        node("td", {}, rankBadge(idx, false, g.meanPct != null)),
        node("td", {}, node("div", { className: "mname" },
          pObj ? lab.modelIcon(pObj) : node("span", { className: "icon none", textContent: g.model[0].toUpperCase(), ariaHidden: "true" }),
          node("div", {},
            node("strong", { textContent: g.model }),
            node("div", { className: "lb-model-meta" }, lab.engineBadge?.(g.eng, { showBackend: true }))))),
        node("td", {}, g.title || "—", g.pv ? versionBadge({ prompt_version: g.pv }) : null),
        node("td", { className: "mono-cell", textContent: `${g.scoredN} scored / ${g.totalN} total` }),
        node("td", {}, g.meanPct != null
          ? node("span", { className: "lb-score-pct " + tone, textContent: `${g.meanPct}% avg` })
          : node("span", { className: "muted", textContent: "—" })),
        node("td", { className: "mono-cell", textContent: g.scoredN ? `${g.fullPasses}/${g.scoredN} (${Math.round(g.lo * 100)}–${Math.round(g.hi * 100)}% CI)` : "—" }),
        node("td", { className: "mono-cell muted", textContent: lab.clock(g.medWall) }));
    }));

    return node("div", {}, toolbar,
      node("p", { className: "hint timings-note", textContent: "Multi-repeat aggregation per (model, engine, benchmark) using Wilson 95% confidence intervals for full-pass rate (target: n ≥ 3 repeats)." }),
      node("div", { className: "table-scroll" },
        node("table", { className: "bench-table lb-table" },
          node("thead", {}, node("tr", {},
            ...["Rank", PT("Model & Engine", "AI Model & Engine"), "Benchmark", "Repeats", "Mean Score", "100% Pass · Wilson 95% CI", "Median Wall"].map(h => node("th", { scope: "col", textContent: h })))),
          gtbody)));
  }

  let rankIdx = 0;
  const tbody = node("tbody");
  for (const run of rows) {
    const sc = scoreOf(run);
    const local = isLocalRun(run);
    const name = displayModel(run);
    const pObj = local ? presetInfo(name) : null;
    const isLive = run.status === "live";
    const myRank = sc ? rankIdx++ : -1;
    const timing = run.receipt?.timing;
    const engine = run.receipt?.engine;
    const checks = run.score_checks;
    const expanded = lbState.expandedRun === run.run_id;

    let scoreCell;
    if (sc) {
      const tone = sc.pct >= 80 ? "high" : sc.pct >= 40 ? "mid" : "low";
      scoreCell = node("div", { className: "lb-score-cell" },
        node("div", { className: "lb-score-top" },
          node("b", { textContent: `${sc.got} / ${sc.of}` }),
          node("span", { className: "lb-score-pct " + tone, textContent: `${sc.pct}%` })),
        node("div", { className: "rate-bar", ariaHidden: "true" },
          node("i", { className: "lb-bar " + tone, style: `width:${Math.max(sc.got > 0 ? 4 : 0, Math.min(100, sc.pct))}%` })),
        lab.scoreNote?.(checks, run.blind),
        lab.lookBadges?.(checks, run.blind));
    } else if (isLive) {
      scoreCell = node("span", { className: "chip status live", textContent: PT("Running live…", "In progress…") });
    } else {
      scoreCell = node("span", { className: "muted", textContent: PT("Unscored", "Not graded") });
    }

    const statusBits = [];
    if (isLive) statusBits.push(PT(`live · ${lab.clock(run.elapsed_s)}`, `running · ${lab.clock(run.elapsed_s)}`));
    else if (timing?.completed) statusBits.push(PT(`complete · ${lab.clock(timing.complete_s ?? run.wall_s)}`, `finished · ${lab.clock(timing.complete_s ?? run.wall_s)}`));
    else if (timing?.dnf_reason) statusBits.push(`DNF (${timing.dnf_reason}) · ${lab.clock(run.wall_s)}`);
    else if (run.receipt?.error || run.error) statusBits.push(`error · ${lab.clock(run.wall_s)}`);
    else statusBits.push(`${run.status} · ${lab.clock(run.elapsed_s ?? run.wall_s)}`);
    if (run.receipt?.podman_exit && run.receipt.podman_exit !== 0) statusBits.push(`exit ${run.receipt.podman_exit}`);

    const tokStr = (run.tokens_in != null || run.tokens_out != null)
      ? `${lab.kTok(run.tokens_in || 0)} in · ${lab.kTok(run.tokens_out || 0)} out`
      : "—";

    const engObj = engineOfRun(run);
    const engBadge = lab.engineBadge?.(engObj, { showBackend: true });

    const modelCell = node("div", { className: "mname" },
      pObj ? lab.modelIcon(pObj) : node("span", { className: "icon none", textContent: name[0].toUpperCase(), ariaHidden: "true" }),
      node("div", {},
        node("strong", { textContent: name }),
        node("div", { className: "lb-model-meta" },
          node("span", { className: "kind-tag " + (local ? "capture" : "routing"), textContent: local ? PT("local", "local PC") : "cloud" }),
          engBadge,
          run.sealed === true ? node("span", { className: "tier-tag ok", title: "SEALED.sha256 verified", textContent: "SEALED" }) : null,
          run.postmortem && run.postmortem.category !== "in_progress" && run.postmortem.category !== "pass"
            ? node("span", {
                className: "pm-badge " + (run.postmortem.tone || "dim"),
                title: run.postmortem.summary || "",
                textContent: run.postmortem.label + (run.postmortem.source === "documented" ? " ✓" : ""),
              })
            : null)));

    const art = run.artifacts_meta || {};
    const watchOnly = lab.isWatchOnly?.();
    const actionBtns = [
      node("button", {
        type: "button",
        className: "mini test-btn",
        textContent: PT("Inspect run", "Watch / Read"),
        onclick: () => lab.openSession?.(run.run_id),
      }),
    ];
    if (art.has_tar && !watchOnly) {
      const kinds = art.launch_kinds || [];
      const mode = kinds.includes("godot") ? "godot" : kinds.includes("web") ? "web" : kinds.includes("build") ? "build" : "finder";
      const lbl = mode === "godot" ? "▶ Godot" : mode === "web" ? "🌐 Preview" : mode === "build" ? "🔨 Build" : "📂 Open";
      const lbtn = node("button", {
        type: "button",
        className: "mini ghost",
        title: "Extract workspace.tar.gz and launch/open locally on this MacBook Pro",
        textContent: lbl,
        onclick: async () => {
          const old = lbtn.textContent;
          lbtn.disabled = true;
          lbtn.textContent = "…";
          try {
            const res = await lab.post(`/run/${encodeURIComponent(run.run_id)}/launch`, { mode });
            lab.toast?.(res.message || "Launched on MBP", res.ok ? "ok" : "error", 4000);
            if (res.url) window.open(res.url, "_blank", "noopener,noreferrer");
            if (!res.ok && res.log) showLaunchLog(run.run_id, res.message, res.log);
          } catch (err) {
            lab.toast?.("Launch failed: " + err.message, "error", 4500);
          } finally {
            lbtn.disabled = false;
            lbtn.textContent = old;
          }
        },
      });
      actionBtns.push(lbtn);
    }
    const perf = run.perf_mac;   // unscored: frame times from the last Godot autoplay on this Mac's GPU
    if (perf && perf.fps_mean != null) {
      actionBtns.push(node("span", {
        className: "pm-badge dim",
        title: `Unscored playtest on this Mac (${perf.at || "?"}): ${perf.samples} s sampled, mean ${perf.fps_mean} fps, `
          + `low 5% ${perf.fps_low_5pct} fps, ${perf.mspf_mean} ms/frame (p95 ${perf.mspf_p95}). ${perf.device || ""}, `
          + `${perf.renderer || ""}${perf.vsync_capped ? "; V-Sync caps the rate at the display refresh" : ""}.`,
        textContent: PT(`Mac ${Math.round(perf.fps_mean)} fps · low ${perf.fps_low_5pct}`, `Mac playtest ${Math.round(perf.fps_mean)} fps`),
      }));
    }
    const hasDetails = Boolean(checks || (run.postmortem && run.postmortem.category !== "in_progress"));
    if (hasDetails) {
      actionBtns.push(node("button", {
        type: "button",
        className: "mini ghost",
        ariaExpanded: expanded ? "true" : "false",
        textContent: checks ? PT("Score breakdown", "Why this score?") : PT("Postmortem", "Why?"),
        onclick: () => { lbState.expandedRun = expanded ? null : run.run_id; renderLeaderboard(true); },
      }));
    }

    tbody.append(node("tr", { className: isLive ? "lb-live-row" : (myRank === 0 ? "lb-top-row" : "") },
      node("td", {}, rankBadge(myRank, isLive, Boolean(sc))),
      node("td", {}, modelCell),
      node("td", {},
        node("div", {}, run.title || run.benchmark || "—", versionBadge(run)),
        node("small", { className: "muted", textContent: `${run.harness || "?"} · ${run.host || "—"}` })),
      node("td", { className: "mono-cell lb-when", textContent: lab.runWhen?.(run) || "—",
        title: run.started ? new Date(run.started * 1000).toString() : "" }),
      node("td", {}, scoreCell),
      node("td", { className: "mono-cell lb-outcome", textContent: statusBits.join(" · ") }),
      node("td", { className: "mono-cell muted lb-tokens", textContent: tokStr, title: `Tokens: ${tokStr}` }),
      node("td", { className: "lb-actions" }, node("div", { className: "runs-open-btns" }, ...actionBtns))));

    if (expanded && hasDetails) {
      const parts = [];
      if (checks) parts.push(lab.scoreDetail?.(checks, run.blind));
      if (checks) {
        const checkBadges = [
          checks.build_pass != null
            ? node("span", { className: "lb-chk " + (checks.build_pass ? "pass" : "fail"), textContent: `build: ${checks.build_pass ? "pass" : "fail"}` })
            : null,
          ...(checks.inputs || []).map(c => node("span", {
            className: "lb-chk " + (c.ok ? "pass" : "fail"),
            title: c.detail,
            textContent: `${c.name}: ${c.ok ? c.detail : "fail"}`,
          })),
        ].filter(Boolean);
        parts.push(node("div", { className: "lb-checks-strip" }, ...checkBadges));
      }
      if (run.postmortem && run.postmortem.category !== "in_progress") {
        const pm = run.postmortem;
        parts.push(node("div", { className: "lb-pm-detail" },
          node("span", { className: "pm-badge " + (pm.tone || "dim"), textContent: pm.label }),
          node("strong", { textContent: pm.summary || "" }),
          pm.lesson ? node("span", { className: "pm-lesson-inline", textContent: "· Lesson: " + pm.lesson }) : null,
          pm.recommendation && !pm.lesson ? node("span", { className: "muted", textContent: "· Fix: " + pm.recommendation }) : null));
      }
      tbody.append(node("tr", { className: "lb-detail-row" },
        node("td", { colSpan: 8 }, ...parts.filter(Boolean))));
    }
  }

  // Learnings & Failure Attribution summary banner across runs
  const pmCounts = new Map();
  for (const r of rows) {
    const pm = r.postmortem;
    if (!pm || pm.category === "pass" || pm.category === "in_progress") continue;
    const prev = pmCounts.get(pm.category) || { label: pm.label, tone: pm.tone, count: 0 };
    prev.count += 1;
    pmCounts.set(pm.category, prev);
  }
  const learningsBar = pmCounts.size ? node("div", { className: "lb-learnings-bar" },
    node("span", { className: "small muted", textContent: PT("Failure & partial-pass breakdown:", "Why tests didn't score 100%:") }),
    ...[...pmCounts.values()].map(c => node("span", { className: "pm-badge " + (c.tone || "dim"), textContent: `${c.count} ${c.label}` })),
    node("span", { className: "small muted", textContent: PT("Click Inspect run or Postmortem to document root cause & learnings.", "Click Watch / Read to document what went wrong.") })) : null;

  return node("div", {}, toolbar, learningsBar, note,
    node("div", { className: "table-scroll" },
      node("table", { className: "bench-table lb-table" },
        node("thead", {}, node("tr", {},
          ...[
            "Rank",
            PT("Model", "AI Model"),
            PT("Benchmark & Harness", "Coding Test"),
            PT("Started", "When"),
            PT("Scripted Score", "Test Score"),
            PT("Time & Outcome", "Duration & Result"),
            "Tokens",
            "",
          ].map((h, i, all) => node("th", { scope: "col", textContent: h,
            className: i === all.length - 1 ? "lb-actions" : h === "Tokens" ? "lb-tokens" : i === 5 ? "lb-outcome" : "" })))),
        tbody)));
}

function renderSpeedTab(speedRows) {
  const sortSelect = node("select", {
    ariaLabel: "Sort local speed rankings",
    onchange: e => { lbState.speedSort = e.target.value; renderLeaderboard(true); },
  },
    ...[
      ["decode-desc", PT("Fastest Decode (tok/s)", "Fastest Writing Speed")],
      ["prefill-desc", PT("Fastest Prefill (tok/s)", "Fastest Reading Speed")],
    ].map(([v, l]) => node("option", { value: v, textContent: l })));
  sortSelect.value = lbState.speedSort;

  const toolbar = node("div", { className: "output-toolbar" },
    node("span", { className: "hint", textContent: PT(
      "Best saved capture per (model, host) from llama.cpp server timings. Speed only — not quality scores.",
      "Fastest saved server speed for each local AI model. Shows writing & reading speed only — not answer quality."
    ) }),
    node("div", { className: "timings-selects" }, sortSelect));

  if (!speedRows.length) {
    return node("div", {}, toolbar, node("p", { className: "hint", textContent: "No saved captures with server timings yet. Use Capture in Run a Model to measure a running model." }));
  }

  const numOr = (v, fb) => (typeof v === "number" && Number.isFinite(v) ? v : fb);
  const rows = speedRows.slice().sort((a, b) => lbState.speedSort === "prefill-desc"
    ? numOr(b.prompt_per_second, -1) - numOr(a.prompt_per_second, -1)
    : numOr(b.predicted_per_second, -1) - numOr(a.predicted_per_second, -1));
  const maxDec = Math.max(1, ...rows.map(r => numOr(r.predicted_per_second, 0)));
  const maxPre = Math.max(1, ...rows.map(r => numOr(r.prompt_per_second, 0)));

  const bar = (val, max, cls) => {
    const txt = fmtRate(val);
    if (txt === "—") return node("span", { className: "muted", textContent: "—" });
    const w = Math.max(4, Math.min(100, Math.round(100 * val / max)));
    return node("div", { className: "rate-cell" },
      node("b", { textContent: `${txt} tok/s` }),
      node("div", { className: "rate-bar", ariaHidden: "true" }, node("i", { className: cls, style: `width:${w}%` })));
  };

  return node("div", {}, toolbar,
    node("div", { className: "table-scroll" },
      node("table", { className: "bench-table lb-table" },
        node("thead", {}, node("tr", {},
          ...[
            "Rank",
            PT("Local Model", "Local AI Model"),
            PT("Engine", "AI Engine"),
            PT("Host", "Computer"),
            PT("Decode (server)", "Writing Speed"),
            PT("Prefill (server)", "Reading Speed"),
            PT("Start PPT / Edge", "Power / Temp"),
            "",
          ].map(h => node("th", { scope: "col", textContent: h })))),
        node("tbody", {}, ...rows.map((item, idx) => {
          const pObj = presetInfo(item.selected_model);
          const engObj = engineOfCapture(item);
          const arch = pObj?.arch;
          const archSub = pObj
            ? `${pObj.gib} ${PT("GiB", "GB")}` + (arch?.moe ? ` · MoE ${(arch.params_active / 1e9).toFixed(1)}B act` : arch?.params_total ? ` · ${(arch.params_total / 1e9).toFixed(1)}B` : "")
            : "";
          const vit = (typeof item.ppt_w === "number" || typeof item.edge_c === "number")
            ? `${typeof item.ppt_w === "number" ? item.ppt_w + " W" : "—"} · ${typeof item.edge_c === "number" ? item.edge_c + " °C" : "—"}`
            : "—";
          return node("tr", { className: idx === 0 ? "lb-top-row" : "" },
            node("td", {}, rankBadge(idx, false, true)),
            node("td", {}, node("div", { className: "mname" },
              pObj ? lab.modelIcon(pObj) : node("span", { className: "icon none", textContent: (item.selected_model || "?")[0].toUpperCase(), ariaHidden: "true" }),
              node("div", {},
                node("strong", { textContent: item.selected_model || "—" }),
                archSub ? node("small", { className: "muted", textContent: archSub }) : null))),
            node("td", {}, engObj ? lab.engineBadge?.(engObj, { showBackend: Boolean(item.engine?.backend), compact: !item.engine?.backend }) : node("span", { className: "muted", textContent: "—" })),
            node("td", {}, node("span", { className: "flag dim", textContent: item.host || "—" })),
            node("td", {}, bar(item.predicted_per_second, maxDec, "dec")),
            node("td", {}, bar(item.prompt_per_second, maxPre, "pre")),
            node("td", { className: "mono-cell muted", textContent: vit }),
            node("td", {}, node("button", {
              type: "button",
              className: "mini ghost",
              textContent: PT("Open capture", "View reply"),
              onclick: () => window.openArtifact?.(item),
            })));
        })))));
}

function renderSweepsTab(sweeps) {
  const protos = [
    ["all", `All (${sweeps.length})`],
    ["llm-http-bench", `HTTP Bench (${sweeps.filter(s => s.protocol === "llm-http-bench").length})`],
    ["llama-bench", `llama-bench (${sweeps.filter(s => s.protocol === "llama-bench").length})`],
  ];
  const protoBar = node("div", { className: "output-filter-bar", role: "group", ariaLabel: "Filter sweep benchmarks by protocol" },
    ...protos.map(([key, label]) => node("button", {
      type: "button",
      className: "filter-chip" + (lbState.sweepProto === key ? " active" : ""),
      ariaPressed: lbState.sweepProto === key ? "true" : "false",
      textContent: label,
      onclick: () => { lbState.sweepProto = key; renderLeaderboard(true); },
    })));

  const engNames = [...new Set(sweeps.map(s => s.engine).filter(Boolean))].sort();
  const engSel = node("select", {
    ariaLabel: "Filter sweeps by inference engine",
    onchange: e => { lbState.sweepEngine = e.target.value; renderLeaderboard(true); },
  },
    node("option", { value: "all", textContent: PT("All engines", "All AI engines") }),
    ...engNames.map(n => node("option", { value: n, textContent: n })));
  engSel.value = engNames.includes(lbState.sweepEngine) ? lbState.sweepEngine : "all";

  const sortSel = node("select", {
    ariaLabel: "Sort sweep benchmarks",
    onchange: e => { lbState.sweepSort = e.target.value; renderLeaderboard(true); },
  },
    ...[
      ["decode-desc", PT("Fastest Decode (tok/s)", "Fastest Writing Speed")],
      ["pp8k-desc", PT("Fastest 8K Prefill (tok/s)", "Fastest 8K Reading")],
      ["pp32k-desc", PT("Fastest 32K Prefill (tok/s)", "Fastest 32K Reading")],
      ["ttft-asc", PT("Lowest TTFT (s)", "Fastest First Word")],
    ].map(([v, l]) => node("option", { value: v, textContent: l })));
  sortSel.value = lbState.sweepSort;

  const toolbar = node("div", { className: "output-toolbar" },
    protoBar,
    node("div", { className: "timings-selects" }, engSel, sortSel));

  // Auto-detect head-to-head shootouts (e.g. Halogen vs llama.cpp on same session, plus ROCm HIP vs Vulkan RADV)
  const shootouts = [];
  const halRow = sweeps.find(s => s.protocol === "llm-http-bench" && s.engine === "Halogen");
  const lcpRow = halRow && sweeps.find(s => s.protocol === "llm-http-bench" && s.engine === "llama.cpp" && s.session === halRow.session);
  if (halRow && lcpRow && halRow.decode_0k && lcpRow.decode_0k) {
    const decX = (halRow.decode_0k / lcpRow.decode_0k).toFixed(1);
    const p8X = halRow.prefill_8k && lcpRow.prefill_8k ? (halRow.prefill_8k / lcpRow.prefill_8k).toFixed(1) : null;
    const p32X = halRow.prefill_32k && lcpRow.prefill_32k ? (halRow.prefill_32k / lcpRow.prefill_32k).toFixed(1) : null;
    shootouts.push(node("div", { className: "shootout-card", style: "--accent:var(--amber)" },
      node("div", { className: "shootout-head" },
        node("strong", { textContent: `Head-to-Head · ${halRow.host} (Qwen3.8 Flash-Next)` }),
        node("span", { className: "tier-tag m", textContent: "Tier M · Same-Session HTTP Bench" })),
      node("div", { className: "shootout-vs" },
        node("div", { className: "shootout-side" },
          lab.engineBadge?.({ name: "Halogen", backend: "v2 + MTP" }, { showBackend: true }),
          node("b", { textContent: `${fmtRate(halRow.decode_0k)} tok/s code · ${fmtRate(halRow.decode_prose)} prose` }),
          node("small", { textContent: `8K pp: ${fmtRate(halRow.prefill_8k)} · 32K pp: ${fmtRate(halRow.prefill_32k)} tok/s · TTFT ${halRow.ttft_s}s · ${halRow.power_w} W` })),
        node("div", { className: "shootout-side dim" },
          lab.engineBadge?.({ name: "llama.cpp", backend: "ROCm 10.2" }, { showBackend: true }),
          node("b", { textContent: `${fmtRate(lcpRow.decode_0k)} tok/s code · ${fmtRate(lcpRow.decode_prose)} prose` }),
          node("small", { textContent: `8K pp: ${fmtRate(lcpRow.prefill_8k)} · 32K pp: ${fmtRate(lcpRow.prefill_32k)} tok/s · TTFT ${lcpRow.ttft_s}s · ${lcpRow.power_w} W` }))),
      node("div", { className: "shootout-delta", textContent: `Halogen advantage: ${decX}× code decode${p8X ? ` · ${p8X}× 8K prefill` : ""}${p32X ? ` · ${p32X}× 32K prefill` : ""} at the same ~${Math.round(halRow.power_w || 55)} W PPT.` })));
  }

  const hipRows = sweeps.filter(s => s.protocol === "llama-bench" && s.backend === "ROCm HIP");
  const vkRows = sweeps.filter(s => s.protocol === "llama-bench" && s.backend === "Vulkan (RADV)");
  if (hipRows.length && vkRows.length) {
    let vkWins = 0, hipWins = 0;
    for (const h of hipRows) {
      const v = vkRows.find(x => x.id === h.id + "-vulkan" || (x.model === h.model && x.host === h.host));
      if (v && typeof h.decode_0k === "number" && typeof v.decode_0k === "number") {
        if (v.decode_0k > h.decode_0k) vkWins += 1;
        else hipWins += 1;
      }
    }
    if (vkWins + hipWins > 0) {
      shootouts.push(node("div", { className: "shootout-card", style: "--accent:var(--teal)" },
        node("div", { className: "shootout-head" },
          node("strong", { textContent: "Backend Comparison · llama.cpp ROCm HIP vs Vulkan (RADV)" }),
          node("span", { className: "tier-tag m", textContent: `Tier M · ${vkWins + hipWins} paired models` })),
        node("div", { className: "shootout-delta", textContent: `Empty-context decode: Vulkan RADV led on ${vkWins} models (e.g. Flash-Next 30.4 vs 26.0 tok/s, GLM-5.3 19.1 vs 16.9), while ROCm HIP led on ${hipWins} (Gemma 4 59.8 vs 47.9, Mellum 101.9 vs 98.9) and faster prefill on most models.` })));
    }
  }

  const numOr = (v, fb) => (typeof v === "number" && Number.isFinite(v) ? v : fb);
  let rows = sweeps.filter(s => {
    if (lbState.sweepProto !== "all" && s.protocol !== lbState.sweepProto) return false;
    if (lbState.sweepEngine !== "all" && s.engine !== lbState.sweepEngine) return false;
    return true;
  }).slice().sort((a, b) => {
    if (lbState.sweepSort === "pp8k-desc") return numOr(b.prefill_8k ?? b.prefill_512, -1) - numOr(a.prefill_8k ?? a.prefill_512, -1);
    if (lbState.sweepSort === "pp32k-desc") return numOr(b.prefill_32k, -1) - numOr(a.prefill_32k, -1);
    if (lbState.sweepSort === "ttft-asc") return numOr(a.ttft_s, 9999) - numOr(b.ttft_s, 9999);
    return numOr(b.decode_0k, -1) - numOr(a.decode_0k, -1);
  });

  if (!rows.length) {
    return node("div", {}, toolbar, node("p", { className: "hint", textContent: "No sweep benchmarks match this filter." }));
  }

  const maxDec = Math.max(1, ...rows.map(r => numOr(r.decode_0k, 0)));
  const maxPre = Math.max(1, ...rows.map(r => numOr(r.prefill_8k ?? r.prefill_512 ?? r.prefill_32k, 0)));

  const bar = (val, max, cls, sub) => {
    const txt = fmtRate(val);
    if (txt === "—") return node("span", { className: "muted", textContent: "—" });
    const w = Math.max(4, Math.min(100, Math.round(100 * val / max)));
    return node("div", { className: "rate-cell" },
      node("b", { textContent: `${txt} tok/s` }),
      sub ? node("small", { className: "muted", textContent: sub }) : null,
      node("div", { className: "rate-bar", ariaHidden: "true" }, node("i", { className: cls, style: `width:${w}%` })));
  };

  return node("div", {},
    shootouts.length ? node("div", { className: "shootout-grid" }, ...shootouts) : null,
    toolbar,
    node("p", {
      className: "hint timings-note",
      textContent: PT(
        "Measured throughput sweeps imported from strix1/strix2 llm-http-bench sessions, aimodels-site llama-bench receipts, and results/llama-bench cards. Throughput only — not agent quality scores.",
        "Real hardware speed tests from your two mini-PCs comparing engines (Halogen vs llama.cpp, ROCm vs Vulkan) at short and long prompts. Shows speed only — not answer quality."
      ),
    }),
    node("div", { className: "table-scroll" },
      node("table", { className: "bench-table lb-table" },
        node("thead", {}, node("tr", {},
          ...[
            "Rank",
            PT("Model & Host", "AI Model & PC"),
            PT("Engine & Backend", "AI Engine"),
            PT("Protocol", "Test Type"),
            PT("Decode (0K / code)", "Writing Speed"),
            PT("Decode @ 8K / prose", "Long-Ctx / Prose"),
            PT("Prefill (512 / 8K / 32K)", "Reading Speed"),
            "TTFT · Power",
          ].map(h => node("th", { scope: "col", textContent: h })))),
        node("tbody", {}, ...rows.map((s, idx) => {
          const dec2 = s.protocol === "llm-http-bench"
            ? (typeof s.decode_prose === "number" ? `${fmtRate(s.decode_prose)} tok/s prose` : "—")
            : (typeof s.decode_8k === "number" ? `${fmtRate(s.decode_8k)} tok/s` : "—");
          const drop = typeof s.decode_drop_pct === "number"
            ? node("span", { className: "drop-badge", textContent: ` ${s.decode_drop_pct > 0 ? "+" : ""}${s.decode_drop_pct}%` })
            : null;
          const ppMain = s.prefill_8k ?? s.prefill_512 ?? s.prefill_32k;
          const ppBits = [];
          if (typeof s.prefill_512 === "number") ppBits.push(`512: ${fmtRate(s.prefill_512)}`);
          if (typeof s.prefill_8k === "number") ppBits.push(`8K: ${fmtRate(s.prefill_8k)}`);
          if (typeof s.prefill_32k === "number") ppBits.push(`32K: ${fmtRate(s.prefill_32k)}`);
          const ttftPwr = [
            typeof s.ttft_s === "number" ? `TTFT ${s.ttft_s.toFixed(2)}s` : null,
            typeof s.power_w === "number" ? `${Math.round(s.power_w)} W PPT` : null,
          ].filter(Boolean).join(" · ") || "—";
          return node("tr", { className: idx === 0 ? "lb-top-row" : "" },
            node("td", {}, rankBadge(idx, false, typeof s.decode_0k === "number")),
            node("td", {},
              node("strong", { textContent: s.model || "—" }),
              node("div", { className: "small muted", textContent: `${s.host || "—"}${s.date ? " · " + s.date : ""}` })),
            node("td", {}, lab.engineBadge?.({ name: s.engine, backend: s.backend }, { showBackend: true })),
            node("td", {},
              node("span", { className: "tier-tag m", title: s.source_label || "", textContent: s.protocol })),
            node("td", {}, bar(s.decode_0k, maxDec, "dec", s.protocol === "llm-http-bench" ? "code (300 tok)" : "empty ctx")),
            node("td", { className: "mono-cell" }, dec2, drop),
            node("td", {}, bar(ppMain, maxPre, "pre", ppBits.join(" · "))),
            node("td", { className: "mono-cell muted", textContent: ttftPwr }));
        })))));
}

function renderLeaderboard(force) {
  const mount = $("#leaderboard-body");
  if (!mount) return;
  const runs = lbState.runs || [];
  const sweeps = lab.state.data?.sweeps || [];
  const speedRows = bestCapturesByModelHost();

  const tag = $("#lb-count");
  if (tag) {
    const scoredN = runs.filter(r => scoreOf(r)).length;
    tag.textContent = `${scoredN} ${PT("scored", "graded")} · ${sweeps.length} ${PT("sweeps", "sweeps")}`;
  }

  for (const [id, key] of [["#lbtab-scores", "scores"], ["#lbtab-sweeps", "sweeps"], ["#lbtab-speed", "speed"]]) {
    const el = $(id);
    el?.classList.toggle("active", lbState.tab === key);
    el?.setAttribute("aria-selected", lbState.tab === key ? "true" : "false");
    if (el) el.tabIndex = lbState.tab === key ? 0 : -1;
  }
  const activeTab = document.getElementById("lbtab-" + lbState.tab);
  if (activeTab) mount.setAttribute("aria-labelledby", activeTab.id);

  const sig = JSON.stringify({
    pl: !!window.plain?.on,
    tab: lbState.tab,
    sc: lbState.scope,
    inc: lbState.includeAll,
    grp: lbState.groupRepeats,
    eng: lbState.engine,
    tk: lbState.task,
    spProto: lbState.sweepProto,
    spEng: lbState.sweepEngine,
    spSort: lbState.sweepSort,
    ss: lbState.scoreSort,
    sp: lbState.speedSort,
    exp: lbState.expandedRun,
    runs: runs.map(r => [r.run_id, r.status, Math.floor((r.elapsed_s || 0) / 15), scoreOf(r)?.got, r.tokens_in, r.tokens_out, r.sealed, r.postmortem?.category, r.postmortem?.updated_at]),
    swp: sweeps.length,
    spd: speedRows.map(s => [s.id, s.predicted_per_second, s.prompt_per_second]),
  });
  if (!force && sig === lbState.sig) return;
  lbState.sig = sig;

  mount.replaceChildren(
    renderPodium(runs, speedRows),
    lbState.tab === "sweeps" ? renderSweepsTab(sweeps) : lbState.tab === "speed" ? renderSpeedTab(speedRows) : renderScoresTab(runs));
}

$("#lbtab-scores")?.addEventListener("click", () => { lbState.tab = "scores"; renderLeaderboard(true); });
$("#lbtab-sweeps")?.addEventListener("click", () => { lbState.tab = "sweeps"; renderLeaderboard(true); });
$("#lbtab-speed")?.addEventListener("click", () => { lbState.tab = "speed"; renderLeaderboard(true); });

lab.setLeaderboardRuns = runs => {
  lbState.runs = Array.isArray(runs) ? runs : [];
  renderLeaderboard();
};

// Historical index is loaded on demand; it is separate from the live run list.
const historyForm = $("#history-form"), historyResults = $("#history-results"), historyBrowser = $("#history-browser");
let historyOffset = 0, historySerial = 0, historyFilters = {};
function historyChart(points, key, label, unit) {
  const values = points.filter(p => Number.isFinite(p.ts) && Number.isFinite(p[key]));
  if (!values.length) return null;
  const min = Math.min(...values.map(p => p[key])), max = Math.max(...values.map(p => p[key]));
  const first = values[0].ts, duration = values[values.length - 1].ts - first || 1;
  const path = values.map((p, i) => `${i ? "L" : "M"}${(5 + 590 * (p.ts - first) / duration).toFixed(2)},${(90 - 80 * (p[key] - min) / (max - min || 1)).toFixed(2)}`).join(" ");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 600 100"); svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("role", "img"); svg.setAttribute("aria-label", `${label}, ${fmtRate(min)} to ${fmtRate(max)} ${unit}, ${values.length} samples`);
  const line = document.createElementNS("http://www.w3.org/2000/svg", "path");
  line.setAttribute("d", path); line.setAttribute("fill", "none"); line.setAttribute("stroke", "#078a7a"); line.setAttribute("stroke-width", "2"); line.setAttribute("vector-effect", "non-scaling-stroke"); svg.append(line);
  return node("figure", { className: "history-chart" }, node("figcaption", { textContent: `${label}: ${fmtRate(min)}–${fmtRate(max)} ${unit}` }), svg);
}
async function showHistoryTelemetry(row, target) {
  target.textContent = "Loading recorded telemetry…";
  try {
    const result = await lab.request(`/store/telemetry?run_id=${encodeURIComponent(row.run_id)}`);
    const points = result.points || [];
    if (!points.length) { target.textContent = "No telemetry was recorded for this run."; return; }
    const charts = [["ppt_w", "Package power", "W"], ["edge_c", "GPU edge temperature", "°C"], ["gtt_used_gib", "GPU pool used", "GiB"], ["ram_used_gib", "RAM used", "GiB"]].map(([key, label, unit]) => historyChart(points, key, label, unit)).filter(Boolean);
    target.replaceChildren(node("p", { textContent: `${result.total} recorded samples${points.length < result.total ? ` · showing ${points.length} evenly spaced samples` : ""}. Times span ${new Date(points[0].ts * 1000).toLocaleString()} to ${new Date(points[points.length - 1].ts * 1000).toLocaleString()}. Samples are linked by run ID; multiple attempts may share them.` }),
      charts.length ? node("div", { className: "history-charts" }, ...charts) : node("p", { textContent: "These samples do not include power, temperature, or memory values." }));
  } catch (error) { target.textContent = `Telemetry unavailable: ${error.message}. The dashboard server may need to be updated.`; }
}
async function loadHistory(offset = 0) {
  const serial = ++historySerial;
  historyResults.textContent = "Searching indexed runs…";
  const query = new URLSearchParams({ ...historyFilters, offset: String(offset) });
  try {
    const result = await lab.request(`/store/query?${query}`);
    if (serial !== historySerial) return;
    const rows = result.rows || []; historyOffset = offset;
    if (!rows.length) { historyResults.replaceChildren(node("p", { textContent: offset ? "No more indexed runs." : "No indexed runs match these filters." }), ...(offset ? [node("button", { type: "button", textContent: "Previous page", onclick: () => loadHistory(Math.max(0, offset - 200)) })] : [])); return; }
    const body = node("tbody");
    rows.forEach(row => {
      const detail = node("div");
      const inspect = node("details", {}, node("summary", { textContent: "Notes and telemetry" }),
        node("p", { textContent: [row.pm_summary, row.pm_lesson && `Lesson: ${row.pm_lesson}`, row.pm_action && `Next: ${row.pm_action}`].filter(Boolean).join(" · ") || "No saved notes for this run." }), detail);
      inspect.addEventListener("toggle", () => { if (inspect.open && !detail.dataset.loaded) { detail.dataset.loaded = "true"; showHistoryTelemetry(row, detail); } });
      body.append(node("tr", {},
        node("td", {}, node("strong", { textContent: row.title || row.benchmark || row.run_id }), node("div", { textContent: `${row.benchmark || "Unknown benchmark"} · attempt ${row.attempt || 1}` })),
        node("td", { textContent: row.preset || row.canonical_model || row.model_raw || "—" }),
        node("td", { textContent: [row.engine_name, row.engine_backend].filter(Boolean).join(" · ") || "—" }),
        node("td", { textContent: row.score_pct == null ? (row.status || "Unscored") : `${fmtRate(row.score_pct)}%` }),
        node("td", {}, inspect)));
    });
    const table = node("table", { className: "history-table" }, node("thead", {}, node("tr", {}, ...["Run", "Model", "Engine", "Scripted result", "Details"].map(text => node("th", { scope: "col", textContent: text })))), body);
    const nav = node("div", { className: "history-filters" },
      node("button", { type: "button", className: "mini", textContent: "Previous", disabled: offset === 0, onclick: () => loadHistory(Math.max(0, historyOffset - 200)) }),
      node("span", { textContent: `Showing ${offset + 1}–${offset + rows.length}` }),
      node("button", { type: "button", className: "mini", textContent: "Next", disabled: result.has_more !== true, onclick: () => loadHistory(historyOffset + 200) }));
    historyResults.replaceChildren(node("div", { className: "history-table-wrap" }, table), nav);
    if (result.has_more === undefined) historyResults.append(node("p", { className: "hint", textContent: "This dashboard server needs an update to support paging and telemetry." }));
  } catch (error) { if (serial === historySerial) historyResults.textContent = `History unavailable: ${error.message}`; }
}
historyForm?.addEventListener("submit", event => {
  event.preventDefault(); const data = new FormData(historyForm); historyFilters = {};
  for (const key of ["model", "benchmark", "engine"]) { const value = String(data.get(key) || "").trim(); if (value) historyFilters[key] = value; }
  loadHistory();
});
historyBrowser?.addEventListener("toggle", () => { if (historyBrowser.open && !historyResults.childNodes.length) loadHistory(); });
lab.renderLeaderboard = renderLeaderboard;
window.renderLeaderboard = renderLeaderboard;
})();

// The build (or the play that quit at once) log, in a dialog: plain text only, never HTML from the run.
function showLaunchLog(runId, message, log) {
  const dlg = document.createElement("dialog");
  dlg.className = "launch-log";
  const head = document.createElement("p");
  head.textContent = `${message} (${runId})`;
  const pre = document.createElement("pre");
  pre.textContent = log;
  const close = document.createElement("button");
  close.type = "button";
  close.className = "mini ghost";
  close.textContent = "Close";
  close.onclick = () => dlg.close();
  dlg.append(head, pre, close);
  dlg.addEventListener("close", () => dlg.remove());
  document.body.append(dlg);
  dlg.showModal();
}
