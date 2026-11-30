// Scripted pinball play test over the DevTools protocol: load, Enter, hold Space ~0.9 s (plunger), then tap the
// flippers for a few seconds; screenshot after the launch and at the end; report exceptions and whether the canvas
// changed between frames.  node playtest.mjs OUTDIR URL [URL ...]
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
const [outDir, ...urls] = process.argv.slice(2); mkdirSync(outDir, { recursive: true });
const port = 9334;
const proc = spawn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", ["--headless=new",
  `--remote-debugging-port=${port}`, "--no-first-run", `--user-data-dir=${outDir}/.profile`, "--window-size=900,1000",
  "--autoplay-policy=no-user-gesture-required", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ws;
for (let i = 0; i < 50 && !ws; i++) { try { const l = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const p = l.find((t) => t.type === "page"); if (p) ws = new WebSocket(p.webSocketDebuggerUrl); } catch { await sleep(200); } }
await new Promise((r) => ws.addEventListener("open", r));
let id = 0; const pend = new Map(); let ev = [];
ws.addEventListener("message", (m) => { const x = JSON.parse(m.data); if (x.id && pend.has(x.id)) { pend.get(x.id)(x); pend.delete(x.id); } else if (x.method) ev.push(x); });
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
await send("Runtime.enable"); await send("Page.enable");
await send("Emulation.setDeviceMetricsOverride", { width: 900, height: 1000, deviceScaleFactor: 1, mobile: false });
const KEYS = { Enter: [13, "Enter", "\r"], Space: [32, " ", " "], KeyZ: [90, "z", "z"], Slash: [191, "/", "/"] };
const key = async (type, code) => { const [vk, k, text] = KEYS[code];
  await send("Input.dispatchKeyEvent", { type, code, key: k, windowsVirtualKeyCode: vk, nativeVirtualKeyCode: vk,
    ...(type === "keyDown" && text ? { text } : {}) }); };
const tap = async (code, ms = 120) => { await key("keyDown", code); await sleep(ms); await key("keyUp", code); };
const sig = async () => (await send("Runtime.evaluate", { returnByValue: true, expression: `(() => { const c = document.querySelector('canvas');
  if (!c) return ''; try { const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let h = 0;
  for (let i = 0; i < d.length; i += 4 * 211) h = (h * 31 + d[i] + d[i+1] * 3 + d[i+2] * 7) | 0; return String(h); } catch (e) { return 'err'; } })()` })).result.result.value;
const shot = async (name) => { const s = await send("Page.captureScreenshot", { format: "png" });
  writeFileSync(`${outDir}/${name}.png`, Buffer.from(s.result.data, "base64")); };
const out = [];
for (const url of urls) {
  ev = []; const name = url.split("/").filter(Boolean).pop();
  await send("Page.navigate", { url }); await sleep(2500);
  await send("Input.dispatchMouseEvent", { type: "mousePressed", x: 450, y: 500, button: "left", clickCount: 1 });
  await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: 450, y: 500, button: "left", clickCount: 1 });
  await tap("Enter"); await sleep(400);
  const s0 = await sig();
  await key("keyDown", "Space"); await sleep(900); await key("keyUp", "Space"); await sleep(1200);
  const s1 = await sig(); await shot(`${name}-1-launched`);
  const frames = new Set([s0, s1]);
  for (let i = 0; i < 12; i++) { await tap(i % 2 ? "Slash" : "KeyZ"); await sleep(250); frames.add(await sig()); }
  await shot(`${name}-2-after-flips`);
  // keep playing until a ball drains or 20 s pass, to see the ball counter move
  for (let i = 0; i < 40; i++) { await tap(i % 2 ? "Slash" : "KeyZ", 80); await sleep(400);
    if (i % 10 === 9) { await key("keyDown", "Space"); await sleep(900); await key("keyUp", "Space"); } }
  await shot(`${name}-3-later`);
  const hud = (await send("Runtime.evaluate", { returnByValue: true, expression: "document.body.innerText.slice(0,200)" })).result.result.value;
  const errors = ev.filter((e) => e.method === "Runtime.exceptionThrown").map((e) => (e.params.exceptionDetails.exception?.description || e.params.exceptionDetails.text || "").split("\n")[0]);
  const r = { name, errors, distinct_frames: frames.size, launched_changed: s0 !== s1, hud };
  out.push(r); console.log(JSON.stringify(r));
}
writeFileSync(`${outDir}/playtest.json`, JSON.stringify(out, null, 1)); ws.close(); proc.kill();
