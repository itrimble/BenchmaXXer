"use strict";
// Live session view powered by multiplexed SSE (/events): transcript events, live in-flight token deltas
// (from egress.py model_stream.jsonl or Claude stream_event), workspace tree & file viewer, side by side.
// Strictly read-only. Every string is written with textContent.
(function () {
const lab = window.lab;
const { node, $ } = lab;
const PT = (tech, simple) => (window.plain ? window.plain.t(tech, simple) : tech);
const MAX_ROWS = 4000, CHUNKS_PER_TICK = 8, LIVE_CAP = 250000;
const GROUPS = [
  ["thinking", "Thinking", "Reasoning", ["thinking"]],
  ["text", "Messages", "Replies", ["text"]],
  ["tool", "Tools", "Commands & edits", ["tool", "result"]],
  ["step", "Steps", "Turn markers", ["step", "status", "event"]],
  ["raw", "Raw & errors", "Errors & raw", ["raw", "error"]],
];
const GROUP_OF = Object.fromEntries(GROUPS.flatMap(([g, , , kinds]) => kinds.map(k => [k, g])));
const enc = encodeURIComponent;
const bytes = n => !lab.num(n) ? "" : n >= 1048576 ? (n / 1048576).toFixed(1) + " MB" : n >= 1024 ? (n / 1024).toFixed(1) + " KB" : n + " B";
const runsState = { runs: [], fetched: 0, autoOpened: false, autoPickedPast: false, userPicked: false };
// Per-host text sizes retain the earlier shared preference as a default.
function sessionTextSize(host) {
  try {
    const value = Number((host && localStorage.getItem(`lab.session.textSize.${host}`)) || localStorage.getItem("lab.session.textSize") || "100");
    return Number.isInteger(value) && value >= 80 && value <= 180 && value % 10 === 0 ? value : 100;
  } catch { return 100; }
}


function pre(text, cls) { return node("pre", { className: cls || "", textContent: text }); }
function replaceWhenChanged(target, children) {
  const markup = children.map(child => child.outerHTML).join("");
  if (target.innerHTML !== markup) target.replaceChildren(...children);
}
function button(label, onClick, cls) { return node("button", { type: "button", className: "mini " + (cls || ""), textContent: label, onclick: onClick }); }
function controlLabel(el, icon, label) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", "session-control-icon");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", icon);
  svg.append(path);
  el.replaceChildren(svg, document.createTextNode(label));
}
const SESSION_ICONS = { pause: "M8 5v14M16 5v14", resume: "M8 5l11 7-11 7z", latest: "M12 4v12m-5-5 5 5 5-5M5 20h14", files: "M3 6h7l2 2h9v10H3z", viewer: "M3 5h18v14H3z M9 5v14", events: "M4 5h16v14H4z M8 9h8M8 13h8", expand: "M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5", restore: "M9 4v5H4M15 4v5h5M20 15h-5v5M4 15h5v5", hide: "M5 12h14" };

// ---- Safe DOM-only ANSI + Markdown Formatter (ZERO innerHTML; every string written via textContent) -----------
const ANSI_ESC_RE = /\x1b\[([0-9;]*)m|\x1b\[[0-9;?]*[A-Za-z]/g;

function appendAnsiInline(parent, text) {
  if (!text) return;
  if (!text.includes("\x1b")) {
    appendInlineMarkdown(parent, text);
    return;
  }
  let bold = false, dim = false, italic = false, under = false, fg = null;
  let last = 0;
  ANSI_ESC_RE.lastIndex = 0;
  let m;
  const emit = seg => {
    if (!seg) return;
    const classes = [];
    if (bold) classes.push("ansi-b");
    if (dim) classes.push("ansi-dim");
    if (italic) classes.push("ansi-i");
    if (under) classes.push("ansi-u");
    if (fg) classes.push("ansi-fg-" + fg);
    if (!classes.length) {
      appendInlineMarkdown(parent, seg);
    } else {
      const sp = node("span", { className: classes.join(" ") });
      appendInlineMarkdown(sp, seg);
      parent.append(sp);
    }
  };
  while ((m = ANSI_ESC_RE.exec(text)) !== null) {
    if (m.index > last) emit(text.slice(last, m.index));
    last = ANSI_ESC_RE.lastIndex;
    if (m[1] === undefined) continue; // non-SGR control sequence: strip cleanly
    const codes = (m[1] === "" ? [0] : m[1].split(";").map(Number));
    for (let i = 0; i < codes.length; i++) {
      const c = codes[i];
      if (c === 0) { bold = dim = italic = under = false; fg = null; }
      else if (c === 1) bold = true;
      else if (c === 2) dim = true;
      else if (c === 3) italic = true;
      else if (c === 4) under = true;
      else if (c === 22) { bold = false; dim = false; }
      else if (c === 23) italic = false;
      else if (c === 24) under = false;
      else if (c === 39) fg = null;
      else if (c >= 30 && c <= 37) fg = String(c - 30);
      else if (c >= 90 && c <= 97) fg = String(c - 90 + 8);
      else if (c === 38 && codes[i + 1] === 5 && codes[i + 2] != null) { i += 2; }
      else if (c === 38 && codes[i + 1] === 2 && codes[i + 4] != null) { i += 4; }
    }
  }
  if (last < text.length) emit(text.slice(last));
}

function appendInlineMarkdown(parent, text) {
  if (!text) return;
  const re = /(`[^`\n]+`|\*\*[^*\n]+?\*\*|~~[^~\n]+?~~|\*(?!\s)[^*\n]+?(?<!\s)\*)/g;
  let last = 0, m;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) parent.append(document.createTextNode(text.slice(last, m.index)));
    const tok = m[0];
    if (tok.startsWith("`")) {
      parent.append(node("code", { className: "fmt-inline-code", textContent: tok.slice(1, -1) }));
    } else if (tok.startsWith("**")) {
      parent.append(node("strong", { className: "fmt-strong", textContent: tok.slice(2, -2) }));
    } else if (tok.startsWith("~~")) {
      parent.append(node("del", { className: "fmt-del", textContent: tok.slice(2, -2) }));
    } else if (tok.startsWith("*")) {
      parent.append(node("em", { className: "fmt-em", textContent: tok.slice(1, -1) }));
    }
    last = re.lastIndex;
  }
  if (last < text.length) parent.append(document.createTextNode(text.slice(last)));
}

function makeCodeBlock(lang, codeText) {
  const copyBtn = node("button", {
    type: "button",
    className: "mini ghost fmt-code-copy",
    textContent: "Copy",
    onclick: () => lab.copyText?.(codeText, copyBtn),
  });
  return node("div", { className: "fmt-code-block" },
    node("div", { className: "fmt-code-head" },
      node("span", { className: "fmt-code-lang", textContent: lang || "code" }),
      copyBtn),
    node("pre", { className: "fmt-code-pre", textContent: codeText }));
}

function renderFormattedFragment(text) {
  const frag = document.createDocumentFragment();
  if (!text) return frag;
  const lines = String(text).replace(/\r\n/g, "\n").split("\n");
  let i = 0;
  let para = [];

  const flushPara = () => {
    if (!para.length) return;
    const p = node("p", { className: "fmt-p" });
    para.forEach((ln, idx) => {
      if (idx > 0) p.append(document.createElement("br"));
      appendAnsiInline(p, ln);
    });
    frag.append(p);
    para = [];
  };

  while (i < lines.length) {
    const line = lines[i];
    // Fenced code block (handles unclosed fences mid-stream cleanly)
    const fence = line.match(/^\s*```([A-Za-z0-9_.+-]*)\s*$/);
    if (fence) {
      flushPara();
      const lang = fence[1] || "";
      const codeLines = [];
      i++;
      while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) {
        codeLines.push(lines[i]);
        i++;
      }
      if (i < lines.length) i++;
      frag.append(makeCodeBlock(lang, codeLines.join("\n")));
      continue;
    }
    // Horizontal rule
    if (/^\s*(?:---+|___+|\*\*\*+)\s*$/.test(line)) {
      flushPara();
      frag.append(node("hr", { className: "fmt-hr" }));
      i++;
      continue;
    }
    // Headings
    const hm = line.match(/^(#{1,4})\s+(.+)$/);
    if (hm) {
      flushPara();
      const lvl = Math.min(4, hm[1].length);
      const h = node("div", { className: `fmt-h fmt-h${lvl}` });
      appendAnsiInline(h, hm[2]);
      frag.append(h);
      i++;
      continue;
    }
    // Markdown table
    if (line.includes("|") && i + 1 < lines.length && /^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lines[i + 1])) {
      flushPara();
      const splitRow = r => r.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map(c => c.trim());
      const headers = splitRow(line);
      i += 2;
      const bodyRows = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim() !== "") {
        bodyRows.push(splitRow(lines[i]));
        i++;
      }
      const tbl = node("table", { className: "fmt-table" },
        node("thead", {}, node("tr", {}, ...headers.map(h => {
          const th = node("th");
          appendAnsiInline(th, h);
          return th;
        }))),
        node("tbody", {}, ...bodyRows.map(r => node("tr", {}, ...headers.map((_, ci) => {
          const td = node("td");
          appendAnsiInline(td, r[ci] || "");
          return td;
        })))));
      frag.append(node("div", { className: "fmt-table-wrap" }, tbl));
      continue;
    }
    // Blockquote
    if (/^\s*>\s?/.test(line)) {
      flushPara();
      const bq = node("blockquote", { className: "fmt-quote" });
      const qLines = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        qLines.push(lines[i].replace(/^\s*>\s?/, ""));
        i++;
      }
      qLines.forEach((ql, idx) => {
        if (idx > 0) bq.append(document.createElement("br"));
        appendAnsiInline(bq, ql);
      });
      frag.append(bq);
      continue;
    }
    // Unordered list
    if (/^\s*[-*+]\s+/.test(line)) {
      flushPara();
      const ul = node("ul", { className: "fmt-ul" });
      while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
        const li = node("li");
        appendAnsiInline(li, lines[i].replace(/^\s*[-*+]\s+/, ""));
        ul.append(li);
        i++;
      }
      frag.append(ul);
      continue;
    }
    // Ordered list
    if (/^\s*\d+\.\s+/.test(line)) {
      flushPara();
      const ol = node("ol", { className: "fmt-ol" });
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        const li = node("li");
        appendAnsiInline(li, lines[i].replace(/^\s*\d+\.\s+/, ""));
        ol.append(li);
        i++;
      }
      frag.append(ol);
      continue;
    }
    if (!line.trim()) {
      flushPara();
      i++;
      continue;
    }
    para.push(line);
    i++;
  }
  flushPara();
  return frag;
}

function renderBodyEl(text, cls, formatted) {
  if (!formatted) return pre(text, cls);
  const wrap = node("div", { className: "fmt-md " + (cls || "") });
  wrap.dataset.rawText = text || "";
  wrap.append(renderFormattedFragment(text));
  return wrap;
}

class Session {
  constructor(slot) {
    this.slot = slot;
    this.runId = null;
    this.toolRows = new Map();
    this.follow = true;
    this.unseen = 0;
    this.busy = false;
    this.ticks = 0;
    this.query = "";
    this.fileQuery = "";
    this.errorCursor = 0;
    this.fileMtimes = new Map();
    this.viewerPositions = new Map();
    this.viewerDisplayed = null;
    this.viewerRequest = 0;
    this.updatedFiles = new Set();
    this.expandedByRun = new Map();
    this.expandedDirs = new Set();
    this.next = null;
    this.snext = null;
    this.liveReq = null;
    this.liveThink = "";
    this.liveText = "";
    this.liveTool = "";
    this.liveToolName = "";
    this.formatted = true;
    this.liveRenderTimer = null;
    this.scrollRaf = 0;

    this.title = node("h3", { className: "sess-title", textContent: "No run selected" });
    this.chips = node("span", { className: "chips" });
    this.stats = node("p", { className: "sess-stats" });
    this.slotProgress = node("div", { className: "slot-progress", hidden: true });
    this.now = node("p", { className: "sess-now" });
    this.artifactBar = node("div", { className: "artifact-bar", hidden: true });
    this.pmBar = node("div", { className: "pm-bar", hidden: true });
    this.pmSig = "";
    this.artSig = "";
    this.stream = node("div", { className: "stream", tabIndex: 0, ariaLabel: "Transcript events" });
    this.eventsWrap = node("div", { className: "events-wrap" });

    // Pinned in-flight token generation block inside the stream pane
    this.liveGenHead = node("div", { className: "live-gen-head" },
      node("span", { className: "live-dot" }),
      node("b", { textContent: "Live generation (in-flight)" }),
      node("small", { className: "live-gen-meta" }));
    this.liveThinkOut = node("div", { className: "live-pre fmt-md" });
    this.liveThinkBox = node("details", { className: "live-sub live-think", open: true, hidden: true },
      node("summary", { textContent: "Thinking…" }),
      this.liveThinkOut);
    this.liveTextOut = node("div", { className: "live-pre fmt-md" });
    this.liveTextBox = node("div", { className: "live-sub live-text", hidden: true },
      node("small", { textContent: "Assistant" }),
      this.liveTextOut);
    this.liveToolOut = pre("", "live-pre");
    this.liveToolBox = node("div", { className: "live-sub live-tool", hidden: true },
      node("small", { textContent: "Tool call" }),
      this.liveToolOut);
    this.liveGen = node("div", { className: "live-gen", hidden: true },
      this.liveGenHead, this.liveThinkBox, this.liveTextBox, this.liveToolBox);
    this.stream.append(this.eventsWrap, this.liveGen);

    this.stream.addEventListener("scroll", () => {
      if (this.programmatic) return;
      const gap = this.stream.scrollHeight - this.stream.scrollTop - this.stream.clientHeight;
      const atBottom = gap < 64;
      if (atBottom && !this.follow && !this.pausedByButton) this.setFollow(true);
      else if (!atBottom && this.follow) this.setFollow(false);
    });
    this.pauseBtn = button("Pause auto-scroll", () => { this.pausedByButton = this.follow; this.setFollow(!this.follow); });
    this.latestBtn = button("Jump to latest", () => { this.pausedByButton = false; this.setFollow(true); });
    this.errBtn = button("Errors (0)", () => this.jumpNextError(), "err-jump");
    this.errBtn.hidden = true;
    this.copyBtn = button("Copy visible events", () => this.copy());
    this.dlBtn = button("Download transcript", () => this.download());
    this.filterLabels = [];
    const fmtBox = node("input", { type: "checkbox", checked: true });
    fmtBox.onchange = () => {
      this.formatted = fmtBox.checked;
      this.rerenderFormatting();
    };
    const fmtLabel = node("label", { className: "filter f-fmt", title: "Render Markdown & ANSI terminal formatting" }, fmtBox, node("span", { textContent: "Format" }));
    const filterBoxes = [];
    const filters = node("div", { className: "filters" }, ...GROUPS.map(([group, label, plainLabel]) => {
      const box = node("input", { type: "checkbox", checked: true });
      filterBoxes.push(box);
      box.onchange = () => { this.stream.classList.toggle("hide-" + group, !box.checked); updateFilterLabel(); };
      const txt = node("span", { textContent: PT(label, plainLabel) });
      this.filterLabels.push([txt, label, plainLabel]);
      return node("label", { className: "filter f-" + group }, box, txt);
    }), fmtLabel);
    const filterSummary = node("summary", { textContent: "Filters" });
    const updateFilterLabel = () => { const count = filterBoxes.filter(box => !box.checked).length; filterSummary.textContent = count ? `Filters (${count} hidden)` : "Filters"; };
    const filterMenu = node("details", { className: "session-disclosure session-filter-menu" }, filterSummary, filters);
    this.search = node("input", { type: "search", placeholder: "Search events", ariaLabel: "Search events" });
    this.search.oninput = () => { this.query = this.search.value.trim().toLowerCase(); this.applySearch(); };
    this.count = node("span", { className: "count" });
    this.sizeSelect = node("select", { ariaLabel: `${slot ? "Right" : "Left"} session text size` },
      ...Array.from({ length: 11 }, (_, i) => {
        const value = String(80 + i * 10);
        return node("option", { value, textContent: `${value}%` });
      }));
    this.sizeSelect.value = String(sessionTextSize(null));
    this.sizeSelect.addEventListener("change", () => {
      const value = Number(this.sizeSelect.value);
      if (!Number.isInteger(value) || value < 80 || value > 180 || value % 10) return;
      this.el.style.setProperty("--session-text-scale", String(value / 100));
      if (this.run?.host) try { localStorage.setItem(`lab.session.textSize.${this.run.host}`, String(value)); } catch { /* best effort */ }
    });
    this.filesToggle = button("Hide files", () => { this.restorePaneFocus(); this.setSideVisibility(!this.filesPane.hidden, this.viewerPane.hidden, true); });
    this.viewerToggle = button("Hide viewer", () => { this.restorePaneFocus(); this.setSideVisibility(this.filesPane.hidden, !this.viewerPane.hidden, true); });
    this.eventsToggle = button("Events", () => { this.restorePaneFocus(); this.setEventsVisibility(this.stream.hidden, true); });
    this.eventsToggle.setAttribute("aria-controls", `session-events-${slot}`);
    this.stream.id = `session-events-${slot}`;
    this.filesToggle.setAttribute("aria-controls", `session-files-${slot}`);
    this.viewerToggle.setAttribute("aria-controls", `session-viewer-${slot}`);
    const moreMenu = node("details", { className: "session-disclosure session-more-menu" });
    const closeAfter = action => () => { action(); moreMenu.open = false; };
    moreMenu.append(node("summary", { textContent: "More" }), node("div", { className: "session-menu-actions" },
      button("Expand event details", closeAfter(() => this.eventsWrap.querySelectorAll("details").forEach(d => { d.open = true; }))),
      button("Collapse event details", closeAfter(() => this.eventsWrap.querySelectorAll("details").forEach(d => { d.open = false; }))),
      this.copyBtn, this.dlBtn));
    for (const menu of [moreMenu, filterMenu]) menu.addEventListener("keydown", e => { if (e.key === "Escape" && menu.open) { menu.open = false; menu.querySelector("summary").focus(); e.stopPropagation(); } });
    const tools = node("div", { className: "sess-tools" },
      node("div", { className: "session-view-controls" }, this.eventsToggle, this.filesToggle, this.viewerToggle, node("label", { className: "session-text-size" }, "Text size ", this.sizeSelect)),
      this.eventControls = node("div", { className: "session-event-controls" }, node("strong", { textContent: "Events" }), this.pauseBtn, this.latestBtn, this.errBtn, moreMenu),
      this.searchControls = node("div", { className: "session-search-controls" }, this.search, filterMenu, this.count));
    this.files = node("ul", { className: "files", ariaLabel: "Workspace files" });
    this.filesNote = node("span", { className: "pane-note" });
    this.fileFilter = node("input", {
      type: "search",
      className: "files-filter",
      placeholder: "Filter files…",
      ariaLabel: "Filter workspace files",
      hidden: true,
    });
    this.fileFilter.oninput = () => { this.fileQuery = this.fileFilter.value.trim().toLowerCase(); this.renderFiles(); };
    this.viewerHead = node("span", { className: "pane-note", textContent: "Choose a file" });
    this.viewer = node("div", { className: "viewer", tabIndex: 0, ariaLabel: "File viewer" });
    this.viewerRaw = "";
    const viewerCopy = button("Copy", () => this.copyText(this.viewerRaw, viewerCopy));
    const paneIcon = (label, icon, action) => {
      const control = button("", action, "pane-icon");
      controlLabel(control, icon, "");
      control.title = label;
      control.setAttribute("aria-label", label);
      return control;
    };
    this.filesExpand = paneIcon("Expand files", SESSION_ICONS.expand, () => this.togglePaneFocus("files"));
    this.viewerExpand = paneIcon("Expand viewer", SESSION_ICONS.expand, () => this.togglePaneFocus("viewer"));
    const filesHide = paneIcon("Hide files", SESSION_ICONS.hide, () => { this.restorePaneFocus(); this.setSideVisibility(true, this.viewerPane.hidden, true); this.filesToggle.focus(); });
    const viewerHide = paneIcon("Hide viewer", SESSION_ICONS.hide, () => { this.restorePaneFocus(); this.setSideVisibility(this.filesPane.hidden, true, true); this.viewerToggle.focus(); });
    const filesTitle = node("b", { textContent: PT("Files", "Project Files") });
    const viewerTitle = node("b", { textContent: PT("Viewer", "File Preview") });
    this.paneTitles = [filesTitle, viewerTitle];
    this.filesLimit = node("p", { className: "files-limit", hidden: true, textContent: "Only part of this workspace is listed. Search covers listed files only." });
    this.filesPane = node("div", { className: "files-pane", id: `session-files-${slot}` },
      node("div", { className: "pane-head" }, filesTitle, this.filesNote, this.fileFilter, this.filesExpand, filesHide),
      this.filesLimit, this.files);
    this.viewerPane = node("div", { className: "viewer-pane", id: `session-viewer-${slot}` }, node("div", { className: "pane-head" }, viewerTitle, this.viewerHead, viewerCopy, this.viewerExpand, viewerHide), this.viewer);
    this.side = node("div", { className: "side" }, this.filesPane);
    this.sideSplitter = lab.splitter({ axis: "y", key: `lab.split.files.${slot}`, label: "Resize files and viewer", initial: 40, min: 12, max: 85,
      container: () => this.side, apply: v => this.side.style.setProperty("--files", v + "%") });
    this.side.append(this.sideSplitter, this.viewerPane);
    this.body = node("div", { className: "sess-body" }, this.stream);
    this.streamSplitter = lab.splitter({ axis: "x", key: `lab.split.stream.${slot}`, label: "Resize transcript and files", initial: 58, min: 20, max: 85,
      container: () => this.body, apply: v => this.body.style.setProperty("--stream", v + "%") });
    this.body.append(this.streamSplitter, this.side);
    this.el = node("div", { className: "sess", hidden: true },
      node("header", { className: "sess-head" }, this.title, this.chips), this.stats, this.slotProgress, this.now, this.artifactBar, this.pmBar, tools, this.body);
    this.el.style.setProperty("--session-text-scale", String(sessionTextSize(null) / 100));
    this.setSideVisibility(true, true);
    this.setEventsVisibility(true);
  }

  savePaneVisibility() {
    if (!this.run?.host) return;
    try { localStorage.setItem(`lab.session.panes.${this.run.host}`, JSON.stringify({ files: !this.filesPane.hidden, viewer: !this.viewerPane.hidden, events: !this.stream.hidden })); } catch { /* best effort */ }
  }

  restorePaneFocus() {
    if (!this.paneFocus) return;
    const previous = this.paneFocus;
    this.paneFocus = null;
    this.setSideVisibility(previous.hideFiles, previous.hideViewer);
    this.setEventsVisibility(previous.events);
    for (const [control, label] of [[this.filesExpand, "Expand files"], [this.viewerExpand, "Expand viewer"]]) {
      controlLabel(control, SESSION_ICONS.expand, ""); control.title = label; control.setAttribute("aria-label", label);
    }
  }

  togglePaneFocus(which) {
    if (this.paneFocus) { this.restorePaneFocus(); return; }
    this.paneFocus = { hideFiles: this.filesPane.hidden, hideViewer: this.viewerPane.hidden, events: !this.stream.hidden };
    this.setSideVisibility(which !== "files", which !== "viewer");
    this.setEventsVisibility(false);
    const control = which === "files" ? this.filesExpand : this.viewerExpand;
    const label = which === "files" ? "Restore files layout" : "Restore viewer layout";
    controlLabel(control, SESSION_ICONS.restore, ""); control.title = label; control.setAttribute("aria-label", label);
  }

  setSideVisibility(hideFiles, hideViewer, save = false) {
    this.filesPane.hidden = hideFiles;
    this.viewerPane.hidden = hideViewer;
    this.sideSplitter.hidden = hideFiles || hideViewer;
    this.side.hidden = hideFiles && hideViewer;
    this.streamSplitter.hidden = this.stream.hidden || (hideFiles && hideViewer);
    this.body.classList.toggle("events-only", !this.stream.hidden && hideFiles && hideViewer);
    this.body.classList.toggle("side-only", this.stream.hidden && !(hideFiles && hideViewer));
    this.side.classList.toggle("single-pane", hideFiles !== hideViewer);
    controlLabel(this.filesToggle, SESSION_ICONS.files, "Files");
    controlLabel(this.viewerToggle, SESSION_ICONS.viewer, "Viewer");
    this.filesToggle.setAttribute("aria-pressed", String(!hideFiles));
    this.viewerToggle.setAttribute("aria-pressed", String(!hideViewer));
    this.filesToggle.setAttribute("aria-expanded", String(!hideFiles));
    this.viewerToggle.setAttribute("aria-expanded", String(!hideViewer));
    if (save) this.savePaneVisibility();
  }

  setEventsVisibility(show, save = false) {
    this.stream.hidden = !show;
    this.eventControls.hidden = !show;
    this.searchControls.hidden = !show;
    controlLabel(this.eventsToggle, SESSION_ICONS.events, "Events");
    this.eventsToggle.setAttribute("aria-pressed", String(show));
    this.eventsToggle.setAttribute("aria-expanded", String(show));
    this.setSideVisibility(this.filesPane.hidden, this.viewerPane.hidden);
    if (save) this.savePaneVisibility();
  }

  open(runId, startOffset) {
    if (this.runId === runId && startOffset === undefined) return;
    this.rememberViewerPosition();
    this.viewerDisplayed = null;
    this.viewerRequest++;
    this.runId = runId;
    if (runId && !this.expandedByRun.has(runId)) this.expandedByRun.set(runId, new Set());
    this.expandedDirs = runId ? this.expandedByRun.get(runId) : new Set();
    this.run = null;
    this.pmSig = "";
    this.artSig = "";
    this.artifactBar.hidden = true;
    this.artifactBar.replaceChildren();
    this.pmBar.hidden = true;
    this.pmBar.replaceChildren();
    this.next = startOffset === undefined ? null : startOffset;
    this.snext = null;
    this.finished = false;
    this.toolRows.clear();
    this.eventsWrap.replaceChildren();
    this.clearLiveGen();
    this.files.replaceChildren();
    this.listingKey = null;
    this.listingTruncated = false;
    this.filesLimit.hidden = true;
    this.openPath = null;
    this.fileMtimes.clear();
    this.updatedFiles.clear();
    this.fileQuery = "";
    this.fileFilter.value = "";
    this.fileFilter.hidden = true;
    this.errorCursor = 0;
    this.errBtn.hidden = true;
    this.viewerRaw = "";
    this.viewer.replaceChildren();
    this.viewer.classList.remove("viewer-video");
    this.viewerHead.textContent = "Choose a file";
    this.slotProgress.hidden = true;
    this.ticks = 0;
    this.el.hidden = !runId;
    this.pausedByButton = false;
    this.setFollow(true);
    if (runId) this.loadFiles(runId);
  }

  clearLiveGen() {
    clearTimeout(this.liveRenderTimer);
    this.liveRenderTimer = null;
    this.liveReq = null;
    this.liveThink = "";
    this.liveText = "";
    this.liveTool = "";
    this.liveToolName = "";
    this.liveGen.hidden = true;
    this.liveThinkBox.hidden = true;
    this.liveTextBox.hidden = true;
    this.liveToolBox.hidden = true;
    this.liveThinkOut.replaceChildren();
    this.liveTextOut.replaceChildren();
    this.liveToolOut.textContent = "";
  }

  paintLiveBuffers() {
    const hasAny = !!(this.liveThink || this.liveText || this.liveTool || this.liveToolName);
    this.liveGen.hidden = !hasAny;
    if (!hasAny) return;
    this.eventsWrap.querySelector(".empty-note")?.remove();
    if (this.liveThink) {
      this.liveThinkBox.hidden = false;
      this.liveThinkBox.querySelector("summary").textContent = `Thinking (${this.liveThink.length.toLocaleString()} chars)`;
      if (this.formatted) {
        this.liveThinkOut.className = "live-pre fmt-md";
        this.liveThinkOut.replaceChildren(renderFormattedFragment(this.liveThink));
      } else {
        this.liveThinkOut.className = "live-pre raw-pre";
        this.liveThinkOut.textContent = this.liveThink;
      }
    }
    if (this.liveText) {
      this.liveTextBox.hidden = false;
      if (this.formatted) {
        this.liveTextOut.className = "live-pre fmt-md";
        this.liveTextOut.replaceChildren(renderFormattedFragment(this.liveText));
      } else {
        this.liveTextOut.className = "live-pre raw-pre";
        this.liveTextOut.textContent = this.liveText;
      }
    }
    if (this.liveTool || this.liveToolName) {
      this.liveToolBox.hidden = false;
      this.liveToolBox.querySelector("small").textContent = `Tool call: ${this.liveToolName || "tool"}`;
      this.liveToolOut.textContent = this.liveTool;
    }
    if (!this.liveGen.classList.contains("done")) {
      this.liveGenHead.querySelector(".live-gen-meta").textContent = "streaming live tokens";
    }
    if (this.follow) this.scrollToEnd();
  }

  rerenderFormatting() {
    for (const el of this.eventsWrap.querySelectorAll("[data-fmt-raw]")) {
      const raw = el.dataset.fmtRaw || "";
      if (this.formatted) {
        el.className = "fmt-md";
        el.replaceChildren(renderFormattedFragment(raw));
      } else {
        el.className = "raw-pre";
        el.textContent = raw;
      }
    }
    this.paintLiveBuffers();
    if (this.follow) this.scrollToEnd();
  }

  applyDeltas(events) {
    if (!events || !events.length) return;
    for (const ev of events) {
      if (ev.req != null && this.liveReq != null && ev.req !== this.liveReq) {
        this.clearLiveGen();
      }
      if (ev.req != null) this.liveReq = ev.req;
      if (ev.channel === "think") {
        this.liveThink = (this.liveThink + (ev.text || "")).slice(-LIVE_CAP);
      } else if (ev.channel === "text") {
        this.liveText = (this.liveText + (ev.text || "")).slice(-LIVE_CAP);
      } else if (ev.channel === "tool_start") {
        this.liveToolName = ev.tool || "tool";
        this.liveTool = "";
      } else if (ev.channel === "tool") {
        if (ev.tool) this.liveToolName = ev.tool;
        this.liveTool = (this.liveTool + (ev.text || "")).slice(-LIVE_CAP);
      } else if (ev.channel === "done") {
        const meta = [];
        if (ev.reason) meta.push(ev.reason);
        if (lab.num(ev.predicted_per_second)) meta.push(`${lab.rate(ev.predicted_per_second)} t/s`);
        if (lab.num(ev.predicted_n)) meta.push(`${ev.predicted_n} tok`);
        this.liveGenHead.querySelector(".live-gen-meta").textContent = meta.length ? `finished (${meta.join(" · ")})` : "turn finished";
        this.liveGen.classList.add("done");
        continue;
      }
      this.liveGen.classList.remove("done");
    }
    if (!this.liveRenderTimer) {
      this.liveRenderTimer = setTimeout(() => {
        this.liveRenderTimer = null;
        this.paintLiveBuffers();
      }, 60);
    }
  }

  setFollow(on) {
    this.follow = on;
    if (on) { this.unseen = 0; this.scrollToEnd(); }
    controlLabel(this.pauseBtn, on ? SESSION_ICONS.pause : SESSION_ICONS.resume, on ? "Pause" : "Resume");
    this.pauseBtn.title = on ? "Pause auto-scroll" : "Resume auto-scroll";
    this.pauseBtn.setAttribute("aria-pressed", on ? "false" : "true");
    controlLabel(this.latestBtn, SESSION_ICONS.latest, this.unseen ? `Latest (${this.unseen} new)` : "Latest");
    this.latestBtn.title = "Jump to latest events";
  }

  scrollToEnd() {
    this.programmatic = true;
    const snap = () => {
      this.stream.scrollTop = this.stream.scrollHeight;
      for (const p of this.liveGen.querySelectorAll(".live-pre")) {
        if (p.scrollHeight > p.clientHeight + 2) p.scrollTop = p.scrollHeight;
      }
    };
    snap();
    cancelAnimationFrame(this.scrollRaf);
    this.scrollRaf = requestAnimationFrame(() => {
      snap();
      requestAnimationFrame(() => { this.programmatic = false; });
    });
  }

  applyRun(run) {
    if (!run || run.run_id !== this.runId) return;
    this.run = run;
    if (this.textSizeHost !== run.host) {
      this.restorePaneFocus();
      this.textSizeHost = run.host;
      let panes = null;
      try { panes = JSON.parse(localStorage.getItem(`lab.session.panes.${run.host}`)); } catch { /* use defaults */ }
      this.setSideVisibility(panes?.files !== true, panes?.viewer !== true);
      this.setEventsVisibility(panes?.events !== false);
      const size = sessionTextSize(run.host);
      this.sizeSelect.value = String(size);
      this.sizeSelect.setAttribute("aria-label", `${run.host || (this.slot ? "Right" : "Left")} session text size`);
      this.el.style.setProperty("--session-text-scale", String(size / 100));
    }
    this.paintHead();
    const picker = pickers[this.slot];
    if (picker && !runsState.runs.some(item => item.run_id === this.runId)) {
      const option = [...picker.options].find(item => item.value === this.runId);
      if (option) option.textContent = `${runLabel(run)} · no longer in run list`;
    }
    if (run.status === "done" || run.status === "failed") this.finished = true;
  }

  applyTranscriptPart(part) {
    if (!part || part.run_id !== this.runId) return;
    if (part.reset) { this.eventsWrap.replaceChildren(); this.toolRows.clear(); }
    if (this.next == null && part.start > 0) this.eventsWrap.append(this.earlierRow(part.start));
    if (this.next == null && (part.missing || !part.size)) {
      this.eventsWrap.append(node("p", {
        className: "ev k-step empty-note",
        textContent: part.missing
          ? "No transcript.jsonl yet."
          : "transcript.jsonl is empty so far. Live tokens appear below as soon as the model streams.",
      }));
    }
    this.next = part.next;
    const events = part.events || [];
    if (events.length) this.eventsWrap.querySelector(".empty-note")?.remove();
    const committed = [];
    const deltas = [];
    for (const ev of events) {
      if (ev.k === "delta") deltas.push(ev);
      else committed.push(ev);
    }
    if (deltas.length) this.applyDeltas(deltas);
    if (committed.length) {
      // Once committed assistant/tool/thinking events land, clear finished in-flight buffer
      if (committed.some(e => e.k === "text" || e.k === "tool" || e.k === "thinking") && this.liveGen.classList.contains("done")) {
        this.clearLiveGen();
      }
      this.append(committed);
    }
  }

  applyTokenPart(part) {
    if (!part || part.run_id !== this.runId) return;
    if (part.reset) this.clearLiveGen();
    this.snext = part.next;
    if (part.events?.length) this.applyDeltas(part.events);
  }

  async tickFallback() {
    if (!this.runId || this.busy) return;
    this.busy = true;
    const runId = this.runId;
    try {
      const run = await lab.request(`/run/${enc(runId)}`);
      if (runId !== this.runId) return;
      this.applyRun(run);
      if (!this.finished) {
        for (let i = 0; i < CHUNKS_PER_TICK; i++) {
          const url = `/run/${enc(runId)}/transcript` + (this.next == null ? "" : `?offset=${this.next}`);
          const part = await lab.request(url);
          if (runId !== this.runId) return;
          this.applyTranscriptPart({ run_id: runId, ...part });
          if (!part.behind) break;
        }
        try {
          const sUrl = `/run/${enc(runId)}/stream` + (this.snext == null ? "" : `?offset=${this.snext}`);
          const sPart = await lab.request(sUrl);
          if (runId === this.runId && !sPart.missing) this.applyTokenPart({ run_id: runId, ...sPart });
        } catch { /* optional live stream */ }
      }
      if (this.ticks % 5 === 0 && (!this.finished || !this.listingKey)) await this.loadFiles(runId);
    } catch (error) {
      if (runId === this.runId) this.now.textContent = "Could not read this run: " + error.message;
    } finally {
      this.ticks += 1;
      this.busy = false;
    }
  }

  paintHead() {
    const run = this.run;
    if (!run) return;
    const modelName = run.preset || run.model || "?";
    const titleIco = lab.modelIconFor?.(modelName, "icon-md");
    replaceWhenChanged(this.title, [titleIco, node("span", { textContent: `${run.host} · ${modelName} · ${run.title}` })].filter(Boolean));
    const server = run.preset ? lab.serverFor(run.host, run.preset) : null;
    const chipIco = lab.modelIconFor?.(modelName, "icon-xs");
    const modelChip = node("span", {
      className: "chip model-chip",
      title: `${run.host} running ${modelName}`,
    }, ...[chipIco, node("strong", { textContent: modelName }), node("span", { className: "model-chip-host", textContent: run.host })].filter(Boolean));
    // Trait chips describe the server as it is now, so they are shown only while this run is using it.
    const traits = run.status === "live" ? (lab.traitChips?.(run.host, run.preset) || []) : [];
    const chips = [modelChip, ...traits, lab.chip("phase " + run.phase, run.phase, run.reason || "Runner phase from state.json")];
    if (run.status !== run.phase) chips.splice(1 + traits.length, 0, lab.chip("status " + run.status, run.status, run.status === "stale" ? "state.json stopped changing: no runner is writing it" : ""));
    if (run.status === "live" && run.phase === "harness" && server?.stage) chips.push(lab.chip("stage " + server.stage.split(" ")[0], lab.STAGE_TEXT[server.stage] || server.stage, lab.STAGE_TITLE));
    chips.push(lab.chip("harness", run.harness || "?"));
    const hostObj = (lab.state.data?.hosts || []).find(h => h.host === run.host);
    const live = run.status === "live";  // today's server only describes a run that is using it now
    const presetModel = run.preset ? (hostObj?.models || []).find(m => m.preset === run.preset) : null;
    const runEng = run.synthetic
      ? (run.comfyui?.up ? { name: "ComfyUI", backend: run.comfyui.tree || "local :8188" } : { name: "Host GPU", backend: run.harness || "external" })
      : (run.receipt?.engine
        || (live && server?.engine ? { name: server.engine, backend: server.backend } : null)
        || (live ? presetModel?.engine : null)
        || (presetModel?.recipe_engine ? { name: presetModel.recipe_engine, backend: "preset" } : null)
        || (!run.preset ? { name: "Hosted API" } : null));
    const engBadge = runEng ? lab.engineBadge?.(runEng, { showBackend: true }) : null;
    if (engBadge) chips.push(engBadge);
    const hostWebUis = run.status === "live" ? (lab.live?.data?.hosts?.[run.host]?.web_uis || []) : [];
    for (const ui of hostWebUis) {
      chips.push(node("button", {
        type: "button",
        className: "mini test-btn",
        title: `Jump to ${run.host}'s desktop and open ${ui.url}`,
        textContent: `🌐 Open ${ui.name} :${ui.port}`,
        onclick: () => lab.openHostWebUi?.(run.host, ui.port, ui.name),
      }));
    }
    replaceWhenChanged(this.chips, chips);
    if (run.synthetic) {
      const c = run.comfyui;
      const comfyTxt = c?.up
        ? `ComfyUI :${c.port} (${c.tree || "default"}${c.version ? " · v" + c.version : ""}) · ${c.running || 0} running, ${c.pending || 0} queued`
        : `GPU lock held by ${run.harness || "external"}`;
      this.stats.textContent = `elapsed ${lab.clock(run.elapsed_s)} · ${comfyTxt}`;
    } else {
      const time = `harness ${lab.clock(run.elapsed_s)} of ${lab.clock(run.budget_s)} · wall ${lab.clock(run.wall_s)}`;
      const tokens = run.tokens_in != null || run.tokens_out != null ? ` · harness reports ${run.tokens_in ?? "—"} in, ${run.tokens_out ?? "—"} out tokens` : "";
      this.stats.textContent = run.status === "live" ? `${time}${tokens} · ${lab.tokLine(server, !run.preset)}` : `${time}${tokens} · ${lab.endLine(run)}`;
    }
    this.now.textContent = run.status === "live" && run.last_line ? "Now: " + run.last_line : "";
    this.paintSlotProgress(run, server);
    this.paintArtifacts(run);
    this.paintPostmortem(run);
  }

  paintArtifacts(run) {
    const meta = run.artifacts_meta;
    if (!meta || !meta.has_tar) {
      this.artifactBar.hidden = true;
      return;
    }
    const sig = JSON.stringify([run.run_id, meta.tar_mb, meta.launch_kinds, (meta.media || []).length, !!window.plain?.on]);
    if (sig === this.artSig) return;
    this.artSig = sig;
    this.artifactBar.hidden = false;
    const watchOnly = lab.isWatchOnly?.();
    const kinds = meta.launch_kinds || [];
    const btns = [];
    const mkLaunch = (mode, label, cls, title) => {
      const b = node("button", {
        type: "button",
        className: "mini " + (cls || ""),
        textContent: label,
        title: watchOnly ? "Disabled in --watch-only mode" : (title || ""),
        disabled: !!watchOnly,
        onclick: () => this.launchArtifact(mode, b),
      });
      return b;
    };
    if (kinds.includes("godot")) {
      btns.push(mkLaunch("godot", PT("▶ Play in Godot (MBP)", "▶ Play Game on Mac"), "test-btn", "Extract workspace.tar.gz and launch in Godot on this MacBook Pro"));
      btns.push(mkLaunch("godot-editor", "Edit in Godot", "ghost", "Open project.godot in Godot Editor on this MacBook Pro"));
    }
    if (kinds.includes("web")) {
      btns.push(mkLaunch("web", PT("🌐 Web Preview (MBP)", "🌐 Open in Browser"), "test-btn", "Serve extracted workspace on an isolated localhost port on this MacBook Pro"));
    }
    if (kinds.includes("build")) {
      btns.push(mkLaunch("build", PT("🔨 Build on MBP", "🔨 Build on Mac"), "ghost", "Build workspace locally (CMake / Make / npm) on this MacBook Pro"));
    }
    btns.push(mkLaunch("finder", PT("📂 Reveal on MBP", "📂 Open Folder"), "ghost", "Extract workspace.tar.gz and open in Finder on this MacBook Pro"));
    const tarSizeLabel = meta.tar_mb == null ? "?" : (meta.tar_mb > 0 ? `${meta.tar_mb} MB` : "<0.1 MB");
    btns.push(node("a", {
      className: "mini ghost art-dl",
      href: `/run/${enc(run.run_id)}/archive`,
      download: `${run.run_id}-workspace.tar.gz`,
      textContent: `⬇ workspace.tar.gz (${tarSizeLabel})`,
    }));

    const media = meta.media || [];
    const gallery = media.length ? node("div", { className: "media-strip" },
      node("span", { className: "small muted", textContent: PT(`Saved media (${media.length}):`, `Saved screenshots & media (${media.length}):`) }),
      ...media.slice(0, 8).map(m => {
        if (m.kind === "image") {
          return node("button", {
            type: "button",
            className: "media-thumb",
            title: `View ${m.path}`,
            onclick: () => this.openFile(m.path),
          },
            node("img", { src: `/run/${enc(run.run_id)}/media?path=${enc(m.path)}`, alt: m.path.split("/").pop(), loading: "lazy" }),
            node("span", { textContent: m.path.split("/").pop() }));
        }
        return node("button", {
          type: "button",
          className: "mini ghost",
          textContent: `${m.kind === "audio" ? "🔊" : m.kind === "video" ? "🎬" : "📄"} ${m.path.split("/").pop()}`,
          onclick: () => this.openFile(m.path),
        });
      })) : null;

    this.artifactBar.replaceChildren(...[
      node("div", { className: "artifact-bar-row" },
        node("span", { className: "art-label", textContent: PT("Saved Artifact", "Saved Output") }),
        node("div", { className: "artifact-btns" }, ...btns)),
      gallery,
    ].filter(Boolean));
  }

  async launchArtifact(mode, btn) {
    if (!this.runId) return;
    const old = btn.textContent;
    btn.disabled = true;
    btn.textContent = mode === "build" ? "Building on MBP…" : "Launching…";
    try {
      const res = await lab.post(`/run/${enc(this.runId)}/launch`, { mode });
      lab.toast?.(res.message || "Launched on MacBook Pro", res.ok ? "ok" : "error", 4500);
      if (res.url) {
        window.open(res.url, "_blank", "noopener,noreferrer");
      }
      if (res.log) {
        this.openPath = null;
        this.viewerHead.textContent = `MBP local build (${res.ok ? "succeeded" : "failed"})`;
        this.paintViewerText(res.log);
      }
    } catch (error) {
      lab.toast?.("Launch failed: " + error.message, "error", 4800);
    } finally {
      btn.disabled = false;
      btn.textContent = old;
    }
  }

  paintPostmortem(run) {
    const pm = run.postmortem;
    if (!pm || pm.category === "in_progress") {
      this.pmBar.hidden = true;
      return;
    }
    const sig = JSON.stringify([run.run_id, pm.category, pm.summary, pm.lesson, pm.updated_at, !!window.plain?.on]);
    if (sig === this.pmSig) return;
    this.pmSig = sig;
    this.pmBar.hidden = false;
    const wasOpen = this.pmBar.querySelector("details")?.open || false;
    const watchOnly = lab.isWatchOnly?.();

    const cats = [
      ["pass", "Passed"],
      ["partial", "Partial Pass"],
      ["inference_engine", "Inference / Context"],
      ["model_behavior", "Model Behavior"],
      ["prompt_spec", "Prompt / Spec"],
      ["harness_sandbox", "Harness / Sandbox"],
      ["runner_infra", "Runner Bug"],
      ["unclassified", "Unclassified"],
    ];
    const catSel = node("select", { ariaLabel: "Root cause category" },
      ...cats.map(([v, l]) => node("option", { value: v, textContent: l })));
    catSel.value = pm.category;
    const sumIn = node("input", { type: "text", value: pm.summary || "", placeholder: "What failed or stood out?", ariaLabel: "Failure summary" });
    const lesIn = node("textarea", { rows: 2, value: pm.lesson || "", placeholder: "Lesson learned (prompt tweak, engine flag, quant, harness fix)…", ariaLabel: "Lesson learned" });
    const actIn = node("input", { type: "text", value: pm.action_item || pm.recommendation || "", placeholder: "Next action item", ariaLabel: "Next action item" });
    const saveBtn = node("button", { type: "submit", className: "mini test-btn", textContent: "Save learning", disabled: !!watchOnly });
    const form = node("form", { className: "pm-form" },
      node("div", { className: "pm-form-row" },
        node("label", {}, "Root cause", catSel),
        node("label", {}, "Summary", sumIn)),
      node("label", {}, "Lesson learned", lesIn),
      node("div", { className: "pm-form-row" },
        node("label", {}, "Action / fix", actIn),
        saveBtn));
    form.onsubmit = async ev => {
      ev.preventDefault();
      saveBtn.disabled = true;
      saveBtn.textContent = "Saving…";
      try {
        await lab.post(`/run/${enc(run.run_id)}/postmortem`, {
          category: catSel.value,
          summary: sumIn.value,
          lesson: lesIn.value,
          action_item: actIn.value,
        });
        lab.toast?.("Learning saved to postmortem ledger", "ok", 2600);
        this.pmSig = "";
        const fresh = await lab.request(`/run/${enc(run.run_id)}`);
        this.applyRun(fresh);
        refreshRuns();
      } catch (err) {
        lab.toast?.("Save failed: " + err.message, "error", 4000);
      } finally {
        saveBtn.disabled = !!watchOnly;
        saveBtn.textContent = "Save learning";
      }
    };

    const evBits = (pm.evidence || []).map(e => node("code", { className: "pm-ev", textContent: e }));
    const details = node("details", { className: "pm-details", open: wasOpen },
      node("summary", { className: "pm-summary" },
        node("span", { className: "pm-badge " + (pm.tone || "dim"), textContent: pm.label || pm.category }),
        pm.source === "documented" ? node("span", { className: "tier-tag ok", textContent: "Documented" }) : node("span", { className: "tier-tag", textContent: "Auto-diagnosed" }),
        node("span", { className: "pm-sum-text", textContent: pm.summary || "" }),
        node("span", { className: "small muted", textContent: PT("Edit learning ▾", "Add notes ▾") })),
      node("div", { className: "pm-body" },
        evBits.length ? node("div", { className: "pm-ev-row" }, ...evBits) : null,
        pm.recommendation && pm.source !== "documented" ? node("p", { className: "small muted", textContent: "Suggested fix: " + pm.recommendation }) : null,
        pm.lesson ? node("p", { className: "pm-lesson", textContent: "Lesson: " + pm.lesson }) : null,
        form));
    this.pmBar.replaceChildren(details);
  }

  syncLabels() {
    for (const [el, tech, simple] of this.filterLabels || []) el.textContent = PT(tech, simple);
    if (this.paneTitles) {
      this.paneTitles[0].textContent = PT("Files", "Project Files");
      this.paneTitles[1].textContent = PT("Viewer", "File Preview");
    }
    const genTitle = this.liveGenHead?.querySelector("b");
    if (genTitle) genTitle.textContent = PT("Live generation (in-flight)", "AI is typing right now…");
    if (this.run) this.paintHead();
  }

  paintSlotProgress(run, server) {
    if (run.status === "live" && run.comfyui?.up) {
      const c = run.comfyui;
      this.slotProgress.hidden = false;
      let label = "", frac = 0, pulseBar = false;
      if (c.running > 0 && lab.num(c.step_pct)) {
        frac = Math.max(0.02, Math.min(1, c.step_pct / 100));
        label = `ComfyUI sampling: step ${c.step_cur}/${c.step_tot} (${c.step_pct}%)` + (c.step_timing ? ` · ${c.step_timing}` : "");
      } else if (c.running > 0) {
        frac = 1;
        pulseBar = true;
        label = `ComfyUI executing prompt (${c.running} running` + (c.pending ? `, ${c.pending} queued` : "") + ` · ${c.tree || "default"})`;
      } else {
        frac = 0;
        label = `ComfyUI ready on :${c.port} (${c.tree || "default"}) · waiting for next prompt`;
      }
      replaceWhenChanged(this.slotProgress, [
        node("div", { className: "slot-meter" },
          node("div", { className: "slot-progress-row" },
            node("span", { className: "live-dot" }),
            node("span", { textContent: label })),
          node("div", { className: "room-bar", ariaHidden: "true" },
            node("i", { className: pulseBar ? "pulse" : "", style: `width:${Math.round(frac * 100)}%` })))]);
      return;
    }
    if (run.status !== "live" || !server || !server.busy_slots) {
      this.slotProgress.hidden = true;
      return;
    }
    this.slotProgress.hidden = false;
    let label = "", frac = 0, pulseBar = false;
    if (server.stage === "prefill" && lab.num(server.prompt_progress)) {
      frac = Math.max(0, Math.min(1, server.prompt_progress));
      const tps = lab.num(server.prompt_live_tps) ? ` at ${lab.rate(server.prompt_live_tps)} tok/s` : "";
      label = PT(`Prefilling prompt: ${Math.round(frac * 100)}%${tps}`, `Reading instructions: ${Math.round(frac * 100)}%${tps}`);
    } else {
      const dec = server.decoded ?? server.n_gen_live;
      const total = lab.num(dec) && lab.num(server.remain) && server.remain >= 0 ? dec + server.remain : null;
      const eff = lab.effectiveTps?.(server);
      const tps = eff?.tps;
      if (lab.num(dec)) {
        frac = total ? Math.max(0.02, Math.min(1, dec / total)) : 0;
        label = PT(
          `Decoding turn: ${dec.toLocaleString()}` + (total ? ` / ${total.toLocaleString()} max tok` : " tok") + (lab.num(tps) ? ` · ${lab.rate(tps)} tok/s` : ""),
          `Writing reply: ${dec.toLocaleString()} tokens` + (lab.num(tps) ? ` at ${lab.rate(tps)}/sec` : "")
        );
      } else {
        pulseBar = true;
        frac = 1;
        const busyStr = lab.num(server.busy_for_s) && server.busy_for_s > 0 ? `${Math.round(server.busy_for_s)}s in-flight` : "in-flight";
        const rateQual = eff?.kind === "last" ? "last turn" : eff?.kind === "avg" ? "session avg" : "";
        const rateStr = lab.num(tps) ? `${rateQual ? rateQual + " " : ""}${lab.rate(tps)} tok/s` : "";
        label = PT(
          `Decoding turn (${busyStr}${rateStr ? ` · ${rateStr}` : ""})`,
          `Writing reply (${busyStr}${lab.num(tps) ? ` · ${rateQual ? rateQual + " " : ""}${lab.rate(tps)}/sec` : ""})`
        );
      }
    }
    const rows = [
      node("div", { className: "slot-meter" },
        node("div", { className: "slot-progress-row" },
          node("span", { className: "live-dot" }),
          node("span", { textContent: label })),
        node("div", { className: "room-bar", ariaHidden: "true" },
          node("i", { className: pulseBar ? "pulse" : "", style: `width:${Math.round(frac * 100)}%` }))),
    ];
    if (lab.num(server.slot_tokens) && lab.num(server.slot_ctx) && server.slot_ctx > 0) {
      const ctxFrac = Math.max(0, Math.min(1, server.slot_tokens / server.slot_ctx));
      const ctxPct = Math.round(ctxFrac * 100);
      const tone = ctxPct >= 90 ? "over" : ctxPct >= 75 ? "warn" : "";
      rows.push(node("div", { className: "slot-meter" },
        node("div", { className: "slot-progress-row" },
          node("span", { className: "slot-ctx-label", textContent: PT(
            `Context held: ${lab.kTok(server.slot_tokens)} / ${lab.kTok(server.slot_ctx)} (${ctxPct}%)`,
            `Working memory used: ${lab.kTok(server.slot_tokens)} of ${lab.kTok(server.slot_ctx)} tokens (${ctxPct}%)`
          ) })),
        node("div", { className: "room-bar", ariaHidden: "true" },
          node("i", { className: tone, style: `width:${ctxPct}%` }))));
    }
    replaceWhenChanged(this.slotProgress, rows);
  }

  earlierRow(start) {
    return node("div", { className: "ev k-step earlier" }, `${bytes(start)} of earlier events not loaded. `,
      button("Load from the start", () => {
        const id = this.runId;
        this.open(id, 0);
        reconnectSse();
      }));
  }

  append(events) {
    if (!events.length) return;
    const frag = document.createDocumentFragment();
    for (const ev of events) {
      const row = this.row(ev);
      if (!row) continue;
      if (this.query && !row.textContent.toLowerCase().includes(this.query)) row.classList.add("nomatch");
      frag.append(row);
    }
    const added = frag.childNodes.length;
    this.eventsWrap.append(frag);
    while (this.eventsWrap.childElementCount > MAX_ROWS) {
      const first = this.eventsWrap.firstElementChild;
      if (first.dataset.id) this.toolRows.delete(first.dataset.id);
      first.remove();
    }
    if (this.follow) this.scrollToEnd();
    else { this.unseen += added; this.setFollow(false); }
    this.updateCount();
  }

  row(ev) {
    const kind = ev.k || "raw";
    const cut = ev.cut ? node("small", { className: "cut", textContent: ` (cut at ${ev.text.length} of ${ev.cut} characters)` }) : null;
    const cls = `ev k-${kind} g-${GROUP_OF[kind] || "raw"}`;
    const fmtWrap = text => {
      const el = renderBodyEl(text || "", "", this.formatted);
      el.dataset.fmtRaw = text || "";
      return el;
    };
    if (kind === "thinking") {
      const first = (ev.text || "").split("\n")[0].slice(0, 120);
      return node("details", { className: cls, open: true }, node("summary", {}, node("b", { textContent: "Thinking" }), " ", first), fmtWrap(ev.text), cut);
    }
    if (kind === "text") return node("div", { className: cls }, node("b", { textContent: "Agent" }), fmtWrap(ev.text), cut);
    if (kind === "tool") {
      const status = node("span", { className: "tstatus", textContent: ev.status || "" });
      const body = [node("small", { textContent: "Arguments" }), pre(ev.args)];
      if (ev.output != null) body.push(node("small", { textContent: "Output" + (ev.output_cut ? ` (first ${ev.output.length} of ${ev.output_cut} characters)` : "") }), pre(ev.output));
      const path = this.pathIn(ev.args);
      if (path) body.push(button("Open " + path, () => this.openFile(path)));
      const row = node("details", { className: cls }, node("summary", {}, node("b", { textContent: ev.name }), " ", node("code", { textContent: ev.summary }), " ", status), ...body);
      if (ev.id) { row.dataset.id = ev.id; this.toolRows.set(ev.id, row); }
      return row;
    }
    if (kind === "result") {
      const into = ev.id && this.toolRows.get(ev.id);
      const label = node("small", { textContent: "Result" + (ev.status ? ` (${ev.status})` : "") + (ev.cut ? ` (first ${ev.text.length} of ${ev.cut} characters)` : "") });
      if (into) {
        into.append(label, pre(ev.text));
        const status = into.querySelector(".tstatus");
        if (status && ev.status) status.textContent = ev.status;
        if (this.query && into.textContent.toLowerCase().includes(this.query)) into.classList.remove("nomatch");
        return null;
      }
      return node("details", { className: cls }, node("summary", {}, node("b", { textContent: "Result" }), " ", (ev.text || "").split("\n")[0].slice(0, 100)), label, pre(ev.text));
    }
    if (kind === "error") return node("div", { className: cls }, node("b", { textContent: "Error " }), pre(ev.text), cut);
    if (kind === "raw") return node("div", { className: cls }, pre(ev.text), cut);
    return node("div", { className: cls, textContent: ev.text || "" });
  }

  pathIn(args) {
    let parsed = null;
    try { parsed = JSON.parse(args); } catch { return null; }
    const value = parsed && (parsed.filePath || parsed.file_path || parsed.path);
    return typeof value === "string" && value.startsWith("/work/") && value.length > 6 ? value.slice(6) : null;
  }

  applySearch() {
    for (const row of this.eventsWrap.children) row.classList.toggle("nomatch", !!this.query && !row.textContent.toLowerCase().includes(this.query));
    this.updateCount();
  }

  updateCount() {
    const total = this.eventsWrap.childElementCount;
    const hits = this.query ? this.eventsWrap.querySelectorAll(".ev:not(.nomatch)").length : total;
    this.count.textContent = this.query ? `${hits} of ${total} events match` : `${total} events`;
    const errs = this.eventsWrap.querySelectorAll(".k-error").length;
    this.errBtn.hidden = errs === 0;
    if (errs > 0) this.errBtn.textContent = `Errors (${errs})`;
  }

  jumpNextError() {
    const errs = [...this.eventsWrap.querySelectorAll(".k-error")];
    if (!errs.length) return;
    const target = errs[this.errorCursor % errs.length];
    this.errorCursor = (this.errorCursor + 1) % errs.length;
    this.pausedByButton = true;
    this.setFollow(false);
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    lab.pulseElement?.(target);
  }

  visibleText() {
    const parts = [...this.eventsWrap.children].filter(row => row.offsetParent !== null).map(row => row.innerText.trim()).filter(Boolean);
    if (!this.liveGen.hidden) {
      if (this.liveThink) parts.push(`[Thinking (live)]\n${this.liveThink}`);
      if (this.liveText) parts.push(`[Assistant (live)]\n${this.liveText}`);
      if (this.liveTool || this.liveToolName) parts.push(`[Tool call: ${this.liveToolName || "tool"}]\n${this.liveTool}`);
    }
    return parts.join("\n\n");
  }

  copy() { this.copyText(this.visibleText(), this.copyBtn); }

  async download() {
    if (!this.runId) return;
    const old = this.dlBtn.textContent;
    this.dlBtn.disabled = true;
    this.dlBtn.textContent = "Downloading…";
    try {
      const resp = await fetch(`/run/${enc(this.runId)}/transcript.txt`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const text = await resp.text();
      const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${this.runId}-transcript.txt`;
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      lab.toast?.(`Downloaded full transcript (${bytes(blob.size)})`, "ok", 2600);
    } catch (err) {
      lab.toast?.("Download failed: " + err.message, "error", 3600);
    } finally {
      this.dlBtn.disabled = false;
      this.dlBtn.textContent = old;
    }
  }

  async copyText(text, btn) {
    const old = btn.textContent;
    try {
      await navigator.clipboard.writeText(text);
      btn.textContent = "Copied";
      lab.toast?.("Copied to clipboard", "ok", 1800);
    } catch {
      btn.textContent = "Copy failed";
      lab.toast?.("Clipboard copy failed", "error", 2400);
    }
    setTimeout(() => { btn.textContent = old; }, 1500);
  }

  async loadFiles(runId) {
    if (!runId) return;
    let listing;
    try { listing = await lab.request(`/run/${enc(runId)}/files`); } catch (error) { this.filesNote.textContent = error.message; return; }
    if (runId !== this.runId) return;
    this.filesNote.textContent = listing.source === "host" ? `live on ${listing.host}, read-only over SSH`
      : listing.source === "tar" ? "from workspace.tar.gz, saved after the run" : (listing.note || "none");
    this.listingTruncated = !!listing.truncated;
    this.filesLimit.hidden = !this.listingTruncated;
    const key = JSON.stringify([listing.entries, listing.truncated, listing.source]);
    if (key === this.listingKey) return;
    const hadPrev = this.listingKey !== null;
    const before = hadPrev ? (this.entries || []).find(e => e.path === this.openPath) : null;
    this.listingKey = key;
    this.entries = listing.entries;
    this.source = listing.source;
    for (const e of listing.entries || []) {
      if (e.type !== "file") continue;
      const sig = `${e.mtime}:${e.size}`;
      const prevSig = this.fileMtimes.get(e.path);
      if (hadPrev && prevSig !== sig) this.updatedFiles.add(e.path);
      this.fileMtimes.set(e.path, sig);
    }
    this.fileFilter.hidden = (listing.entries || []).length < 7;
    this.renderFiles();
    const now = listing.entries.find(e => e.path === this.openPath);
    if (now && before && (now.mtime !== before.mtime || now.size !== before.size)) this.openFile(this.openPath, true);
  }

  renderFiles() {
    const q = this.fileQuery;
    const hidden = path => {
      if (q) return false;
      const parts = path.split("/");
      for (let i = 1; i < parts.length; i++) {
        if (!this.expandedDirs.has(parts.slice(0, i).join("/"))) return true;
      }
      return false;
    };
    const entries = (this.entries || []).filter(e => {
      if (hidden(e.path)) return false;
      if (q) return e.type === "file" && e.path.toLowerCase().includes(q);
      return true;
    });
    const directoryButtons = new Map();
    const items = entries.map(e => {
      const depth = q ? 0 : e.path.split("/").length - 1;
      const name = q ? e.path : e.path.split("/").pop();
      const updated = this.updatedFiles.has(e.path);
      const li = node("li", { className: "f-" + e.type + (e.path === this.openPath ? " on" : "") + (updated ? " f-updated" : ""), style: `--depth:${depth}` });
      li.dataset.path = e.path;
      if (e.type === "dir") {
        const closed = !this.expandedDirs.has(e.path) || e.collapsed;
        const dirButton = node("button", { type: "button", className: "fname", textContent: (closed ? "▸ " : "▾ ") + name + "/",
          title: e.collapsed ? "Not expanded by the lab (dependency or cache folder)" : "", disabled: !!e.collapsed,
          onclick: () => { if (this.expandedDirs.has(e.path)) this.expandedDirs.delete(e.path); else this.expandedDirs.add(e.path); this.renderFiles(); this.directoryButtons.get(e.path)?.focus(); } });
        dirButton.setAttribute("aria-expanded", String(!closed));
        directoryButtons.set(e.path, dirButton);
        li.append(dirButton);
      } else if (e.type === "file") {
        if (updated) li.append(node("i", { className: "f-dot", title: "Created or modified during this live session" }));
        li.append(
          node("button", { type: "button", className: "fname", textContent: name, onclick: () => this.openFile(e.path) }),
          node("small", { textContent: bytes(e.size) }));
      } else {
        li.append(node("span", { className: "fname", textContent: name, title: e.type === "link" ? "Symlink: never followed" : "Not a regular file" }),
          node("small", { textContent: e.type }));
      }
      return li;
    });
    this.directoryButtons = directoryButtons;
    this.files.replaceChildren(...(items.length ? items : [node("li", { className: "f-none", textContent: q ? (this.listingTruncated ? "No matches among the listed files." : "No files match filter.") : this.source === "host" ? "No files yet." : this.source === "tar" ? "The saved workspace is empty." : "No workspace." })]));
  }

  paintViewerText(text) {
    this.viewerRaw = text || "";
    if (!text) { this.viewer.replaceChildren(); return; }
    const lines = text.split("\n");
    if (lines.length > 4000) {
      this.viewer.replaceChildren(node("pre", { className: "viewer-plain", textContent: text }));
      return;
    }
    const frag = document.createDocumentFragment();
    for (let i = 0; i < lines.length; i++) {
      frag.append(node("div", { className: "vline" },
        node("span", { className: "vnum", textContent: String(i + 1) }),
        node("span", { className: "vtxt", textContent: lines[i] })));
    }
    this.viewer.replaceChildren(frag);
  }

  rememberViewerPosition() {
    if (!this.viewerDisplayed) return;
    this.viewerPositions.set(this.viewerDisplayed, { top: this.viewer.scrollTop, left: this.viewer.scrollLeft });
    if (this.viewerPositions.size > 200) this.viewerPositions.delete(this.viewerPositions.keys().next().value);
  }

  async openFile(path, quiet) {
    if (!quiet && this.paneFocus?.hideViewer !== undefined) this.restorePaneFocus();
    if (!quiet && this.viewerPane.hidden) this.setSideVisibility(this.filesPane.hidden, false, true);
    const runId = this.runId;
    const key = JSON.stringify([runId, path]);
    if (!quiet && path === this.openPath && this.viewerDisplayed === key) return;
    this.rememberViewerPosition();
    const request = ++this.viewerRequest;
    if (path !== this.openPath) this.markdownMode = "preview";
    this.openPath = path;
    this.updatedFiles.delete(path);
    for (const row of this.files.querySelectorAll("li.f-file")) {
      const selected = row.dataset.path === path;
      row.classList.toggle("on", selected);
      if (selected) {
        row.classList.remove("f-updated");
        row.querySelector(".f-dot")?.remove();
      }
    }
    const fv = window.fileViewer;
    const ext = fv.extOf(path);
    this.viewer.classList.toggle("viewer-video", [".mp4", ".webm"].includes(ext));
    const restorePosition = () => {
      this.viewerDisplayed = key;
      const position = this.viewerPositions.get(key) || { top: 0, left: 0 };
      this.viewer.scrollTop = position.top;
      this.viewer.scrollLeft = position.left;
    };
    if (fv.isMedia(path) && this.source !== "none") {
      this.viewerRaw = "";
      this.viewerHead.textContent = `${path} · ${this.source === "host" ? "live " : ""}preview`;
      fv.renderMedia(this.viewer, this.runId, path);
      restorePosition();
      return;
    }
    if (!quiet) this.viewerHead.textContent = path + " · loading…";
    try {
      const file = await lab.request(`/run/${enc(runId)}/file?path=${enc(path)}`);
      if (request !== this.viewerRequest || runId !== this.runId) return;
      if (this.viewerDisplayed === key) this.rememberViewerPosition();
      this.viewerHead.textContent = `${path} · ${bytes(file.size)}` + (file.truncated ? " · first 256 KiB" : "") + (file.source === "host" ? " · live" : "");
      if (file.binary) {
        this.paintViewerText("Binary file: not shown inline. Use Reveal on MBP or workspace.tar.gz download to inspect.");
      } else if ((ext === ".md" || ext === ".markdown") && window.markdownit) {
        this.viewerRaw = file.text || "";
        const toggle = button("Show source", () => { this.markdownMode = this.markdownMode === "preview" ? "source" : "preview"; paintMarkdown(); }, "ghost");
        const paintMarkdown = () => {
          if (this.markdownMode === "source") {
            this.paintViewerText(file.text);
            toggle.textContent = "Show preview";
          } else {
            fv.renderMarkdown(this.viewer, this.runId, path, file.text, target => this.openFile(target));
            toggle.textContent = "Show source";
          }
          this.viewer.prepend(node("div", { className: "viewer-bar" }, ...[toggle, fv.openNativeButton(this.runId, path)].filter(Boolean)));
        };
        paintMarkdown();
      } else if (ext === ".svg" && !file.truncated) {
        fv.renderSvg(this.viewer, this.runId, path, file.text, () => this.paintViewerText(file.text));
      } else if (ext === ".html" || ext === ".htm") {
        this.paintViewerText(file.text);
        const toggle = node("button", {
          type: "button",
          className: "mini ghost",
          textContent: "Preview HTML (sandboxed)",
          onclick: () => {
            if (toggle.dataset.mode === "preview") {
              toggle.dataset.mode = "source";
              toggle.textContent = "Preview HTML (sandboxed)";
              this.paintViewerText(file.text);
            } else {
              toggle.dataset.mode = "preview";
              toggle.textContent = "Show HTML source";
              const iframe = node("iframe", { className: "sandbox-frame", title: `Sandboxed preview of ${path}` });
              iframe.setAttribute("sandbox", "allow-scripts");
              iframe.setAttribute("srcdoc", file.text || "");
              this.viewer.replaceChildren(
                node("p", { className: "small muted", textContent: "Sandboxed null-origin preview (cannot access lab APIs or network)." }),
                iframe);
            }
          },
        });
        this.viewer.prepend(node("div", { className: "viewer-bar" }, toggle));
      } else {
        this.paintViewerText(file.text);
        fv.addTextBar(this.viewer, this.runId, path);
      }
      restorePosition();
    } catch (error) {
      if (request !== this.viewerRequest || runId !== this.runId) return;
      this.viewerHead.textContent = `${path} · ${error.message}`;
      this.paintViewerText("");
      restorePosition();
    }
  }
}

const sessions = [new Session(0), new Session(1)];
const pickers = [node("select", { ariaLabel: "Run on the left" }), node("select", { ariaLabel: "Run on the right" })];

// ---- Multiplexed EventSource (/events) ------------------------------------------------------------------------
let sse = null;
let sseKey = "";
let sseReconnectTimer = null;

let lastSseMode = "warn";
function setSsePill(mode, text) {
  lastSseMode = mode;
  const el = $("#sse-status");
  if (!el) return;
  const shown = mode === "ok" ? PT("Live updates", "Live updates")
    : mode === "bad" ? PT("Reconnecting…", "Reconnecting…")
    : PT("Connecting…", "Connecting…");
  el.className = "pill sse-pill " + mode;
  el.replaceChildren(node("i", { className: "dot " + (mode === "ok" ? "on" : mode === "bad" ? "off" : "") }), shown);
}

function buildSseUrl() {
  const ids = [];
  const offsets = [];
  const soffsets = [];
  for (const s of sessions) {
    if (!s.runId || ids.includes(s.runId)) continue;
    ids.push(s.runId);
    if (s.next != null) offsets.push(`${s.runId}:${s.next}`);
    if (s.snext != null) soffsets.push(`${s.runId}:${s.snext}`);
  }
  const params = new URLSearchParams();
  params.set("live", "1");
  if (ids.length) params.set("runs", ids.join(","));
  if (offsets.length) params.set("offsets", offsets.join(","));
  if (soffsets.length) params.set("soffsets", soffsets.join(","));
  const known = Object.values(lab.live?.lastT || {});
  if (known.length) params.set("since", String(Math.min(...known)));
  return "/events?" + params.toString();
}

function closeSse() {
  clearTimeout(sseReconnectTimer);
  sseReconnectTimer = null;
  if (sse) {
    sse.close();
    sse = null;
  }
  lab.setSseActive?.(false);
}

let sseHadDrop = false;
function reconnectSse(force) {
  if (document.hidden || typeof EventSource === "undefined") return;
  const idsKey = sessions.map(s => `${s.runId || ""}:${s.next === 0 ? "0" : ""}`).join("|");
  if (!force && sse && sseKey === idsKey) return;
  closeSse();
  sseKey = idsKey;
  setSsePill("warn", "Connecting SSE…");
  const es = new EventSource(buildSseUrl());
  sse = es;
  es.addEventListener("ready", () => {
    setSsePill("ok", "SSE live");
    lab.setSseActive?.(true);
    if (sseHadDrop) {
      sseHadDrop = false;
      lab.toast?.("Live SSE stream reconnected", "ok", 2200);
    }
  });
  es.addEventListener("live", event => {
    try { lab.applyLive?.(JSON.parse(event.data)); } catch { /* ignore malformed frame */ }
  });
  es.addEventListener("run", event => {
    try {
      const detail = JSON.parse(event.data);
      sessions.forEach(s => { if (s.runId === detail.run_id) s.applyRun(detail); });
    } catch { /* ignore */ }
  });
  es.addEventListener("transcript", event => {
    try {
      const part = JSON.parse(event.data);
      sessions.forEach(s => { if (s.runId === part.run_id) s.applyTranscriptPart(part); });
    } catch { /* ignore */ }
  });
  es.addEventListener("token", event => {
    try {
      const part = JSON.parse(event.data);
      sessions.forEach(s => { if (s.runId === part.run_id) s.applyTokenPart(part); });
    } catch { /* ignore */ }
  });
  es.onerror = () => {
    setSsePill("bad", "SSE reconnecting…");
    lab.setSseActive?.(false);
    if (!sseHadDrop) {
      sseHadDrop = true;
      lab.toast?.("SSE stream interrupted — falling back to polling & reconnecting", "warn", 3500);
    }
    if (sse === es) {
      es.close();
      sse = null;
      clearTimeout(sseReconnectTimer);
      sseReconnectTimer = setTimeout(() => reconnectSse(true), 2500);
    }
  };
}

function build() {
  const box = $("#sessions");
  box.append(sessions[0].el, lab.splitter({ axis: "x", key: "lab.split.sessions", label: "Resize the two sessions", initial: 50, min: 20, max: 80,
    container: () => box, apply: v => box.style.setProperty("--left", v + "%") }), sessions[1].el);
  pickers.forEach((select, i) => {
    select.onchange = () => {
      runsState.userPicked = true;
      runsState.autoPickedPast = false;
      sessions[i].open(select.value || null);
      layout();
      syncSessionQuick();
      reconnectSse(true);
    };
    $("#session-pickers").append(node("label", {}, i ? "Right " : "Left ", select));
  });
}

function layout() {
  const both = !!(sessions[0].runId && sessions[1].runId);
  $("#sessions").classList.toggle("two", both);
  $("#sessions").classList.toggle("empty", !sessions[0].runId && !sessions[1].runId);
}

function liveRunsOrdered() {
  const order = (lab.state.data?.hosts || []).map(h => h.host);
  const rank = host => {
    const idx = order.indexOf(host);
    return idx >= 0 ? idx : 99;
  };
  // Real agent runs come before synthetic host jobs (GPU locks, sandboxes) for the same box, so the page opens on
  // the work a model is doing rather than on a ComfyUI or container log.
  const synthetic = r => (r.synthetic ? 1 : 0);
  const sorted = runsState.runs
    .filter(r => r.status === "live")
    .slice()
    .sort((a, b) => (synthetic(a) - synthetic(b))
      || (rank(a.host) - rank(b.host))
      || (Number(b.started) || 0) - (Number(a.started) || 0)
      || String(a.host || "").localeCompare(String(b.host || ""), undefined, { numeric: true }));
  const byHost = [];
  for (const run of sorted) {
    if (!byHost.some(x => x.host === run.host)) byHost.push(run);
  }
  return byHost;
}

function livePairIds() {
  return liveRunsOrdered().map(r => r.run_id).slice(0, 2);
}

function setSessionPair(leftId, rightId, pulseIndex) {
  runsState.userPicked = true;
  runsState.autoPickedPast = false;
  sessions[0].open(leftId || null);
  sessions[1].open(rightId || null);
  fillPickers();
  layout();
  syncSessionQuick();
  reconnectSse(true);
  if (typeof pulseIndex === "number" && sessions[pulseIndex]?.runId) {
    lab.pulseElement?.(sessions[pulseIndex].el);
  }
}

function syncSessionQuick() {
  const box = $("#session-quick");
  if (!box) return;
  const live = liveRunsOrdered().slice(0, 2);
  const leftId = sessions[0].runId || null;
  const rightId = sessions[1].runId || null;
  const hasTwoOpen = !!(leftId && rightId);

  if (!live.length && !hasTwoOpen) {
    box.hidden = true;
    box.replaceChildren();
    delete box.dataset.quickSignature;
    return;
  }
  box.hidden = false;

  const items = [];
  if (live.length >= 2) {
    const [a, b] = live;
    const isBoth = (leftId === a.run_id && rightId === b.run_id) || (leftId === b.run_id && rightId === a.run_id);
    const isAOnly = (leftId === a.run_id && !rightId) || (!leftId && rightId === a.run_id);
    const isBOnly = (leftId === b.run_id && !rightId) || (!leftId && rightId === b.run_id);

    const seg = node("div", { className: "segmented", role: "group", ariaLabel: "Live machine focus" },
      node("button", {
        type: "button",
        className: "seg-btn" + (isBoth ? " active" : ""),
        ariaPressed: isBoth ? "true" : "false",
        title: `Show ${a.host} (left) and ${b.host} (right) side by side`,
        textContent: "Both live",
        onclick: () => setSessionPair(a.run_id, b.run_id),
      }),
      node("button", {
        type: "button",
        className: "seg-btn" + (isAOnly ? " active" : ""),
        ariaPressed: isAOnly ? "true" : "false",
        title: `Focus only ${a.host} full-width`,
        textContent: `${a.host} only`,
        onclick: () => setSessionPair(a.run_id, null, 0),
      }),
      node("button", {
        type: "button",
        className: "seg-btn" + (isBOnly ? " active" : ""),
        ariaPressed: isBOnly ? "true" : "false",
        title: `Focus only ${b.host} full-width`,
        textContent: `${b.host} only`,
        onclick: () => setSessionPair(b.run_id, null, 0),
      }));
    items.push(seg);
  } else if (live.length === 1) {
    const only = live[0];
    const isOnly = (leftId === only.run_id && !rightId) || (!leftId && rightId === only.run_id);
    items.push(node("button", {
      type: "button",
      className: "mini " + (isOnly ? "test-btn" : "ghost"),
      ariaPressed: isOnly ? "true" : "false",
      textContent: isOnly ? `Watching live (${only.host})` : `Watch live (${only.host})`,
      onclick: () => setSessionPair(only.run_id, null, 0),
    }));
  }

  if (hasTwoOpen) {
    items.push(node("button", {
      type: "button",
      className: "mini ghost",
      title: "Swap left and right session panes",
      textContent: "⇄ Swap",
      onclick: () => setSessionPair(rightId, leftId),
    }));
  }
  const signature = JSON.stringify([live.map(run => [run.run_id, run.host]), leftId, rightId]);
  if (box.dataset.quickSignature !== signature) {
    box.replaceChildren(...items);
    box.dataset.quickSignature = signature;
  }
}

function runLabel(r) {
  return [r.host || "Unknown host", r.preset || r.model, r.title, r.status || "status unknown"].filter(Boolean).join(" · ");
}

function fillPickers() {
  pickers.forEach((select, i) => {
    const current = sessions[i].runId || "";
    const ordered = runsState.runs.slice().sort((a, b) => (a.synthetic ? 1 : 0) - (b.synthetic ? 1 : 0));
    const options = [["", i ? "— none —" : "Choose a run"], ...ordered.map(r => [r.run_id, runLabel(r)])];
    if (current && !options.some(([id]) => id === current)) {
      const previous = sessions[i].run;
      options.push([current, previous?.run_id === current
        ? `${runLabel(previous)} · no longer in run list`
        : "Previously selected run · unavailable"]);
    }
    const signature = JSON.stringify(options);
    if (select.dataset.optionsSignature !== signature) {
      select.replaceChildren(...options.map(([value, label]) => new Option(label, value)));
      select.dataset.optionsSignature = signature;
    }
    if (select.value !== current) select.value = current;
  });
  syncSessionQuick();
  renderRunsExplorer();
}

// ---- Runs Explorer (filterable history & live runs table above sessions) --------------------------------------
const explorerState = { status: "all", query: "", sig: "" };

function renderRunsExplorer(force) {
  const summary = $("#runs-explorer-summary");
  const body = $("#runs-explorer-body");
  if (!summary || !body) return;
  const runs = runsState.runs || [];
  const counts = { live: 0, done: 0, failed: 0, stale: 0, aborted: 0 };
  for (const r of runs) if (r.status in counts) counts[r.status] += 1;
  const parts = Object.entries(counts).filter(([, n]) => n > 0).map(([k, n]) => `${n} ${k}`);
  summary.textContent = runs.length
    ? `${PT("Runs explorer", "All coding tests")} · ${runs.length} ${PT("runs", "tests")} (${parts.join(" · ")})`
    : PT("Runs explorer · no runs recorded yet", "All coding tests · none recorded yet");

  const leftId = sessions[0].runId || "";
  const rightId = sessions[1].runId || "";
  const sig = JSON.stringify({
    pl: !!window.plain?.on,
    st: explorerState.status,
    q: explorerState.query,
    l: leftId,
    r: rightId,
    runs: runs.map(x => [x.run_id, x.status, x.phase, Math.floor((x.elapsed_s || 0) / 10), x.tokens_in, x.tokens_out, x.transcript_bytes, x.error]),
  });
  if (!force && sig === explorerState.sig) return;
  explorerState.sig = sig;

  if (!body.querySelector(".runs-exp-bar")) {
    const search = node("input", {
      type: "search",
      className: "runs-exp-search",
      placeholder: "Filter runs by host, model, task, harness…",
      ariaLabel: "Filter benchmark runs",
      value: explorerState.query,
    });
    search.oninput = () => { explorerState.query = search.value.trim().toLowerCase(); renderRunsExplorer(true); };
    body.replaceChildren(
      node("div", { className: "runs-exp-bar" },
        node("div", { className: "runs-exp-chips", role: "group", ariaLabel: "Filter runs by status" }),
        search),
      node("div", { className: "table-scroll runs-exp-wrap" }));
  }

  const chipsEl = body.querySelector(".runs-exp-chips");
  chipsEl.replaceChildren(...[
    ["all", `All (${runs.length})`],
    ["live", `Live (${counts.live})`],
    ["done", `Done (${counts.done})`],
    ["failed", `Failed (${counts.failed})`],
    ["stale", `Stale (${counts.stale})`],
    ["aborted", `Aborted (${counts.aborted})`],
  ].map(([key, label]) => node("button", {
    type: "button",
    className: "filter-chip" + (explorerState.status === key ? " active" : ""),
    ariaPressed: explorerState.status === key ? "true" : "false",
    textContent: label,
    onclick: () => { explorerState.status = key; renderRunsExplorer(true); },
  })));

  const q = explorerState.query;
  const filtered = runs.filter(r => {
    if (explorerState.status !== "all" && r.status !== explorerState.status) return false;
    if (q) {
      const hay = [r.host, r.preset, r.model, r.title, r.benchmark, r.harness, r.status, r.error, r.run_id].filter(Boolean).join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const wrap = body.querySelector(".runs-exp-wrap");
  if (!filtered.length) {
    wrap.replaceChildren(node("p", { className: "hint", textContent: "No runs match this filter." }));
    return;
  }

  const hostsOrder = (lab.state.data?.hosts || []).map(h => h.host);
  const table = node("table", { className: "bench-table runs-exp-table" },
    node("thead", {}, node("tr", {},
      ...["Status", "Host", "Model & Task", "Elapsed / Budget", "Tokens & Log", "Outcome", "Open"].map(h => node("th", { scope: "col", textContent: h })))),
    node("tbody", {}, ...filtered.map(r => {
      const hi = Math.max(0, hostsOrder.indexOf(r.host));
      const inLeft = leftId === r.run_id;
      const inRight = rightId === r.run_id;
      const tokStr = (r.tokens_in != null || r.tokens_out != null)
        ? `${lab.kTok(r.tokens_in || 0)} in · ${lab.kTok(r.tokens_out || 0)} out`
        : "—";
      const logStr = r.transcript_bytes ? bytes(r.transcript_bytes) : "";
      const outcome = r.score?.scripted != null
        ? `score ${r.score.scripted}/${r.score.of}`
        : r.error ? String(r.error).slice(0, 64)
        : r.status === "live" ? (r.last_line ? String(r.last_line).slice(0, 52) : r.phase)
        : r.status === "done" ? "completed"
        : r.status;
      return node("tr", { className: (inLeft || inRight) ? "on" : "" },
        node("td", {},
          lab.chip("status " + r.status, r.status),
          r.harness ? node("span", { className: "small muted", textContent: " " + r.harness }) : null),
        node("td", {}, node("span", { className: "runs-host" },
          node("i", { className: "dot", style: `background:${lab.ACCENTS[hi % lab.ACCENTS.length]}` }),
          r.host || "—")),
        node("td", {},
          node("div", { className: "runs-model-cell" },
            lab.modelIconFor?.(r.preset || r.model, "icon-sm"),
            node("div", {},
              node("strong", { textContent: r.preset || r.model || "—" }),
              node("div", { className: "small muted", textContent: r.title || r.benchmark || "" })))),
        node("td", { className: "mono-cell", textContent: r.budget_s != null ? `${lab.clock(r.elapsed_s)} / ${lab.clock(r.budget_s)}` : lab.clock(r.elapsed_s) }),
        node("td", { className: "mono-cell" },
          node("div", { textContent: tokStr }),
          logStr ? node("div", { className: "small muted", textContent: logStr + (r.resumes ? ` · ${r.resumes}× resumed` : "") }) : null),
        node("td", { className: "runs-outcome " + (r.error ? "err" : "muted"), title: r.error || r.last_line || "", textContent: outcome }),
        node("td", {}, node("div", { className: "runs-open-btns" },
          node("button", {
            type: "button",
            className: "mini " + (inLeft ? "test-btn" : "ghost"),
            textContent: inLeft ? "Left ●" : "Left",
            onclick: () => setSessionPair(r.run_id, rightId === r.run_id ? null : rightId, 0),
          }),
          node("button", {
            type: "button",
            className: "mini " + (inRight ? "test-btn" : "ghost"),
            textContent: inRight ? "Right ●" : "Right",
            onclick: () => setSessionPair(leftId === r.run_id ? null : leftId, r.run_id, 1),
          }))));
    })));
  wrap.replaceChildren(table);
}

function openSession(runId, scroll = true) {
  const liveRuns = livePairIds();
  const pair = liveRuns.length > 1 && liveRuns.includes(runId) ? liveRuns : [runId, null];
  const focusIdx = Math.max(0, pair.indexOf(runId));
  sessions[0].open(pair[0]);
  sessions[1].open(pair[1]);
  fillPickers();
  layout();
  reconnectSse(true);
  if (scroll) {
    if (lab.state.layoutMode === "tabs") lab.setView?.("session");
    $("#session").scrollIntoView({ behavior: "smooth", block: "start" });
    sessions[focusIdx]?.stream.focus({ preventScroll: true });
    lab.pulseElement?.(sessions[focusIdx]?.el);
  }
}

// Reuse the run index already fetched for Live session; do not open or affect a run until selected.
let overviewActivitySig = "";
function renderOverviewActivity(runs, error = false) {
  const box = $("#overview-activity-list");
  if (!box) return;
  const live = runs.filter(r => r.status === "live");
  const agents = live.filter(r => !r.synthetic);
  const current = agents.length ? agents : live;
  const recent = runs.filter(r => r.status !== "live").slice(0, 2);
  const selected = [...current, ...recent];
  const sig = JSON.stringify([error, selected.map(r => [r.run_id, r.host, r.title, r.preset, r.model, r.status])]);
  if (sig === overviewActivitySig) return;
  overviewActivitySig = sig;
  if (error) { box.replaceChildren(node("p", { className: "hint", textContent: "Run list unavailable. Open Live session to retry." })); return; }
  if (!selected.length) { box.replaceChildren(node("p", { className: "hint", textContent: "No runs found yet. Live and recent work will appear here." })); return; }
  const labels = { live: "Running", done: "Completed", failed: "Failed", stale: "Stale", aborted: "Aborted" };
  box.replaceChildren(...selected.map(run => node("button", {
    type: "button", className: "overview-activity-row", onclick: () => {
      if (history.replaceState) history.replaceState(null, "", "#session");
      openSession(run.run_id);
    },
  }, node("span", { className: "overview-activity-copy" },
      node("strong", { textContent: run.title || run.benchmark || run.model || "Untitled run" }),
      node("span", { textContent: [run.host, run.preset || run.model].filter(Boolean).join(" · ") || "Host not reported" })),
    node("span", { className: "overview-activity-state", textContent: labels[run.status] || run.status || "Unknown" }))));
}

async function refreshRuns() {
  try {
    const body = await lab.request("/runs");
    runsState.runs = body.runs || [];
    renderOverviewActivity(runsState.runs);
    runsState.matrices = body.matrices || [];
    runsState.fetched = Date.now();
    lab.setLeaderboardRuns?.(runsState.runs);
    // Batch (matrix) cards were removed from Watch AI Work on 2026-11-26: their ids are throwaway agent labels and
    // finished or abandoned batches never leave. Rankings already lists every run.
    fillPickers();
    const liveFirst = liveRunsOrdered()[0] || runsState.runs.find(r => r.status === "live");
    if (!runsState.autoOpened && !sessions[0].runId) {
      runsState.autoOpened = true;
      if (liveFirst) {
        runsState.autoPickedPast = false;
        openSession(liveFirst.run_id, false);
      } else if (runsState.runs[0]) {
        runsState.autoPickedPast = true;
        openSession(runsState.runs[0].run_id, false);
      } else {
        reconnectSse(true);
      }
    } else if (runsState.autoPickedPast && !runsState.userPicked && liveFirst) {
      runsState.autoPickedPast = false;
      openSession(liveFirst.run_id, false);
    }
  } catch (error) {
    renderOverviewActivity([], true);
    $("#session-note").textContent = "Run list unavailable: " + error.message;
  }
}

function loop() {
  if (!document.hidden) {
    if (Date.now() - runsState.fetched > 10000) refreshRuns();
    if (!lab.live?.sseActive) {
      sessions.forEach(s => s.tickFallback());
    } else {
      // Keep workspace files refreshed every 5s while SSE pushes transcript/tokens/state/live
      sessions.forEach(s => {
        s.ticks += 1;
        if (s.runId && s.ticks % 5 === 0 && (!s.finished || !s.listingKey)) s.loadFiles(s.runId);
      });
    }
  }
  setTimeout(loop, document.hidden ? 5000 : 1000);
}

document.addEventListener("visibilitychange", () => {
  if (document.hidden) closeSse();
  else reconnectSse(true);
});

let lastLiveRunsSig = "";
lab.onLive = () => {
  sessions.forEach(s => { if (s.run) s.paintHead(); });
  const liveSig = (lab.live?.data?.runs || []).map(r => `${r.run_id}:${r.status}`).join(",");
  if (liveSig && liveSig !== lastLiveRunsSig) {
    lastLiveRunsSig = liveSig;
    refreshRuns();
  }
};
lab.openSession = openSession;
lab.rerenderSessions = () => {
  setSsePill(lastSseMode, lastSseMode === "ok" ? "SSE live" : "Connecting SSE…");
  sessions.forEach(s => s.syncLabels());
  syncSessionQuick();
  renderRunsExplorer(true);
};
build();
layout();
lab.start();
lab.pollLive();
refreshRuns();
reconnectSse(true);
loop();
})();
