"use strict";
// Code space: Write Code editor, local-model agent and host run, plus the Command Lines switch.
(() => {
  const { state, request, post } = window.lab;
  const FILES_KEY = "benchmaxxer.files.v1";
  const CURRENT_KEY = "benchmaxxer.file.current";
  const FILE_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.py$/;
  const buffer = document.querySelector("#code-buffer");

  const gutter = document.querySelector("#code-gutter");
  const filenameInput = document.querySelector("#code-filename");
  const newFileBtn = document.querySelector("#code-new-file");
  const filesDetails = document.querySelector("#code-files");
  const fileMenu = document.querySelector("#code-file-menu");
  const promptBox = document.querySelector("#code-prompt");
  const output = document.querySelector("#code-output-text");
  const log = document.querySelector("#code-log");
  const note = document.querySelector("#code-note");
  const runBtn = document.querySelector("#code-run");
  const sendBtn = document.querySelector("#code-send");
  const write = document.querySelector("#code-write");
  const terminal = document.querySelector("#code-terminal");
  const modeWrite = document.querySelector("#cmode-write");
  const modeTerminal = document.querySelector("#cmode-terminal");
  const targetSelect = document.querySelector("#code-target-select");
  const agentSelect = document.querySelector("#code-agent-select");
  if (!buffer) return;

  let targetHost = "strix1";
  let targetModel = "";
  let panel = "agent";
  let available = false;

  let files = {};
  try { files = JSON.parse(localStorage.getItem(FILES_KEY) || "{}") || {}; } catch { files = {}; }
  if (!files || typeof files !== "object" || Array.isArray(files)) files = {};
  let currentFile = localStorage.getItem(CURRENT_KEY) || Object.keys(files)[0] || "main.py";
  if (!FILE_RE.test(currentFile)) currentFile = "main.py";
  if (typeof files[currentFile] !== "string") files[currentFile] = "";
  filenameInput.value = currentFile;
  buffer.value = files[currentFile];

  function paintGutter() {
    const lines = buffer.value.split("\n").length;
    let text = "";
    for (let n = 1; n <= lines; n += 1) text += n + "\n";
    gutter.textContent = text;
    gutter.scrollTop = buffer.scrollTop;
  }
  function save() {
    files[currentFile] = buffer.value;
    try {
      localStorage.setItem(FILES_KEY, JSON.stringify(files));
      localStorage.setItem(CURRENT_KEY, currentFile);
    } catch { /* storage may be unavailable */ }
  }

  function renderFileList() {
    const names = Object.keys(files).sort((a, b) => a.localeCompare(b));
    fileMenu.replaceChildren(...names.map(name => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = name === currentFile ? `${name} · open` : name;
      button.addEventListener("click", () => { filesDetails.open = false; openFile(name); });
      return button;
    }));
    const fresh = document.createElement("button");
    fresh.type = "button";
    fresh.textContent = "+ New file";
    fresh.addEventListener("click", () => { filesDetails.open = false; newFile(); });
    fileMenu.append(fresh);
  }

  function updatePlaceholder() {
    promptBox.placeholder = `Ask the agent to build or change ${currentFile}…`;
    promptBox.setAttribute("aria-label", `Agent prompt for ${currentFile}`);
  }

  function openFile(name) {
    if (!FILE_RE.test(name)) return;
    if (name === currentFile) return;
    save();
    const exists = Object.prototype.hasOwnProperty.call(files, name);
    if (!exists) {
      files[name] = files[currentFile];
      delete files[currentFile];
    }
    currentFile = name;
    if (typeof files[currentFile] !== "string") files[currentFile] = "";
    filenameInput.value = currentFile;
    buffer.value = files[currentFile];
    paintGutter();
    save();
    updatePlaceholder();
    renderFileList();
    buffer.focus();
  }

  filenameInput.addEventListener("change", () => {
    const name = filenameInput.value.trim();
    if (!FILE_RE.test(name)) {
      filenameInput.value = currentFile;
      filenameInput.title = "Use a .py file name, letters, digits, dot, dash or underscore.";
      return;
    }
    filenameInput.title = "";
    openFile(name);
  });
  filenameInput.addEventListener("keydown", event => { if (event.key === "Enter") filenameInput.blur(); });
  function newFile() {
    let index = 1;
    let name = "untitled.py";
    while (Object.prototype.hasOwnProperty.call(files, name)) name = `untitled-${++index}.py`;
    files[name] = "";
    currentFile = name;
    filenameInput.value = name;
    buffer.value = "";
    paintGutter();
    save();
    updatePlaceholder();
    renderFileList();
    buffer.focus();
  }
  newFileBtn.addEventListener("click", newFile);
  buffer.addEventListener("input", () => { paintGutter(); save(); });
  buffer.addEventListener("scroll", () => { gutter.scrollTop = buffer.scrollTop; });
  buffer.addEventListener("keydown", event => {
    if (event.key !== "Tab") return;
    event.preventDefault();
    const start = buffer.selectionStart;
    const end = buffer.selectionEnd;
    buffer.setRangeText("    ", start, end, "end");
    paintGutter(); save();
  });
  paintGutter();

  function showMessage(who, text, cls) {
    const wrap = document.createElement("div");
    wrap.className = "code-msg" + (cls ? " " + cls : "");
    const kicker = document.createElement("span");
    kicker.className = "code-kicker";
    kicker.textContent = who;
    const body = document.createElement("span");
    body.textContent = text;
    wrap.append(kicker, body);
    log.append(wrap);
    log.scrollTop = log.scrollHeight;
    return wrap;
  }

  function setMode(name) {
    const writing = name !== "terminal";
    modeWrite.classList.toggle("active", writing);
    modeTerminal.classList.toggle("active", !writing);
    modeWrite.setAttribute("aria-selected", String(writing));
    modeTerminal.setAttribute("aria-selected", String(!writing));
    write.hidden = !writing;
    terminal.hidden = writing;
  }
  modeWrite.addEventListener("click", () => setMode("write"));
  modeTerminal.addEventListener("click", () => setMode("terminal"));

  const HINTS = {
    agent: "The agent rewrites the file here; Run executes it on the target machine. You read the log.",
    chat: "Ask about the code without changing the workspace. The reply stays in this panel.",
    compare: "Run the same prompt against two models and read both replies side by side.",
  };
  const SEND_LABEL = { agent: "Send to agent", chat: "Send", compare: "Compare" };
  function paintSendLabel() {
    if (sendBtn.textContent !== "Working…") sendBtn.textContent = SEND_LABEL[panel] || SEND_LABEL.agent;
  }
  document.querySelectorAll(".code-seg-btn").forEach(button => {
    button.addEventListener("click", () => {
      panel = button.dataset.cpanel;
      document.querySelectorAll(".code-seg-btn").forEach(other => {
        const on = other === button;
        other.classList.toggle("active", on);
        other.setAttribute("aria-selected", String(on));
      });
      document.querySelector("#code-modehint").textContent = HINTS[panel] || HINTS.agent;
      paintSendLabel();
    });
  });

  const AGENTS = {
    local: { name: "Local", hint: "Agent edits apply to the editor; Run executes the file with python3 on the target machine." },
    claude: { name: "Claude Code", hint: "Claude Code edits the file in a temporary workspace on the target host; edits return to this editor." },
    grok: { name: "Grok", hint: "Grok edits the file in a temporary workspace on the target host; edits return to this editor." },
    deepseek: { name: "DeepSeek", hint: "DeepSeek Harness edits the file on the target host. It needs DEEPSEEK_API_KEY on that host." },
    minimax: { name: "MiniMax", hint: "MiniMax rewrites the file from this Mac; Run executes it on the target machine." },
  };

  function agentId() {
    return AGENTS[agentSelect.value] ? agentSelect.value : "local";
  }
  function agentLabel() {
    const id = agentId();
    if (id === "local") return targetModel ? `${targetModel} · ${targetHost}` : `${targetHost} · no model loaded`;
    return id === "minimax" ? `${AGENTS[id].name} · this Mac` : `${AGENTS[id].name} · ${targetHost}`;
  }

  function paintAvailability() {
    const id = agentId();
    runBtn.disabled = !available;
    sendBtn.disabled = !available || (id === "local" && !targetModel);
    document.querySelector("#code-agent-model").textContent = agentLabel();
    if (!available) {
      note.textContent = "This dashboard is watch-only. Open the terminal-enabled dashboard to run code or send prompts.";
      runBtn.title = "Watch-only dashboard";
      sendBtn.title = "Watch-only dashboard";
      return;
    }
    if (id === "local" && !targetModel) {
      note.textContent = "No model is loaded on the target machine. Load one to send prompts; Python runs still work.";
      sendBtn.title = "No model is loaded on the target machine";
      return;
    }
    note.textContent = AGENTS[id].hint;
    runBtn.title = `Run ${currentFile} on ${targetHost}`;
    sendBtn.title = `Send this request with ${AGENTS[id].name}`;
  }

  function target() {
    const hosts = (state.data?.hosts || []).filter(h => h.online && (h.models || []).some(m => m.state === "running"));
    const signature = hosts.map(h => h.host + ":" + (h.models.find(m => m.state === "running")?.preset || "")).join("|");
    if (targetSelect.dataset.signature !== signature) {
      targetSelect.dataset.signature = signature;
      const previous = targetSelect.value || targetHost;
      targetSelect.replaceChildren(...hosts.map(h => {
        const model = h.models.find(m => m.state === "running")?.preset || "no model";
        const option = document.createElement("option");
        option.value = h.host;
        option.textContent = `${h.host} · ${model}`;
        return option;
      }));
      if (hosts.some(h => h.host === previous)) targetSelect.value = previous;
    }
    const host = hosts.find(h => h.host === targetSelect.value) || hosts[0];
    targetHost = host?.host || "strix1";
    targetModel = host?.models?.find(m => m.state === "running")?.preset || "";
    document.querySelector("#code-output-host").textContent = targetHost;
    const shown = output.textContent.trim();
    if (/^ian@\S+ ~\/work \$$/.test(shown)) output.textContent = `ian@${targetHost} ~/work $`;
    paintAvailability();
  }
  targetSelect.addEventListener("change", target);

  async function checkAvailability() {
    try {
      const result = await request("/terminal/status");
      available = !!result.available;
    } catch { available = false; }
    paintAvailability();
  }

  runBtn.addEventListener("click", async () => {
    if (runBtn.disabled) return;
    runBtn.disabled = true;
    runBtn.textContent = "Running…";
    const file = currentFile;
    output.textContent += `\n$ python3 ${file}\n`;
    try {
      const result = await post("/code/run", { host: targetHost, path: file, code: buffer.value });
      output.textContent += (result.output || "") + `\n[exit ${result.exit} · ${result.elapsed_ms} ms]\n`;
    } catch (error) {
      output.textContent += `[${error.message}]\n`;
    } finally {
      runBtn.disabled = !available;
      runBtn.textContent = "Run";
      output.scrollTop = output.scrollHeight;
    }
  });

  sendBtn.addEventListener("click", async () => {
    const prompt = promptBox.value.trim();
    if (sendBtn.disabled || !prompt) return;
    sendBtn.disabled = true;
    sendBtn.textContent = "Working…";
    const who = `${panel === "agent" ? "Agent" : panel === "chat" ? "Chat" : "Compare"} · ${agentId() === "local" ? targetModel : AGENTS[agentId()].name}`;
    showMessage("You", prompt);
    const pending = showMessage(who, "Thinking…", "pending");
    try {
      const file = currentFile;
      const result = await post("/code/agent", {
        host: targetHost, path: file, code: buffer.value, prompt, model: targetModel, agent: agentId(),
        mode: panel === "agent" ? "agent" : "chat",
      });
      pending.remove();
      showMessage(who, result.reply);
      if (result.code) {
        files[file] = result.code;
        if (file === currentFile) {
          buffer.value = result.code;
          paintGutter();
        }
        save();
        showMessage("Editor", `${file} updated from the agent reply. Run it to test.`, "system");
      }
      promptBox.value = "";
    } catch (error) {
      pending.remove();
      showMessage("Error", error.message, "error");
    } finally {
      sendBtn.textContent = SEND_LABEL[panel] || SEND_LABEL.agent;
      paintAvailability();
    }
  });

  document.querySelector("#code-output-clear")?.addEventListener("click", () => {
    output.textContent = `ian@${targetHost} ~/work $`;
  });

  document.addEventListener("click", event => {
    if (filesDetails?.open && !filesDetails.contains(event.target)) filesDetails.open = false;
  });
  agentSelect.addEventListener("change", paintAvailability);
  updatePlaceholder();
  renderFileList();
  target();
  checkAvailability();
  setInterval(target, 3000);
})();
