"use strict";
// Blind judging: AI models score the rubric items no script can, without knowing which model made the entry.
// People can add their own blind scores (optional, stored separately).
// Only entry codes, the benchmark and the rubric are shown; model, host, harness, tokens and the scripted score come
// back from the server only after a judgment is recorded. Every string is written with textContent.
(function () {
const lab = window.lab;
const { node, $ } = lab;
const enc = encodeURIComponent;
const MEDIA = [".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".wav", ".mp3", ".ogg", ".m4a", ".pdf"];
const st = { judge: localStorage.getItem("lab.judgeName") || "", entries: [], open: null, loading: false,
  ai: { state: "idle", log: [] }, calibration: {}, calJob: { state: "idle", log: [] }, readiness: null };

async function loadAi() {
  try {
    const [ai, cal, ready] = await Promise.all([
      lab.request("/judge/ai/status"),
      lab.request("/judge/ai/calibration"),
      lab.request("/judge/ai/readiness").catch(() => null),
    ]);
    st.ai = ai;
    st.calibration = cal.calibration || {};
    st.calJob = cal.job || { state: "idle", log: [] };
    if (ready) st.readiness = ready;
  } catch { /* optional */ }
}

function readinessLine() {
  const r = st.readiness;
  if (!r) return null;
  const idle = r.idle_judges || [];
  const busy = r.busy_hosts || [];
  const parts = [];
  if (idle.length) {
    const vis = idle.filter(j => j.vision).length;
    parts.push(`${idle.length} idle judge${idle.length === 1 ? "" : "s"} loaded` + (vis ? ` (${vis} vision)` : " (no vision judge loaded)"));
  } else {
    parts.push("0 idle judges available right now");
  }
  if (busy.length) {
    parts.push(busy.map(b => `${b.host}: ${b.reason}`).join("; "));
  }
  if (r.reference_sources != null) {
    parts.push(`${r.reference_sources} reference-quality calibration source${r.reference_sources === 1 ? "" : "s"}`);
  }
  return node("p", { className: "small muted", textContent: "Judge readiness: " + parts.join(" · ") });
}

function aiPanel() {
  const watchOnly = lab.isWatchOnly?.();
  const running = st.ai.state === "running";
  const calRunning = st.calJob?.state === "running";
  const run = node("button", { type: "button", className: "primary", disabled: watchOnly || running || calRunning,
    textContent: running ? `AI judges working… ${st.ai.done}/${st.ai.total} entries` : "Run AI judges on all entries",
    onclick: async () => {
      try { st.ai = await lab.post("/judge/ai/run", {}); render(); poll(); }
      catch (error) { lab.toast?.(error.message, "error", 4000); }
    } });
  const calBtn = node("button", { type: "button", className: "mini", disabled: watchOnly || running || calRunning,
    title: "Calibrate currently loaded idle judges against all reference-quality runs outside each judge's family",
    textContent: calRunning ? "Calibrating judges…" : "Calibrate loaded judges",
    onclick: async () => {
      try { st.calJob = await lab.post("/judge/ai/calibrate", {}); render(); poll(); }
      catch (error) { lab.toast?.(error.message, "error", 4000); }
    } });
  const promptSha = st.readiness?.prompt_sha;
  const cal = Object.entries(st.calibration).map(([k, v]) => {
    const [preset, item] = k.split("|");
    const sc = Object.entries(v.scores || {}).map(([lab_, xs]) => `${lab_} ${xs.join(",")}`).join(" · ");
    const stale = promptSha && v.prompt_sha && v.prompt_sha !== promptSha;
    const blankScores = v.scores?.blank || [];
    const blankWarn = v.blank_warning || (blankScores.length && v.max && (blankScores.reduce((a, b) => a + b, 0) / blankScores.length) > 0.1 * v.max);
    const label = stale ? "stale prompt" : v.pass ? (blankWarn ? "qualified · blank warn" : "qualified") : "failed";
    return node("tr", { className: (v.pass && !stale) ? "ok" : "miss" },
      node("td", { textContent: preset }), node("td", { textContent: item.replace(/_/g, " ") }),
      node("td", { className: "num", textContent: label }),
      node("td", { className: "small muted", textContent: `${sc} (out of ${v.max})` }));
  });
  const activeLog = (calRunning || (!running && st.calJob?.log?.length && !st.ai.log?.length)) ? st.calJob.log : st.ai.log;
  const statusNotes = [];
  if (st.ai.state !== "idle") statusNotes.push(`judging: ${st.ai.state}` + (st.ai.error ? ` — ${st.ai.error}` : ""));
  if (st.calJob?.state && st.calJob.state !== "idle") statusNotes.push(`calibration: ${st.calJob.state}` + (st.calJob.error ? ` — ${st.calJob.error}` : ""));
  return node("div", { className: "ai-judges" },
    node("p", { className: "small muted", textContent:
      "AI judges score the rubric items no script can. They see the task, one rubric item and the entry with every " +
      "model, host and family name removed; they never judge their own model family; items about what a player sees " +
      "are judged only from the game's screenshots by a vision model. A judge counts for an item only after it passes " +
      "calibration: it must tell a good entry from a degraded one and ignore text that tells it what to score." }),
    readinessLine(),
    node("div", { className: "judge-top" }, run, calBtn,
      statusNotes.length ? node("span", { className: "small muted", textContent: statusNotes.join(" · ") }) : null),
    activeLog?.length ? node("pre", { className: "judge-log", textContent: activeLog.slice(-8).join("\n") }) : null,
    cal.length ? node("details", {}, node("summary", { textContent: `Judge calibration (${cal.filter(r => r.className === "ok").length} of ${cal.length} qualified)` }),
      node("table", { className: "score-detail-table" },
        node("thead", {}, node("tr", {}, ...["Judge", "Rubric item", "Result", "Scores (good · bad · injected, or real · blank)"].map(h => node("th", { textContent: h })))),
        node("tbody", {}, ...cal))) : null);
}

let pollTimer = null;
function poll() {
  clearTimeout(pollTimer);
  pollTimer = setTimeout(async () => {
    await loadAi();
    if (st.open) await loadEntryAi(st.open.code);
    render();
    if (st.ai.state === "running" || st.calJob?.state === "running") poll(); else load();
  }, 4000);
}

async function loadEntryAi(code) {
  try {
    const res = await lab.request(`/judge/${enc(code)}/ai`);
    if (st.open?.code === code) st.open.aiRecs = res.records || [];
  } catch { /* none yet */ }
}

function judgeInput() {
  const input = node("input", { type: "text", className: "judge-name", value: st.judge, placeholder: "Your name",
    maxLength: 40, ariaLabel: "Judge name" });
  input.onchange = () => {
    st.judge = input.value.trim();
    localStorage.setItem("lab.judgeName", st.judge);
    load();
  };
  return node("label", { className: "judge-who" }, node("span", { textContent: "Judging as" }), input);
}

async function load() {
  if (st.loading) return;
  st.loading = true;
  if (!st.entries.length) {
    const body = $("#judge-body");
    if (body) body.replaceChildren(node("p", { className: "muted", textContent: "Loading judging queue…" }));
    const count = $("#judge-count");
    if (count) count.textContent = "loading…";
  }
  try {
    const res = await lab.request(`/judge/queue?judge=${enc(st.judge)}`);
    st.entries = res.entries || [];
    render();
    await loadAi();
  } catch (error) {
    st.entries = [];
    lab.toast?.("Could not load judging queue: " + error.message, "error", 4000);
  } finally {
    st.loading = false;
  }
  render();
}

function render() {
  const body = $("#judge-body");
  if (!body) return;
  const todo = st.entries.filter(e => !e.judged_by_you).length;
  $("#judge-count").textContent = `${todo} to judge · ${st.entries.length} entries`;
  const badge = $("#nav-judge-count");
  if (badge) { badge.hidden = !todo; badge.textContent = String(todo); }
  const list = node("div", { className: "judge-list" }, ...st.entries.map(e => {
    const ai = e.ai_summary;
    const aiTag = ai ? `AI ${ai.scored_items}/${ai.total_items}` + (ai.judges ? ` (${ai.judges}j)` : "") : "";
    const statusTxt = [aiTag, e.judged_by_you ? "judged by you" : null].filter(Boolean).join(" · ") || "not judged yet";
    return node("button", {
      type: "button",
      className: "judge-entry" + (st.open?.code === e.code ? " active" : "") + (e.judged_by_you ? " done" : ""),
      onclick: () => openEntry(e),
    }, node("strong", { textContent: e.label }), node("span", { className: "small muted", textContent: e.title }),
       node("span", { className: "small " + (e.judged_by_you || (ai && ai.scored_items === ai.total_items && ai.total_items > 0) ? "ok" : "muted"), textContent: statusTxt }));
  }));
  body.replaceChildren(
    aiPanel(),
    st.entries.length ? node("div", { className: "judge-layout" }, list, st.open ? entryPanel(st.open) : node("div", { className: "judge-panel muted", textContent: "Choose an entry." }))
      : node("p", { className: "muted", textContent: "No finished runs with blind-judged rubric items yet." }));
}

function openEntry(e) {
  st.open = { ...e, files: null, viewer: null, revealed: null, aiRecs: null };
  render();
  loadEntryAi(e.code).then(render);
  lab.request(`/judge/${enc(e.code)}/files`).then(res => {
    if (st.open?.code !== e.code) return;
    st.open.files = (res.entries || []).filter(f => f.type === "file");
    render();
  }, err => lab.toast?.("Files: " + err.message, "error", 3500));
}

function viewFile(code, path) {
  const ext = (path.match(/\.[^./]+$/) || [""])[0].toLowerCase();
  if (MEDIA.includes(ext)) {
    const url = `/judge/${enc(code)}/media?path=${enc(path)}`;
    const el = [".mp4", ".webm"].includes(ext) ? node("video", { controls: true, src: url })
      : [".wav", ".mp3", ".ogg", ".m4a"].includes(ext) ? node("audio", { controls: true, src: url })
      : ext === ".pdf" ? node("iframe", { className: "sandbox-frame", src: url, title: path })
      : node("img", { src: url, alt: path });
    st.open.viewer = node("div", { className: "media-preview" }, el, node("div", { className: "small muted", textContent: path }));
    render();
    return;
  }
  lab.request(`/judge/${enc(code)}/file?path=${enc(path)}`).then(f => {
    if (st.open?.code !== code) return;
    st.open.viewer = node("pre", { className: "judge-file", textContent: f.binary ? "Binary file." : (f.text || "") + (f.truncated ? "\n… (first 256 KiB)" : "") });
    render();
  }, err => lab.toast?.(err.message, "error", 3500));
}

// Unscored look items are a 0-max rating shown beside the score, never points.
const outOf = it => it.unscored ? ` · rated 0-${it.max}, unscored (never part of the points)` : ` · out of ${it.max}`;

function entryPanel(e) {
  const watchOnly = lab.isWatchOnly?.();
  const play = e.launch?.length ? node("button", {
    type: "button", className: "mini", disabled: watchOnly,
    textContent: e.launch.includes("godot") ? "▶ Play game (sandboxed)" : "🌐 Open web preview",
    onclick: async () => {
      try {
        const res = await lab.post(`/judge/${enc(e.code)}/play`, {});
        lab.toast?.(res.message, "ok", 3500);
        if (res.url) window.open(res.url, "_blank", "noopener,noreferrer");
      } catch (error) { lab.toast?.("Play failed: " + error.message, "error", 4500); }
    },
  }) : node("span", { className: "small muted", textContent: "No playable build in this entry." });

  const inputs = {};
  const rubric = e.items.map(it => {
    const input = node("input", { type: "number", min: "0", max: String(it.max), step: "0.5", required: !it.unscored, placeholder: it.unscored ? "optional" : "",
      className: "judge-score", ariaLabel: `${it.name} ${it.unscored ? "rating" : "score"} out of ${it.max}`, disabled: e.judged_by_you || !!e.revealed });
    inputs[it.key] = input;
    return node("div", { className: "judge-item" },
      node("div", {}, node("strong", { textContent: it.name }), node("span", { className: "muted", textContent: outOf(it) })),
      it.how ? node("div", { className: "small muted", textContent: "Rubric: " + it.how }) : null,
      input);
  });
  const notes = node("textarea", { className: "judge-notes", rows: 3, maxLength: 2000, placeholder: "Notes (optional): what you saw" });
  const submit = node("button", {
    type: "button", className: "primary", textContent: "Submit blind scores", disabled: watchOnly || e.judged_by_you || !!e.revealed,
    onclick: async () => {
      if (!st.judge) { lab.toast?.("Enter your name first.", "error", 3000); return; }
      const scores = {};
      for (const it of e.items) {
        const v = inputs[it.key].value;
        if (v === "" && it.unscored) continue;   // an unscored look rating is optional
        if (v === "") { lab.toast?.(`Score ${it.name} first.`, "error", 3000); return; }
        scores[it.key] = Number(v);
      }
      try {
        const res = await lab.post(`/judge/${enc(e.code)}/score`, { judge: st.judge, scores, notes: notes.value });
        e.revealed = res.reveal;
        const entry = st.entries.find(x => x.code === e.code);
        if (entry) entry.judged_by_you = true;
        render();
      } catch (error) { lab.toast?.(error.message, "error", 4500); }
    },
  });
  const reveal = e.revealed ? node("div", { className: "judge-reveal" },
    node("strong", { textContent: `Revealed: ${e.revealed.model} on ${e.revealed.host} (${e.revealed.harness})` }),
    node("span", { className: "small muted", textContent: e.revealed.scripted != null ? ` · scripted score ${e.revealed.scripted}` : "" }))
    : e.judged_by_you ? node("div", { className: "small muted", textContent: "You already judged this entry; the model is shown in Rankings." }) : null;

  const files = e.files == null ? node("p", { className: "small muted", textContent: "Loading files…" })
    : node("ul", { className: "judge-files" }, ...e.files.slice(0, 400).map(f => node("li", {},
        node("button", { type: "button", className: "fname", textContent: f.path, onclick: () => viewFile(e.code, f.path) }))));
  const recs = e.aiRecs || [];
  const aiBox = node("div", { className: "judge-ai" }, node("strong", { textContent: "AI judges' scores" }),
    ...e.items.map(it => {
      const mine = recs.filter(r => r.item === it.key);
      return node("div", { className: "judge-item" },
        node("div", {}, node("strong", { textContent: it.name }), node("span", { className: "muted", textContent: outOf(it) })),
        mine.length ? node("ul", { className: "judge-ai-list" }, ...mine.map(r => node("li", { className: "small" },
          node("b", { textContent: `${r.score}/${r.max}` }),
          node("span", { className: "muted", textContent: ` ${r.judge.replace(/^ai:/, "")} #${r.sample + 1}${r.injection ? " · flagged text aimed at the judge" : ""}: ` }),
          node("span", { textContent: r.reason || "" }))))
          : node("div", { className: "small muted", textContent: "Not judged yet (or no qualified judge for this item is loaded)." }));
    }));
  const human = node("details", { className: "judge-human" },
    node("summary", { textContent: "Score it yourself (optional; kept separate from the AI scores)" }),
    judgeInput(), ...rubric, notes, submit, reveal);
  return node("div", { className: "judge-panel" },
    node("div", { className: "judge-panel-head" }, node("h3", { textContent: `${e.label} · ${e.title}` }), play),
    node("div", { className: "judge-cols" },
      node("div", { className: "judge-browse" }, files, e.viewer || node("p", { className: "small muted", textContent: "Click a file to read it." })),
      node("div", { className: "judge-form" }, aiBox, human)));
}

window.addEventListener("hashchange", () => { if (location.hash === "#judge") load(); });
document.addEventListener("DOMContentLoaded", load);
if (document.readyState !== "loading") load();
lab.loadJudging = load;
})();
