"use strict";
// Command Lines: one tab bar, quick-add shells and OpenCode per host, and a split view.
// Terminals are separate SSH sessions opened only by an explicit click.
(() => {
  const { node, request, post, state } = window.lab;
  const tabsEl = document.querySelector("#cl-tabs");
  const addsEl = document.querySelector("#cl-adds");
  const panesEl = document.querySelector("#cl-panes");
  const statusEl = document.querySelector("#cl-status");
  const noteEl = document.querySelector("#cl-note");
  const splitBtn = document.querySelector("#cl-split");
  const clearBtn = document.querySelector("#cl-clear");
  if (!tabsEl || !panesEl) return;

  const sessions = new Map();
  const shellCounts = new Map();
  let nextId = 0;
  let active = null;
  let focusedPane = 0;
  let split = false;
  let available = false;
  let openCodeAvailable = false;

  const paneEls = [0, 1].map(index => {
    const el = node("div", { className: "cl-pane" });
    el.dataset.pane = String(index);
    el.addEventListener("mousedown", () => setFocus(index));
    panesEl.append(el);
    return el;
  });
  panesEl.classList.add("single");
  updatePanes();

  function updatePanes() {
    paneEls.forEach((el, index) => {
      const hasSession = [...sessions.values()].some(s => s.pane === index);
      el.classList.toggle("empty", !hasSession);
    });
  }

  function setFocus(index) {
    focusedPane = index;
    paneEls.forEach((el, i) => el.classList.toggle("focused", i === index && split));
  }

  function bytes(b64) {
    return Uint8Array.from(atob(b64), c => c.charCodeAt(0));
  }

  function updateStatus() {
    clearBtn.disabled = !active || !available;
    if (!active) {
      statusEl.textContent = "No session open";
      return;
    }
    const host = (state.data?.hosts || []).find(h => h.host === active.host);
    const model = host?.models?.find(m => m.state === "running");
    statusEl.textContent = model
      ? `Session open · ${model.preset} · http://127.0.0.1:${model.port}/v1`
      : `Session open · ${active.host} · no model loaded`;
  }

  function select(session) {
    if (!session) return;
    active = session;
    for (const s of sessions.values()) {
      s.screen.hidden = s.id !== session.id;
      s.tab.classList.toggle("active", s.id === session.id);
      s.tab.setAttribute("aria-selected", String(s.id === session.id));
    }
    if (session.pane === 1 && !split) setSplit(true);
    setFocus(session.pane);
    updateStatus();
    requestAnimationFrame(() => { session.fit.fit(); session.term.focus(); });
  }

  function send(session, action, data) {
    session.queue = session.queue
      .then(() => post(`/terminal/${action}`, { session: session.token, ...data }))
      .catch(error => session.term.write(`\r\n[${error.message}]\r\n`));
  }

  async function poll(session) {
    let failures = 0;
    while (!session.stopped) {
      try {
        const result = await post("/terminal/poll", { session: session.token, cursor: session.cursor });
        if (session.stopped) return;
        failures = 0;
        session.cursor = result.cursor;
        if (result.truncated) session.term.write("\r\n[Earlier terminal output was truncated.]\r\n");
        if (result.data) session.term.write(bytes(result.data));
        if (result.closed) {
          session.term.write("\r\n[Connection closed.]\r\n");
          session.stopped = true;
          break;
        }
      } catch (error) {
        if (session.stopped) return;
        if (error.message === "Unknown terminal session.") {
          session.term.write("\r\n[Session no longer exists on this dashboard server.]\r\n");
          session.stopped = true;
          break;
        }
        failures += 1;
      }
      await new Promise(resolve => setTimeout(resolve, failures ? Math.min(5000, failures * 1000) : 200));
    }
  }

  function closeSession(session) {
    if (!confirm(`Close the ${session.host} ${session.program === "opencode" ? "OpenCode" : "shell"}? Its foreground process may stop.`)) return;
    session.stopped = true;
    if (session.token) post("/terminal/close", { session: session.token }).catch(() => {});
    session.term.dispose();
    session.screen.remove();
    session.tab.remove();
    sessions.delete(session.id);
    updatePanes();
    if (active === session) {
      const next = [...sessions.values()].filter(s => s.pane === session.pane).pop() || [...sessions.values()].pop();
      active = next || null;
      if (next) select(next); else updateStatus();
    }
  }

  async function openSession(host, program) {
    if (!available) return;
    const pane = split && focusedPane === 1 ? 1 : 0;
    const screen = node("div", { className: "cl-screen", role: "tabpanel" });
    paneEls[pane].append(screen);
    const term = new Terminal({
      cursorBlink: true, scrollback: 10000, fontSize: 14,
      fontFamily: '"FiraCode Nerd Font Mono", "MesloLGS Nerd Font Mono", monospace',
      theme: { background: "#0a1016" },
    });
    const fit = new FitAddon.FitAddon();
    term.loadAddon(fit);
    term.open(screen);
    fit.fit();
    let opened;
    try {
      opened = await post("/terminal/open", { host, cols: term.cols, rows: term.rows, program });
    } catch (error) {
      term.write(`\r\n[Could not open terminal: ${error.message}]\r\n`);
      return;
    }
    const id = ++nextId;
    let label;
    if (program === "opencode") {
      label = `OpenCode ${host}`;
    } else {
      const count = (shellCounts.get(host) || 0) + 1;
      shellCounts.set(host, count);
      label = `${host} shell${count}`;
    }
    const tab = node("button", { type: "button", className: "cl-tab", role: "tab", textContent: label });
    const close = node("span", { className: "cl-tab-x", title: `Close ${label}`, textContent: "×", role: "button", tabIndex: 0 });
    close.addEventListener("click", event => { event.stopPropagation(); closeSession(session); });
    close.addEventListener("keydown", event => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      event.stopPropagation();
      closeSession(session);
    });
    tab.append(close);
    const session = { id, host, program, label, term, fit, screen, tab, pane, token: opened.session, cursor: 0, stopped: false, queue: Promise.resolve() };
    sessions.set(id, session);
    updatePanes();
    tab.addEventListener("click", () => select(session));
    tabsEl.append(tab);
    select(session);
    term.onData(data => { for (let i = 0; i < data.length; i += 400) send(session, "input", { data: data.slice(i, i + 400) }); });
    term.onResize(size => send(session, "resize", { cols: size.cols, rows: size.rows }));
    new ResizeObserver(() => { if (!screen.hidden) fit.fit(); }).observe(screen);
    poll(session);
  }

  function setSplit(next) {
    split = next;
    splitBtn.setAttribute("aria-pressed", String(split));
    if (!split) {
      for (const session of sessions.values()) {
        if (session.pane !== 1) continue;
        session.pane = 0;
        paneEls[0].append(session.screen);
      }
      focusedPane = 0;
      if (active) select(active);
    }
    panesEl.classList.toggle("single", !split);
    if (split) setFocus(focusedPane);
    updatePanes();
    requestAnimationFrame(() => {
      for (const s of sessions.values()) if (!s.screen.hidden) s.fit.fit();
    });
  }
  splitBtn.addEventListener("click", () => setSplit(!split));
  clearBtn.addEventListener("click", () => active?.term.clear());

  function buildAdds() {
    if (!available) {
      addsEl.replaceChildren();
      return;
    }
    const hosts = (state.data?.hosts || []).map(h => h.host);
    const names = hosts.length ? hosts : ["strix1", "strix2"];
    const signature = names.join(",") + ":" + String(openCodeAvailable);
    if (addsEl.dataset.signature === signature) return;
    addsEl.dataset.signature = signature;
    const buttons = [];
    for (const host of names) {
      const shell = node("button", { type: "button", className: "cl-add", textContent: `+ ${host}`, title: `Open a shell on ${host}` });
      shell.addEventListener("click", () => openSession(host, "shell"));
      buttons.push(shell);
      if (openCodeAvailable) {
        const agent = node("button", { type: "button", className: "cl-add", textContent: `+ OpenCode ${host}`, title: `Open OpenCode on ${host}` });
        agent.addEventListener("click", () => openSession(host, "opencode"));
        buttons.push(agent);
      }
    }
    addsEl.replaceChildren(...buttons);
  }

  async function availability() {
    try {
      const result = await request("/terminal/status");
      available = !!result.available;
      openCodeAvailable = available && Array.isArray(result.programs) && result.programs.includes("opencode");
    } catch {
      available = false;
    }
    noteEl.hidden = available;
    noteEl.textContent = available
      ? "Terminal tabs reconnect after a reload in this browser tab while the dashboard server is running. Close a terminal explicitly when finished; closing it can end its foreground process."
      : "This dashboard is watch-only. Open the terminal-enabled dashboard to use a shell.";
    splitBtn.disabled = !available;
    clearBtn.disabled = !available;
    buildAdds();
  }

  setInterval(() => { buildAdds(); updateStatus(); }, 3000);
  availability();
})();
