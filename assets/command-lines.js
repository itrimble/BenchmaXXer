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
  const keysBar = document.querySelector("#cl-keys");
  const keyboardBtn = document.querySelector("#cl-keyboard");
  if (!tabsEl || !panesEl) return;

  const sessions = new Map();
  const shellCounts = new Map();
  let nextId = 0;
  let active = null;
  let focusedPane = 0;
  const activeByPane = new Map();
  let split = false;
  let available = false;
  let programs = [];
  const HARNESSES = [["opencode", "OpenCode"], ["claude", "Claude"], ["grok", "Grok"], ["deepseek", "DeepSeek"], ["minimax", "MiniMax"]];
  const HARNESS_NAMES = { opencode: "OpenCode", claude: "Claude", grok: "Grok", deepseek: "DeepSeek", minimax: "MiniMax" };
  const MODEL_NAMES = {
    "halogen-qwen3.8-flash-next": "Halogen Qwen3.8 Flash-Next",
    "flash-next": "Qwen3.8 Flash-Next",
    "flash-next-strata": "Flash-Next · Strata",
    "flash-next-vk": "Flash-Next · Vulkan",
    "flash-next-vk-dflash": "Flash-Next · Vulkan + DFlash",
    "gemma4-heretic": "Gemma 4 26B A4B",
    "gemma4-heretic-q6k": "Gemma 4 · Q6_K",
    "gemma4-heretic-q8": "Gemma 4 · Q8",
    "glm-flash": "GLM-5.3 Flash · 16K",
    "glm-flash-fast": "GLM-5.3 Flash",
    "glm-flash-2box": "GLM-5.3 Flash · 2-box",
    "glm-flash-2box-fast": "GLM-5.3 Flash · 2-box fast",
    "inkling2-mini": "Inkling 2 Mini",
    "inkling2-mini-agent": "Inkling 2 Mini · agent",
    "inkling2-mini-fast": "Inkling 2 Mini · fast",
    "libstrix-inkling2-mini": "Inkling 2 Mini · libstrix",
    "mellum": "Mellum 2.1 12B",
    "qwen27b-bf16": "Qwen3.8 27B · bf16",
    "qwen27b-q4k": "Qwen3.8 27B · Q4_K",
    "qwen27b-q6k": "Qwen3.8 27B · Q6_K",
    "qwen27b-q8": "Qwen3.8 27B · Q8",
    "deepseek41-flash": "DeepSeek V4.1 Flash",
  };
  const LAB_MODELS = Object.keys(MODEL_NAMES);

  const paneEls = [0, 1].map(index => {
    const el = node("div", { className: "cl-pane" });
    el.dataset.pane = String(index);
    const focusPane = () => setFocus(index);
    el.addEventListener("mousedown", focusPane);
    el.addEventListener("pointerdown", focusPane);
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
    updateStatus();
  }

  function sessionsInPane(index) {
    return [...sessions.values()].filter(s => s.pane === index);
  }

  function activeForPane(index) {
    return activeByPane.get(index) || null;
  }

  function revealActive() {
    const session = activeForPane(focusedPane) || active;
    if (!session || !session.screen || session.screen.hidden) return;
    const bar = keysBar ? keysBar.offsetHeight : 0;
    const viewport = window.visualViewport?.height || window.innerHeight;
    const rect = session.screen.getBoundingClientRect();
    const overlap = rect.bottom - (viewport - bar - 8);
    if (overlap > 0) window.scrollBy(0, overlap);
  }

  function bytes(b64) {
    return Uint8Array.from(atob(b64), c => c.charCodeAt(0));
  }

  function updateStatus() {
    const current = activeForPane(focusedPane) || active;
    clearBtn.disabled = !current || !available;
    if (keysBar) keysBar.hidden = !current;
    if (!current) {
      statusEl.textContent = "No session open";
      return;
    }
    if ((current.program !== "shell" && current.program !== "opencode") || current.modelName) {
      statusEl.textContent = `Session open · ${HARNESS_NAMES[current.program] || current.program}${current.modelName ? ` · ${current.modelName}` : ""} · ${current.host}`;
      return;
    }
    const host = (state.data?.hosts || []).find(h => h.host === current.host);
    const model = host?.models?.find(m => m.state === "running");
    statusEl.textContent = model
      ? `Session open · ${model.preset} · http://127.0.0.1:${model.port}/v1`
      : `Session open · ${current.host} · no model loaded`;
  }

  function select(session) {
    if (!session) return;
    active = session;
    activeByPane.set(session.pane, session);
    for (const s of sessions.values()) {
      const chosen = activeByPane.get(s.pane);
      const visible = Boolean(chosen) && s.id === chosen.id;
      s.screen.hidden = !visible;
      s.tab.classList.toggle("active", visible);
      s.tab.setAttribute("aria-selected", String(visible));
    }
    if (session.pane === 1 && !split) setSplit(true);
    setFocus(session.pane);
    requestAnimationFrame(() => {
      for (const s of sessions.values()) if (!s.screen.hidden) s.fit.fit();
      if (!window.matchMedia("(pointer: coarse)").matches) session.term.focus();
    });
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
    const kind = session.program === "shell" ? "shell" : (HARNESS_NAMES[session.program] || session.program);
    if (!confirm(`Close ${kind} on ${session.host}? Its foreground process may stop.`)) return;
    session.stopped = true;
    if (session.token) post("/terminal/close", { session: session.token }).catch(() => {});
    session.term.dispose();
    session.screen.remove();
    session.tab.remove();
    sessions.delete(session.id);
    updatePanes();
    if (activeForPane(session.pane) === session) {
      const next = sessionsInPane(session.pane).pop() || null;
      if (next) {
        activeByPane.set(session.pane, next);
        select(next);
      } else {
        activeByPane.delete(session.pane);
      }
    }
    if (active === session) active = activeForPane(focusedPane) || null;
    updateStatus();
  }

  async function openSession(host, program, model = null, modelName = "", forcePane = null) {
    if (!available) return;
    let pane = 0;
    if (forcePane !== null) {
      pane = forcePane;
    } else if (split) {
      const empty = [0, 1].find(index => sessionsInPane(index).length === 0);
      pane = empty !== undefined ? empty : focusedPane;
    }
    const screen = node("div", { className: "cl-screen", role: "tabpanel" });
    paneEls[pane].append(screen);
    const term = new Terminal({
      cursorBlink: true, scrollback: 10000,
      fontSize: window.matchMedia("(max-width: 52rem)").matches ? 12 : 14,
      fontFamily: '"FiraCode Nerd Font Mono", "MesloLGS Nerd Font Mono", monospace',
      theme: { background: "#0a1016" },
    });
    const fit = new FitAddon.FitAddon();
    term.loadAddon(fit);
    term.open(screen);
    fit.fit();
    const touch = node("button", { type: "button", className: "cl-touch", textContent: "Tap to type" });
    touch.addEventListener("click", () => { term.focus(); touch.hidden = true; });
    screen.append(touch);
    screen.addEventListener("focusin", () => { touch.hidden = true; setTimeout(revealActive, 50); });
    screen.addEventListener("focusout", () => { touch.hidden = false; });
    screen.addEventListener("pointerdown", () => { if (window.matchMedia("(pointer: coarse)").matches) term.focus(); });
    let opened;
    try {
      opened = await post("/terminal/open", { host, cols: term.cols, rows: term.rows, program, model: model || undefined });
    } catch (error) {
      term.write(`\r\n[Could not open terminal: ${error.message}]\r\n`);
      return;
    }
    const id = ++nextId;
    let label;
    if (program !== "shell") {
      label = `${HARNESS_NAMES[program] || program} ${host}${modelName ? ` · ${modelName}` : ""}`;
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
    const session = { id, host, program, model, modelName, label, term, fit, screen, tab, pane, token: opened.session, cursor: 0, stopped: false, queue: Promise.resolve() };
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
        activeByPane.delete(1);
      }
      focusedPane = 0;
      const current = activeForPane(0) || sessionsInPane(0).pop() || null;
      if (current) select(current);
    }
    panesEl.classList.toggle("single", !split);
    updatePanes();
    if (split) {
      setFocus(focusedPane);
      if (sessionsInPane(1).length === 0) {
        const leftActive = activeForPane(0);
        const candidate = sessionsInPane(0)
          .filter(session => session !== leftActive && (!leftActive || session.host !== leftActive.host))
          .sort((a, b) => b.id - a.id)[0];
        if (candidate) {
          candidate.pane = 1;
          paneEls[1].append(candidate.screen);
          activeByPane.set(1, candidate);
          select(candidate);
        } else {
          const names = (state.data?.hosts || []).map(h => h.host);
          const other = names.find(name => name !== (leftActive?.host || targetHost));
          if (other) openSession(other, "shell", null, "", 1);
        }
      } else {
        const right = activeForPane(1) || sessionsInPane(1).pop();
        if (right) select(right);
      }
    }
    requestAnimationFrame(() => {
      for (const s of sessions.values()) if (!s.screen.hidden) s.fit.fit();
    });
  }
  splitBtn.addEventListener("click", () => setSplit(!split));
  clearBtn.addEventListener("click", () => (activeForPane(focusedPane) || active)?.term.clear());

  function modelStatus(host, id) {
    const entry = (state.data?.hosts || []).find(h => h.host === host)?.models?.find(m => m.preset === id);
    if (!entry) return "";
    if (entry.state === "running") return "running";
    if (entry.present) return "installed";
    return "elsewhere";
  }

  function fillHarnessMenu(menu, host, details, harnesses) {
    menu.replaceChildren();
    for (const [id, name] of harnesses) {
      const choice = node("button", { type: "button", textContent: name, title: `Open ${name} on ${host}` });
      if (id === "opencode" || id === "grok") {
        choice.textContent = `${name} …`;
        choice.title = `Choose a model for ${name} on ${host}`;
        choice.addEventListener("click", () => fillModelMenu(menu, host, id, name, details, harnesses));
      } else {
        choice.addEventListener("click", () => { details.open = false; openSession(host, id); });
      }
      menu.append(choice);
    }
  }

  function fillModelMenu(menu, host, program, harnessName, details, harnesses) {
    const back = node("button", { type: "button", className: "cl-menu-back", textContent: "← Back" });
    back.addEventListener("click", () => fillHarnessMenu(menu, host, details, harnesses));
    const title = node("div", { className: "cl-menu-title", textContent: `${harnessName} · ${host}` });
    const def = node("button", { type: "button", textContent: "Default model", title: "Open with the harness default" });
    def.addEventListener("click", () => { details.open = false; openSession(host, program); });
    const models = LAB_MODELS.map(id => {
      const status = modelStatus(host, id);
      const button = node("button", {
        type: "button",
        textContent: `${MODEL_NAMES[id]}${status ? ` · ${status}` : ""}`,
        title: id,
      });
      button.addEventListener("click", () => {
        details.open = false;
        openSession(host, program, id, MODEL_NAMES[id]);
      });
      return button;
    });
    menu.replaceChildren(back, title, def, ...models);
    menu.scrollTop = 0;
  }

  function buildAdds() {
    if (!available) {
      addsEl.replaceChildren();
      return;
    }
    const hosts = (state.data?.hosts || []).map(h => h.host);
    const names = hosts.length ? hosts : ["strix1", "strix2"];
    const signature = names.join(",") + ":" + programs.join(",");
    if (addsEl.dataset.signature === signature) return;
    addsEl.dataset.signature = signature;
    const buttons = [];
    const harnesses = HARNESSES.filter(([id]) => programs.includes(id));
    for (const host of names) {
      const shell = node("button", { type: "button", className: "cl-add", textContent: `+ ${host}`, title: `Open a shell on ${host}` });
      shell.addEventListener("click", () => openSession(host, "shell"));
      buttons.push(shell);
      if (!harnesses.length) continue;
      const details = node("details", { className: "cl-harness" });
      details.append(node("summary", { className: "cl-add", textContent: `+ Agent ${host}` }));
      const menu = node("div", { className: "cl-menu" });
      fillHarnessMenu(menu, host, details, harnesses);
      details.append(menu);
      buttons.push(details);
    }
    addsEl.replaceChildren(...buttons);
  }

  async function availability() {
    try {
      const result = await request("/terminal/status");
      available = !!result.available;
      programs = available && Array.isArray(result.programs) ? result.programs : [];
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

  const KEYS = { esc: "\x1b", tab: "\t", ctrlc: "\x03", enter: "\r", up: "\x1b[A", down: "\x1b[B", right: "\x1b[C", left: "\x1b[D" };
  keysBar.addEventListener("click", event => {
    const key = event.target.closest("button[data-key]")?.dataset.key;
    const session = activeForPane(focusedPane) || active;
    if (!key || !session) return;
    send(session, "input", { data: KEYS[key] });
    session.term.focus();
    setTimeout(revealActive, 50);
  });
  keyboardBtn.addEventListener("click", () => (activeForPane(focusedPane) || active)?.term.focus());

  function syncKeyboardOffset() {
    const viewport = window.visualViewport;
    if (!viewport) return;
    const offset = Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop);
    document.documentElement.style.setProperty("--kb-offset", `${Math.round(offset)}px`);
  }
  window.visualViewport?.addEventListener("resize", () => { syncKeyboardOffset(); setTimeout(revealActive, 80); });
  window.visualViewport?.addEventListener("scroll", syncKeyboardOffset);
  syncKeyboardOffset();

  document.addEventListener("click", event => {
    // A menu button can replace the menu contents, detaching the click target.
    if (!event.target.isConnected) return;
    document.querySelectorAll(".cl-harness[open]").forEach(details => {
      if (!details.contains(event.target)) details.open = false;
    });
  });
  setInterval(() => { buildAdds(); updateStatus(); }, 3000);
  availability();
})();
