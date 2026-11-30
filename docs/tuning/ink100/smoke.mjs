// Smoke-test generated single-file apps in headless Chrome over the DevTools protocol (no libraries; Node's
// built-in WebSocket). For each URL: load, wait, record uncaught exceptions and console errors, count visible DOM
// elements and non-blank canvas pixels, save a 1280x800 screenshot.
//   node smoke.mjs OUT.json SHOTDIR URL [URL ...]
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";

const [out, shotDir, ...urls] = process.argv.slice(2);
mkdirSync(shotDir, { recursive: true });
const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const port = 9333;
const proc = spawn(chrome, ["--headless=new", `--remote-debugging-port=${port}`, "--no-first-run",
  "--no-default-browser-check", `--user-data-dir=${shotDir}/.profile`, "--window-size=1280,800", "about:blank"],
  { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ws;
for (let i = 0; i < 50 && !ws; i++) {
  try {
    const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
    const page = list.find((t) => t.type === "page");
    if (page) ws = new WebSocket(page.webSocketDebuggerUrl);
  } catch { await sleep(200); }
}
await new Promise((r) => ws.addEventListener("open", r));
let id = 0; const pending = new Map(); let events = [];
ws.addEventListener("message", (m) => {
  const msg = JSON.parse(m.data);
  if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
  else if (msg.method) events.push(msg);
});
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
await send("Runtime.enable"); await send("Log.enable"); await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
const results = [];
for (const url of urls) {
  events = [];
  await send("Page.navigate", { url });
  await sleep(4000);
  const probe = await send("Runtime.evaluate", { returnByValue: true, expression: `(() => {
    const els = [...document.body.querySelectorAll('*')].filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; });
    let painted = 0;
    for (const c of document.querySelectorAll('canvas')) { try { const x = c.getContext('2d'); if (!x) continue;
      const d = x.getImageData(0, 0, c.width, c.height).data; const f = [d[0], d[1], d[2]];
      for (let i = 0; i < d.length; i += 4 * 97) if (d[i] !== f[0] || d[i+1] !== f[1] || d[i+2] !== f[2]) { painted++; } } catch (e) {} }
    return { title: document.title, visible: els.length, canvases: document.querySelectorAll('canvas').length, painted, text: document.body.innerText.slice(0, 120) };
  })()` });
  const shot = await send("Page.captureScreenshot", { format: "png" });
  const name = url.split("/").slice(-2, -1)[0] || "page";
  writeFileSync(`${shotDir}/${name}.png`, Buffer.from(shot.result.data, "base64"));
  const errors = events.filter((e) => e.method === "Runtime.exceptionThrown")
    .map((e) => (e.params.exceptionDetails.exception?.description || e.params.exceptionDetails.text || "").split("\n")[0])
    .concat(events.filter((e) => (e.method === "Runtime.consoleAPICalled" && e.params.type === "error") ||
      (e.method === "Log.entryAdded" && e.params.entry.level === "error" && !(e.params.entry.url || "").endsWith("/favicon.ico")))
      .map((e) => e.params.entry?.text || e.params.args?.map((a) => a.value ?? a.description).join(" ") || "console error"));
  const r = { name, url, errors, ...probe.result.result.value };
  results.push(r);
  console.log(JSON.stringify({ name, errors: errors.length, visible: r.visible, canvases: r.canvases, painted: r.painted }));
}
writeFileSync(out, JSON.stringify(results, null, 1));
ws.close(); proc.kill();
