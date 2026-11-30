// Load a page and sample ball/state/balls every 100 ms with no input. node idletrace.mjs URL
import { spawn } from "node:child_process";
const [url] = process.argv.slice(2); const port = 9337;
const proc = spawn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", ["--headless=new", `--remote-debugging-port=${port}`, "--no-first-run", "--user-data-dir=/tmp/entertrace-profile", "--window-size=900,1000", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ws; for (let i = 0; i < 50 && !ws; i++) { try { const l = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json(); const p = l.find((t) => t.type === "page"); if (p) ws = new WebSocket(p.webSocketDebuggerUrl); } catch { await sleep(200); } }
await new Promise((r) => ws.addEventListener("open", r));
let id = 0; const pend = new Map(); ws.addEventListener("message", (m) => { const x = JSON.parse(m.data); if (x.id && pend.has(x.id)) { pend.get(x.id)(x); pend.delete(x.id); } });
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async (e) => (await send("Runtime.evaluate", { expression: e, returnByValue: true })).result.result?.value;
await send("Page.navigate", { url }); await sleep(150);
// After load: press Enter, then sample gameMode, ballsRemaining, balls and ball every 40 ms. node entertrace.mjs URL
const key = (type, code, k, vk) => send("Input.dispatchKeyEvent", { type, code, key: k, windowsVirtualKeyCode: vk, text: type === "keyDown" && k === "Enter" ? "\r" : undefined });
await sleep(500);
const probe = `JSON.stringify({m: typeof gameMode !== "undefined" ? gameMode : null, b: typeof ballsRemaining !== "undefined" ? ballsRemaining : null, n: typeof balls !== "undefined" ? balls.length : null, lane: typeof inPlungerLane !== "undefined" ? inPlungerLane : null, ball: typeof ball !== "undefined" && ball ? [Math.round(ball.x), Math.round(ball.y), +ball.vy.toFixed(1)] : null})`;
const out = [await ev(probe)]; await key("keyDown", "Enter", "Enter", 13); await key("keyUp", "Enter", "Enter", 13);
for (let i = 0; i < 25; i++) { out.push(await ev(probe)); await sleep(40); }
console.log(out.join("\n")); ws.close(); proc.kill();
