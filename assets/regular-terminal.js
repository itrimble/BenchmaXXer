"use strict";
// Terminals are separate SSH sessions, opened only by an explicit click.
(() => {
  const root = document.querySelector("#terminal-workspace");
  const { node, post, request, state } = window.lab;
  const storageKey = "benchmaxxer.terminals.v1";
  let restoring = false;
  let next = 0;
  const status = node("p", { className: "hint", textContent: "Checking terminal availability…" });
  const grid = node("div", { className: "terminal-grid" });
  const panes = ["Left", "Right"].map((name, index) => {
    const host = node("select", { ariaLabel: `${name} pane machine` });
    const open = node("button", { type: "button", className: "mini", textContent: "New tab", disabled: true });
    const openCode = node("button", { type: "button", className: "mini", textContent: "New OpenCode tab", disabled: true, title: "Start your own OpenCode on this machine" });
    const tabs = node("div", { className: "terminal-tabs", role: "tablist", ariaLabel: `${name} pane terminals` });
    const panels = node("div", { className: "terminal-panels" });
    const empty = node("p", { className: "hint", textContent: "Select a machine and open a terminal tab." });
    const pane = { name, index, host, open, openCode, tabs, panels, empty, sessions: new Map(), active: null };
    grid.append(node("section", { className: "terminal-pane", ariaLabel: `${name} terminal pane` },
      node("div", { className: "terminal-tools" }, node("strong", { textContent: `${name} terminal` }), host, open, openCode), tabs, empty, panels));
    return pane;
  });
  root.append(status, grid);
  let available = false;
  let openCodeAvailable = false;

  function saveSessions() {
    if (restoring) return;
    const saved = panes.flatMap(pane => [...pane.sessions.entries()]
      .filter(([, s]) => s.token)
      .map(([id, s]) => ({ pane: pane.index, host: s.host, label: s.label, token: s.token, active: pane.active === id })));
    try { sessionStorage.setItem(storageKey, JSON.stringify(saved)); }
    catch { status.textContent = "Session recovery is unavailable in this browser; avoid reloading while working."; }
  }

  async function availability() {
    try {
      const result = await request("/terminal/status");
      available = result.available;
      openCodeAvailable = available && Array.isArray(result.programs) && result.programs.includes("opencode");
      status.textContent = available ? "Open a shell on either machine. Existing benchmark jobs are left running." :
        "This dashboard is watch-only. Open the terminal-enabled dashboard to use a shell.";
    } catch {
      status.textContent = "Terminal backend is not loaded by this dashboard server yet.";
    }
    panes.forEach(pane => { pane.open.disabled = !available; pane.openCode.disabled = !openCodeAvailable; if (available && !openCodeAvailable) pane.openCode.title = "The dashboard server must be restarted to enable OpenCode tabs."; });
    if (available) await restoreSessions();
  }
  availability();
  const refreshHosts = () => {
    const names = (state.data?.hosts || []).map(h => h.host);
    for (const pane of panes) {
      const { host } = pane;
      if (!names.length || host.dataset.names === names.join(",")) continue;
      const previous = host.value;
      const initial = !host.dataset.names;
      host.replaceChildren(...names.map(name => node("option", { value: name, textContent: name })));
      if (initial) host.value = names[Math.min(pane.index, names.length - 1)];
      else if (names.includes(previous)) host.value = previous;
      host.dataset.names = names.join(",");
    }
  };
  setInterval(refreshHosts, 2000);

  // Prepare a machine for a new tab without changing or opening existing sessions.
  window.lab.selectTerminalHost = hostName => {
    refreshHosts();
    const pane = panes.find(p => p.host.value === hostName) || panes[0];
    if (![...pane.host.options].some(option => option.value === hostName)) return;
    pane.host.value = hostName;
    pane.host.focus();
  };

  function select(pane, id, focusTerminal = true) {
    pane.active = id;
    pane.empty.hidden = pane.sessions.size > 0;
    for (const [key, s] of pane.sessions) {
      const selected = key === id;
      s.panel.hidden = !selected;
      s.tab.setAttribute("aria-selected", String(selected));
      s.tab.classList.toggle("active", selected);
    }
    const current = pane.sessions.get(id);
    saveSessions();
    if (current) requestAnimationFrame(() => {
      if (pane.active === id && pane.sessions.has(id)) { current.fit.fit(); if (focusTerminal) current.term.focus(); }
    });
  }
  function bytes(b64) {
    return Uint8Array.from(atob(b64), c => c.charCodeAt(0));
  }
  async function poll(s) {
    let failures = 0;
    while (!s.stopped) {
      try {
        const result = await post("/terminal/poll", { session: s.token, cursor: s.cursor });
        if (s.stopped) return;
        failures = 0;
        s.indicator.textContent = "Session open";
        s.indicator.className = "terminal-state connected";
        s.cursor = result.cursor;
        if (result.truncated) s.term.write("\r\n[Earlier terminal output was truncated.]\r\n");
        if (result.data) s.term.write(bytes(result.data));
        if (result.closed) { s.term.write("\r\n[Connection closed.]\r\n"); s.indicator.textContent = "Closed"; s.indicator.className = "terminal-state"; s.stopped = true; break; }
      } catch (error) {
        if (s.stopped) return;
        if (error.message === "Unknown terminal session.") {
          s.term.write("\r\n[Session no longer exists on this dashboard server.]\r\n");
          s.indicator.textContent = "Session unavailable"; s.indicator.className = "terminal-state"; s.stopped = true; break;
        }
        failures++;
        s.indicator.textContent = "Reconnecting…"; s.indicator.className = "terminal-state reconnecting";
      }
      await new Promise(resolve => setTimeout(resolve, failures ? Math.min(5000, failures * 1000) : 200));
    }
  }
  function send(s, action, data) {
    s.queue = s.queue.then(() => post(`/terminal/${action}`, { session: s.token, ...data }))
      .catch(error => { s.term.write(`\r\n[${error.message}]\r\n`); });
  }
  function renderMarkdown(text, target) {
    let code = null, list = null;
    const inline = (parent, value) => {
      const parts = value.split(/(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\(https?:\/\/[^\s)]+\))/g);
      for (const part of parts) {
        if (part.startsWith("`") && part.endsWith("`")) parent.append(node("code", { textContent: part.slice(1, -1) }));
        else if (part.startsWith("**") && part.endsWith("**")) parent.append(node("strong", { textContent: part.slice(2, -2) }));
        else {
          const link = /^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/.exec(part);
          parent.append(link ? node("a", { textContent: link[1], href: link[2], target: "_blank", rel: "noopener noreferrer" }) : part);
        }
      }
    };
    for (const line of text.split("\n")) {
      if (/^```/.test(line)) { list = null; if (code) code = null; else { code = node("pre"); target.append(code); } continue; }
      if (code) { code.textContent += line + "\n"; continue; }
      const match = /^(#{1,4})\s+(.+)$/.exec(line);
      const item = /^\s*[-*]\s+(.+)$/.exec(line);
      if (item) {
        if (!list) { list = node("ul"); target.append(list); }
        const li = node("li"); inline(li, item[1]); list.append(li); continue;
      }
      list = null;
      const block = node(match ? `h${match[1].length + 1}` : "p");
      inline(block, match ? match[2] : line || " "); target.append(block);
    }
  }
  async function preview(s, path, target) {
    target.textContent = "Loading…";
    try {
      const result = await post("/terminal/preview", { host: s.host, path });
      const data = bytes(result.data);
      target.replaceChildren();
      const ext = path.toLowerCase().split(".").pop();
      const mime = { png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", gif: "image/gif", webp: "image/webp" }[ext];
      if (mime) {
        const url = URL.createObjectURL(new Blob([data], { type: mime }));
        const img = node("img", { alt: path, src: url });
        img.onload = img.onerror = () => URL.revokeObjectURL(url);
        target.append(img);
      } else {
        const text = new TextDecoder("utf-8", { fatal: true }).decode(data);
        if (ext === "md" || ext === "markdown") renderMarkdown(text, target);
        else target.append(node("pre", { textContent: text }));
      }
    } catch (error) { target.textContent = `Preview unavailable: ${error.message}`; }
  }
  async function openTab(pane, hostName, saved = null, program = "shell") {
    const id = ++next;
    const tab = node("button", { type: "button", role: "tab", textContent: `${hostName} · Terminal ${id}`, className: "mini", title: "Double-click to rename this tab" });
    const screen = node("div", { className: "terminal-screen", ariaLabel: `Terminal on ${hostName}` });
    const close = node("button", { type: "button", className: "mini", textContent: "Close terminal", title: "Ends this terminal session" });
    const clear = node("button", { type: "button", className: "mini", textContent: "Clear screen" });
    const rename = node("button", { type: "button", className: "mini", textContent: "Rename tab" });
    const copy = node("button", { type: "button", className: "mini", textContent: "Copy selection" });
    const paste = node("button", { type: "button", className: "mini", textContent: "Paste" });
    const indicator = node("span", { className: "terminal-state", textContent: saved ? "Reconnecting…" : "Connecting…", ariaLive: "polite" });
    const path = node("input", { type: "text", placeholder: "Path on host, e.g. ~/README.md", ariaLabel: "File path to preview" });
    const show = node("button", { type: "button", className: "mini", textContent: "Preview file" });
    const viewer = node("div", { className: "terminal-preview", hidden: true });
    const panel = node("div", { className: "terminal-panel" }, node("div", { className: "terminal-tools" }, indicator, rename, copy, paste, clear, close), screen,
      node("div", { className: "terminal-tools" }, path, show), viewer);
    pane.tabs.append(tab); pane.panels.append(panel);
    const term = new Terminal({ cursorBlink: true, scrollback: 10000, fontSize: 14,
      fontFamily: '"FiraCode Nerd Font Mono", "MesloLGS Nerd Font Mono", monospace', theme: { background: "#0b1118" } });
    const fit = new FitAddon.FitAddon(); term.loadAddon(fit); term.open(screen);
    const s = { host: hostName, label: saved?.label || (program === "opencode" ? `OpenCode ${id}` : `Terminal ${id}`), tab, panel, term, fit, indicator, queue: Promise.resolve(), cursor: 0, stopped: false };
    tab.textContent = `${hostName} · ${s.label}`;
    pane.sessions.set(id, s); tab.onclick = () => select(pane, id); select(pane, id);
    tab.onkeydown = event => {
      const keys = [...pane.sessions.keys()];
      const position = keys.indexOf(id);
      const target = event.key === "ArrowRight" ? keys[(position + 1) % keys.length]
        : event.key === "ArrowLeft" ? keys[(position + keys.length - 1) % keys.length]
        : event.key === "Home" ? keys[0] : event.key === "End" ? keys[keys.length - 1] : null;
      if (target == null) return;
      event.preventDefault(); select(pane, target, false); pane.sessions.get(target)?.tab.focus();
    };
    const renameTab = () => {
      const value = prompt(`Label for the ${hostName} tab:`, s.label);
      if (value === null) return;
      const label = value.replace(/[\x00-\x1f\x7f-\x9f]/g, " ").trim().slice(0, 80);
      if (!label) return;
      s.label = label;
      tab.textContent = `${hostName} · ${label}`;
      saveSessions();
    };
    rename.onclick = renameTab;
    tab.ondblclick = renameTab;
    clear.onclick = () => term.clear();
    copy.onclick = async () => {
      try {
        const selection = term.getSelection();
        if (!selection) { indicator.textContent = "Select terminal text first"; return; }
        await navigator.clipboard.writeText(selection);
        indicator.textContent = "Selection copied";
      } catch { indicator.textContent = "Clipboard access unavailable"; }
    };
    paste.onclick = async () => {
      try { term.paste(await navigator.clipboard.readText()); term.focus(); }
      catch { indicator.textContent = "Clipboard access unavailable"; }
    };
    show.onclick = () => { viewer.hidden = false; preview(s, path.value, viewer); };
    path.onkeydown = event => { if (event.key === "Enter") show.click(); };
    close.onclick = async () => {
      if (!confirm(`Close the ${hostName} terminal? Its foreground process may stop.`)) return;
      s.stopped = true;
      if (s.token) { await s.queue; await post("/terminal/close", { session: s.token }).catch(() => {}); }
      s.observer?.disconnect(); term.dispose(); tab.remove(); panel.remove(); pane.sessions.delete(id);
      if (pane.active === id) select(pane, pane.sessions.keys().next().value);
      else saveSessions();
    };
    try {
      fit.fit();
      if (saved) s.token = saved.token;
      else {
        const result = await post("/terminal/open", { host: hostName, cols: term.cols, rows: term.rows, program });
        s.token = result.session;
      }
      if (s.stopped) { await post("/terminal/close", { session: s.token }); return; }
      saveSessions();
      term.onData(data => { for (let i = 0; i < data.length; i += 400) send(s, "input", { data: data.slice(i, i + 400) }); });
      term.onResize(size => send(s, "resize", { cols: size.cols, rows: size.rows }));
      s.observer = new ResizeObserver(() => { if (pane.active === id) fit.fit(); }); s.observer.observe(screen);
      if (saved && screen.clientWidth && screen.clientHeight) send(s, "resize", { cols: term.cols, rows: term.rows });
      poll(s);
      if (pane.active === id) term.focus();
    } catch (error) { term.write(`\r\n[Could not open terminal: ${error.message}]\r\n`); }
  }
  for (const pane of panes) pane.open.onclick = () => {
    refreshHosts();
    if (pane.host.value && available) return openTab(pane, pane.host.value);
  };
  for (const pane of panes) pane.openCode.onclick = () => {
    refreshHosts();
    if (pane.host.value && openCodeAvailable) return openTab(pane, pane.host.value, null, "opencode");
  };
  async function restoreSessions() {
    let saved;
    try { saved = JSON.parse(sessionStorage.getItem(storageKey) || "[]"); }
    catch { return; }
    if (!Array.isArray(saved)) return;
    restoring = true;
    const selected = new Map();
    try {
      for (const entry of saved.slice(0, 12)) {
        if (!entry || ![0, 1].includes(entry.pane) || typeof entry.host !== "string" ||
            typeof entry.label !== "string" || typeof entry.token !== "string") continue;
        await openTab(panes[entry.pane], entry.host, entry);
        if (entry.active) selected.set(entry.pane, next);
      }
      for (const [index, id] of selected) select(panes[index], id, false);
    } finally { restoring = false; saveSessions(); }
  }
})();
