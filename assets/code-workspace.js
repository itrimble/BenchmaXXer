"use strict";
// Code space: Write Code editor, local-model agent and host run, plus the Command Lines switch.
(() => {
  const { state, request, post } = window.lab;
  const FILES_KEY = "benchmaxxer.files.v1";
  const CURRENT_KEY = "benchmaxxer.file.current";
  const FILE_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.(?:py|html?|css|m?js|cjs|jsx|tsx?|json|md|markdown|svg|txt|ya?ml|toml|sh|bash|c|h|cpp|hpp|cc|cs|go|rs|gd|java|kt|swift|sql|xml|ini|cfg)$/i;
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
  const modelSelect = document.querySelector("#code-model-select");
  const previewToggle = document.querySelector("#code-preview-toggle");
  const agentStatus = document.querySelector("#code-agent-status");
  const previewBox = document.querySelector("#code-preview");
  const editorBody = buffer.closest(".code-editor-body");
  if (!buffer) return;

  let targetHost = "strix1";
  let targetModel = "";
  let selectedModel = localStorage.getItem("benchmaxxer.agent.model") || "";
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
    autoPreview();
    paintAvailability();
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
    autoPreview();
    paintAvailability();
    buffer.focus();
  }
  newFileBtn.addEventListener("click", newFile);
  buffer.addEventListener("input", () => {
    paintGutter();
    save();
    schedulePreview();
    requestAnimationFrame(() => { gutter.scrollTop = buffer.scrollTop; });
  });
  buffer.addEventListener("focus", () => { requestAnimationFrame(() => { gutter.scrollTop = buffer.scrollTop; }); });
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

  const MODEL_NAMES = {
    "halogen-qwen3.8-flash-next": "Halogen Qwen3.8 Flash-Next",
    "glm-flash-fast": "GLM-5.3 Flash (fast)",
    "glm-flash": "GLM-5.3 Flash",
    "glm-flash-2box": "GLM-5.3 Flash (2-box)",
    "glm-flash-2box-fast": "GLM-5.3 Flash (2-box, fast)",
    "flash-next": "Qwen3.8 Flash-Next",
    "flash-next-vk": "Qwen3.8 Flash-Next (Vulkan)",
    "flash-next-vk-dflash": "Qwen3.8 Flash-Next (Vulkan + DFlash)",
    "flash-next-strata": "Qwen3.8 Flash-Next (Strata)",
    "inkling2-mini": "Inkling 2 Mini",
    "inkling2-mini-agent": "Inkling 2 Mini (agent)",
    "inkling2-mini-fast": "Inkling 2 Mini (fast)",
    "libstrix-inkling2-mini": "Inkling 2 Mini (libstrix)",
    "qwen27b-q8": "Qwen3.8 27B (Q8)",
    "qwen27b-q6k": "Qwen3.8 27B (Q6_K)",
    "qwen27b-q4k": "Qwen3.8 27B (Q4_K)",
    "qwen27b-bf16": "Qwen3.8 27B (bf16)",
    "gemma4-heretic": "Gemma 4 26B A4B",
    "gemma4-heretic-q6k": "Gemma 4 26B A4B (Q6_K)",
    "gemma4-heretic-q8": "Gemma 4 26B A4B (Q8)",
    "mellum": "Mellum 2.1 12B",
    "deepseek41-flash": "DeepSeek V4.1 Flash",
    "strixfold-deepseek-v4.1-flash": "DeepSeek V4.1 Flash (StrixFold)",
  };
  function modelEntries() {
    const seen = new Map();
    for (const host of state.data?.hosts || []) {
      for (const model of host.models || []) {
        const id = model.preset;
        if (!id) continue;
        const entry = seen.get(id) || { id, model, running: false, host: null };
        if (model.state === "running") { entry.running = true; entry.host = host.host; entry.model = model; }
        seen.set(id, entry);
      }
    }
    return [...seen.values()].sort((a, b) => (Number(b.running) - Number(a.running)) || a.id.localeCompare(b.id));
  }
  function modelLabel(entry) {
    const name = MODEL_NAMES[entry.id] || entry.id;
    const quant = entry.model?.quant?.label;
    const state = entry.running ? `running · ${entry.host}` : "loadable";
    return `${name}${quant ? ` · ${quant}` : ""} · ${state}`;
  }
  function buildModels() {
    const entries = modelEntries();
    const signature = entries.map(e => `${e.id}:${e.running ? e.host : ""}`).join("|");
    if (modelSelect.dataset.signature !== signature) {
      modelSelect.dataset.signature = signature;
      const previous = selectedModel;
      modelSelect.replaceChildren(...entries.map(entry => {
        const option = document.createElement("option");
        option.value = entry.id;
        option.textContent = modelLabel(entry);
        return option;
      }));
      if (entries.some(e => e.id === previous)) modelSelect.value = previous;
    }
    return entries;
  }

  function agentId() {
    return AGENTS[agentSelect.value] ? agentSelect.value : "local";
  }
  function agentLabel() {
    const id = agentId();
    if (id === "local") return selectedModel ? `${selectedModel} · lab router` : "no model selected";
    return id === "minimax" ? `${AGENTS[id].name} · this Mac` : `${AGENTS[id].name} · ${targetHost}`;
  }

  function escapeHtml(text) {
    return String(text).replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
  }

  function markdownHtml(md) {
    const factory = window.markdownit;
    if (!factory) return `<pre>${escapeHtml(md)}</pre>`;
    const parser = factory({ html: false, linkify: true, typographer: true });
    const rules = parser.renderer.rules;
    const base = rules.link_open || ((tokens, index, options, env, self) => self.renderToken(tokens, index, options));
    rules.link_open = (tokens, index, options, env, self) => {
      tokens[index].attrSet("target", "_blank");
      tokens[index].attrSet("rel", "noreferrer");
      return base(tokens, index, options, env, self);
    };
    let html = parser.render(md);
    html = html.replace(/<li>\[([ xX])\]\s/g, (match, state) =>
      `<li><input type="checkbox" disabled${state.toLowerCase() === "x" ? " checked" : ""}> `);
    return html;
  }

  const MARKDOWN_STYLE = "body{font:16px/1.65 -apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;color:#16222c;background:#fff;margin:0;padding:26px 28px;max-width:900px}h1,h2,h3,h4{line-height:1.25;margin:1.2em 0 .5em}h1{border-bottom:1px solid #e3e9ee;padding-bottom:.25em}pre{background:#f3f6f8;padding:12px 14px;overflow:auto;border-radius:6px}pre code{background:none;padding:0}code{background:#eef2f5;padding:1px 5px;border-radius:4px;font:13px/1.5 ui-monospace,Menlo,monospace}blockquote{border-left:3px solid #36d6c3;margin:1em 0;padding:.1em 0 .1em 14px;color:#4b5d6b}hr{border:0;border-top:1px solid #e3e9ee;margin:1.6em 0}a{color:#0b7f72}img{max-width:100%;height:auto}table{border-collapse:collapse;width:100%;margin:1em 0}th,td{border:1px solid #d7e0e7;padding:6px 9px;text-align:left;vertical-align:top}th{background:#f3f6f8}del{color:#687b8a}li{margin:.2em 0}li input[type=checkbox]{margin-right:.4em}s,del{color:#687b8a}";
  const CSS_DEMO = '<header><h1>Preview</h1><p>Your CSS applied to a sample page.</p></header><main><section class="card"><h2>Card</h2><p>Body copy with <a href="#">a link</a>.</p><button class="btn">Button</button></section><ul><li>One</li><li>Two</li><li>Three</li></ul></main>';

  function previewDocument(name, code) {
    const lower = name.toLowerCase();
    if (lower.endsWith(".html") || lower.endsWith(".htm")) return code;
    if (lower.endsWith(".svg")) return `<!doctype html><html><body style="margin:0;min-height:100vh;display:grid;place-items:center;background:#111">${code}</body></html>`;
    if (lower.endsWith(".md") || lower.endsWith(".markdown")) return `<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><style>${MARKDOWN_STYLE}</style></head><body>${markdownHtml(code)}</body></html>`;
    if (lower.endsWith(".json")) {
      let text = code;
      try { text = JSON.stringify(JSON.parse(code), null, 2); } catch { /* show the raw text */ }
      return `<!doctype html><html><head><style>body{margin:0;background:#fff}pre{margin:0;padding:16px;color:#16222c;font:12px/1.55 ui-monospace,Menlo,monospace;white-space:pre-wrap}</style></head><body><pre>${escapeHtml(text)}</pre></body></html>`;
    }
    if (lower.endsWith(".css")) return `<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><style>${code}</style></head><body>${CSS_DEMO}</body></html>`;
    if (lower.endsWith(".js") || lower.endsWith(".mjs") || lower.endsWith(".cjs")) {
      const script = code.replace(/<\/script/gi, "<\\/script");
      return `<!doctype html><html><head><style>body{margin:0;background:#fff;color:#16222c;font:13px/1.5 ui-monospace,Menlo,monospace}pre{margin:0;padding:14px;white-space:pre-wrap}</style></head><body><pre id="out"></pre><script>const out=document.getElementById('out');const log=(...a)=>{out.textContent+=a.map(String).join(' ')+'\\n'};console.log=log;console.info=log;window.onerror=(m)=>log('Error:',m);try{${script}}catch(e){log('Error:',e.message)}</script></body></html>`;
    }
    if (lower.endsWith(".txt")) return `<!doctype html><html><body style="margin:0;background:#fff"><pre style="margin:0;padding:16px;color:#16222c;font:12px/1.55 ui-monospace,Menlo,monospace;white-space:pre-wrap">${escapeHtml(code)}</pre></body></html>`;
    return null;
  }

  function previewable(name) {
    return /\.(html?|svg|md|markdown|json|css|m?js|cjs|txt)$/i.test(name);
  }
  function autoPreviewKind(name) {
    return /\.(html?|svg|md|markdown)$/i.test(name);
  }

  function renderPreview() {
    if (previewBox.hidden) return;
    const documentText = previewDocument(currentFile, buffer.value);
    if (documentText === null) {
      previewBox.replaceChildren(node("pre", { textContent: "Preview supports HTML, SVG, Markdown, CSS, JS, JSON and text." }));
      return;
    }
    let frame = previewBox.querySelector("iframe");
    if (!frame) {
      frame = document.createElement("iframe");
      frame.setAttribute("sandbox", "allow-scripts allow-forms allow-popups allow-modals");
      frame.title = "Preview";
      previewBox.replaceChildren(frame);
    }
    frame.srcdoc = documentText;
  }

  let previewTimer = null;
  function schedulePreview() {
    if (previewBox.hidden) return;
    clearTimeout(previewTimer);
    previewTimer = setTimeout(renderPreview, 250);
  }

  function setPreview(on, silent = false) {
    const allowed = previewable(currentFile);
    const show = Boolean(on) && allowed;
    previewBox.hidden = !show;
    editorBody.classList.toggle("previewing", show);
    previewToggle.setAttribute("aria-pressed", String(show));
    previewToggle.disabled = !allowed;
    previewToggle.title = allowed ? "Preview the current file" : "Preview supports HTML, SVG, Markdown, CSS, JS, JSON and text";
    if (show) renderPreview();
  }
  function autoPreview() {
    setPreview(autoPreviewKind(currentFile));
  }
  previewToggle.addEventListener("click", () => setPreview(previewBox.hidden));

  function isPython() {
    return /\.py$/i.test(currentFile);
  }

  function paintAvailability() {
    const id = agentId();
    runBtn.disabled = !available || !isPython();
    previewToggle.disabled = !previewable(currentFile);
    modelSelect.disabled = id !== "local";
    sendBtn.disabled = !available || (id === "local" && !selectedModel);
    document.querySelector("#code-agent-model").textContent = agentLabel();
    if (!available) {
      note.textContent = "This dashboard is watch-only. Open the terminal-enabled dashboard to run code or send prompts.";
      runBtn.title = "Watch-only dashboard";
      sendBtn.title = "Watch-only dashboard";
      return;
    }
    if (id === "local" && !selectedModel) {
      note.textContent = "No model is selected. Choose one in the Model list; loadable models start on first use."
        + (isPython() ? "" : " Preview renders this file; Run is Python-only.");
      sendBtn.title = "No model is loaded on the target machine";
      return;
    }
    const chosen = id === "local" ? modelEntries().find(entry => entry.id === selectedModel) : null;
    note.textContent = AGENTS[id].hint
      + (chosen && !chosen.running ? " This model is not loaded yet; the first reply waits for the load (1–4 minutes)." : "")
      + (isPython() ? "" : " Preview renders this file; Run is Python-only.");
    runBtn.title = isPython() ? `Run ${currentFile} on ${targetHost}` : "Run supports Python files; use Preview for this file.";
    sendBtn.title = `Send this request with ${AGENTS[id].name}`;
  }

  function target() {
    const hosts = (state.data?.hosts || []).filter(h => h.online);
    const signature = hosts.map(h => h.host).join("|");
    if (targetSelect.dataset.signature !== signature) {
      targetSelect.dataset.signature = signature;
      const previous = targetSelect.value || targetHost;
      targetSelect.replaceChildren(...hosts.map(h => {
        const option = document.createElement("option");
        option.value = h.host;
        option.textContent = h.host;
        return option;
      }));
      if (hosts.some(h => h.host === previous)) targetSelect.value = previous;
    }
    const host = hosts.find(h => h.host === targetSelect.value) || hosts[0];
    targetHost = host?.host || "strix1";
    const entries = buildModels();
    if (entries.length && (!selectedModel || !entries.some(entry => entry.id === selectedModel))) {
      selectedModel = host?.models?.find(m => m.state === "running")?.preset
        || entries.find(entry => entry.running)?.id
        || entries[0]?.id || "";
    }
    if (entries.length) modelSelect.value = selectedModel;
    targetModel = selectedModel;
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

  let workTimer = null;
  let workStart = 0;
  let workChars = 0;
  function paintStatus(state, label) {
    if (!agentStatus) return;
    agentStatus.dataset.state = state;
    agentStatus.lastElementChild.textContent = label;
  }
  function startWork() {
    clearInterval(workTimer);
    workStart = performance.now();
    workChars = 0;
    paintStatus("working", "Working · 0s");
    workTimer = setInterval(() => {
      paintStatus("working", `Working · ${((performance.now() - workStart) / 1000).toFixed(0)}s · ${workChars.toLocaleString()} chars`);
    }, 1000);
  }
  function stopWork(state) {
    clearInterval(workTimer);
    workTimer = null;
    paintStatus(state, `${state === "done" ? "Finished" : "Error"} · ${((performance.now() - workStart) / 1000).toFixed(1)}s`);
  }

  const LANG_EXT = {
    python: "py", py: "py", html: "html", htm: "html", css: "css", javascript: "js", js: "js",
    typescript: "ts", ts: "ts", jsx: "jsx", tsx: "tsx", json: "json", markdown: "md", md: "md",
    svg: "svg", bash: "sh", sh: "sh", yaml: "yml", yml: "yml",
  };
  const LANG_FILE = {
    html: "index.html", css: "style.css", javascript: "app.js", typescript: "app.ts",
    python: "main.py", json: "data.json", markdown: "README.md", svg: "image.svg",
  };
  function codeFileName(lang, current) {
    const ext = LANG_EXT[String(lang || "").toLowerCase()];
    if (!ext) return current;
    if (current.toLowerCase().endsWith(`.${ext}`)) return current;
    return LANG_FILE[String(lang).toLowerCase()] || `main.${ext}`;
  }
  function requestedFileName(prompt) {
    const text = String(prompt || "").toLowerCase();
    const wants = (pattern, ext, name) => pattern.test(text) && !currentFile.toLowerCase().endsWith(`.${ext}`);
    if (wants(/\bhtml\b/, "html", "index.html")) return "index.html";
    if (wants(/\bcss\b/, "css", "style.css")) return "style.css";
    if (wants(/\b(?:javascript|js)\b/, "js", "app.js")) return "app.js";
    return currentFile;
  }

  function inferReplyLang(code) {
    const head = code.trimStart().slice(0, 400).toLowerCase();
    if (head.startsWith("<!doctype") || head.startsWith("<html")) return "html";
    if (head.startsWith("<svg")) return "svg";
    if (/<(?:div|style|script|body|head)\b/.test(head)) return "html";
    if (/^(?:[.#@]?[a-z0-9_-]+[^{}]*\{)/.test(head)) return "css";
    if (/^(?:import|from|def |class |print\()/.test(head)) return "python";
    if (/^(?:function|const |let |var )/.test(head)) return "javascript";
    return "";
  }

  function extractReplyCode(reply) {
    const match = String(reply || "").match(/```([A-Za-z0-9+#._-]*)[ \t]*\n([\s\S]*?)(```|$)/);
    if (!match) return null;
    const code = match[2].replace(/\s+$/, "") + "\n";
    const lang = match[1].toLowerCase() || inferReplyLang(code);
    return { code, lang, file: codeFileName(lang, currentFile) };
  }

  function collapseFences(reply) {
    const text = String(reply || "");
    return text.replace(/```[\s\S]*?(?:```|$)/g, block => {
      const closed = block.trimEnd().endsWith("```");
      const body = block.replace(/^```[^\n]*\n?/, "").replace(/```\s*$/, "");
      const lines = Math.max(0, body.split("\n").length - (body.endsWith("\n") ? 1 : 0));
      return `[code block · ${lines} lines${closed ? "" : " · truncated"}]`;
    }).trim() || "Finished.";
  }

  async function streamAgent(payload, onEvent) {
    const response = await fetch("/code/agent/stream", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    });
    if (!response.ok) {
      let message = `Agent request failed (${response.status}).`;
      try { message = (await response.json()).error || message; } catch { /* keep the status text */ }
      throw new Error(message);
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let index;
      while ((index = buffer.indexOf("\n")) >= 0) {
        const line = buffer.slice(0, index).trim();
        buffer = buffer.slice(index + 1);
        if (line) onEvent(JSON.parse(line));
      }
    }
  }

  sendBtn.addEventListener("click", async () => {
    const prompt = promptBox.value.trim();
    if (sendBtn.disabled || !prompt) return;
    sendBtn.disabled = true;
    sendBtn.textContent = "Working…";
    const requested = requestedFileName(prompt);
    if (requested !== currentFile) {
      save();
      if (typeof files[requested] !== "string") files[requested] = "";
      currentFile = requested;
      filenameInput.value = requested;
      buffer.value = files[requested];
      paintGutter();
      save();
      updatePlaceholder();
      renderFileList();
      autoPreview();
      paintAvailability();
      showMessage("Editor", `Opened ${requested} for this request.`, "system");
    }
    const who = `${panel === "agent" ? "Agent" : panel === "chat" ? "Chat" : "Compare"} · ${agentId() === "local" ? targetModel : AGENTS[agentId()].name}`;
    showMessage("You", prompt);
    const pending = showMessage(who, "Thinking…", "pending");
    const startedAt = performance.now();
    startWork();
    const body = pending.lastElementChild;
    let started = false;
    let failure = null;
    let final = null;
    const file = currentFile;
    try {
      await streamAgent({
        host: targetHost, path: file, code: buffer.value, prompt, model: selectedModel, agent: agentId(),
        mode: panel === "agent" ? "agent" : "chat",
      }, event => {
        if (event.type === "status") {
          body.textContent = event.text;
        } else if (event.type === "delta") {
          if (!started) { body.textContent = ""; started = true; }
          body.textContent += event.text;
          workChars += event.text.length;
          log.scrollTop = log.scrollHeight;
        } else if (event.type === "done") {
          final = event;
        } else if (event.type === "error") {
          failure = event.message;
        }
      });
      if (failure) throw new Error(failure);
      if (!final) throw new Error("The agent stream ended without a result.");
      pending.classList.remove("pending");
      const reply = final.reply || "Done.";
      body.textContent = collapseFences(reply);
      if (/```/.test(reply)) {
        const details = document.createElement("details");
        details.className = "code-reply";
        const summary = document.createElement("summary");
        summary.textContent = "Show full reply";
        const pre = document.createElement("pre");
        pre.textContent = reply;
        details.append(summary, pre);
        pending.append(details);
        const extracted = extractReplyCode(reply);
        if (extracted && extracted.file) {
          const saveButton = document.createElement("button");
          saveButton.type = "button";
          saveButton.className = "code-save";
          saveButton.textContent = `Save code as ${extracted.file}`;
          saveButton.addEventListener("click", () => {
            files[extracted.file] = extracted.code;
            currentFile = extracted.file;
            filenameInput.value = extracted.file;
            buffer.value = extracted.code;
            paintGutter();
            save();
            updatePlaceholder();
            renderFileList();
            autoPreview();
            paintAvailability();
            showMessage("Editor", `Saved ${extracted.file} · ${extracted.code.split("\n").length - 1} lines.`, "system");
          });
          pending.append(saveButton);
        }
      }
      stopWork("done");
      const done = document.createElement("span");
      done.className = "code-done";
      done.textContent = `Finished · ${((performance.now() - startedAt) / 1000).toFixed(1)}s${final.truncated ? " · truncated" : ""}`;
      pending.append(done);
      if (final.code) {
        let target = file;
        if (final.lang) target = codeFileName(final.lang, file);
        const lines = final.code.split("\n").length - (final.code.endsWith("\n") ? 1 : 0);
        if (target !== file) {
          files[target] = final.code;
          save();
          currentFile = target;
          filenameInput.value = target;
          buffer.value = final.code;
          paintGutter();
          save();
          updatePlaceholder();
          renderFileList();
          autoPreview();
          paintAvailability();
          showMessage("Editor", `Created ${target} · ${lines} lines. Preview or Run it.`, "system");
        } else {
          files[file] = final.code;
          if (file === currentFile) {
            buffer.value = final.code;
            paintGutter();
            schedulePreview();
          }
          save();
          showMessage("Editor", `${file} updated · ${lines} lines. Run it or open Preview.`, "system");
        }
        if (final.truncated) {
          showMessage("Warning", "The reply ended before the closing code fence. The file may be incomplete; try again or ask for a smaller file.", "warn");
        }
      } else if (final.truncated) {
        showMessage("Warning", "The reply ended before the closing code fence, so nothing was saved.", "warn");
      }
      promptBox.value = "";
    } catch (error) {
      stopWork("error");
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
  function syncAppbarHeight() {
    const bar = document.querySelector(".appbar");
    if (bar) document.documentElement.style.setProperty("--appbar-h", `${bar.offsetHeight}px`);
  }
  new ResizeObserver(syncAppbarHeight).observe(document.querySelector(".appbar") || document.body);
  window.addEventListener("resize", syncAppbarHeight);
  syncAppbarHeight();

  window.addEventListener("lab:use-agent", event => {
    const agent = event.detail;
    if (!AGENTS[agent]) return;
    agentSelect.value = agent;
    setMode("write");
    paintAvailability();
    promptBox.focus();
  });
  agentSelect.addEventListener("change", paintAvailability);
  modelSelect.addEventListener("change", () => {
    selectedModel = modelSelect.value;
    try { localStorage.setItem("benchmaxxer.agent.model", selectedModel); } catch { /* storage may be unavailable */ }
    targetModel = selectedModel;
    paintAvailability();
  });
  updatePlaceholder();
  renderFileList();
  window.addEventListener("DOMContentLoaded", autoPreview, { once: true });
  target();
  checkAvailability();
  setInterval(target, 3000);
})();
