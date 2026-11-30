// Sample the ball position (game.ball / game.balls[0]) every 100 ms after a full plunger pull. node balltrace.mjs URL...
import { spawn } from "node:child_process";
const urls = process.argv.slice(2); const port = 9335;
const proc = spawn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", ["--headless=new", `--remote-debugging-port=${port}`,
  "--no-first-run", "--user-data-dir=/tmp/balltrace-profile", "--window-size=900,1000", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ws; for (let i = 0; i < 50 && !ws; i++) { try { const l = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const p = l.find((t) => t.type === "page"); if (p) ws = new WebSocket(p.webSocketDebuggerUrl); } catch { await sleep(200); } }
await new Promise((r) => ws.addEventListener("open", r));
let id = 0; const pend = new Map(); ws.addEventListener("message", (m) => { const x = JSON.parse(m.data); if (x.id && pend.has(x.id)) { pend.get(x.id)(x); pend.delete(x.id); } });
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async (e) => (await send("Runtime.evaluate", { expression: e, returnByValue: true })).result.result?.value;
const KEYS = { Enter: [13, "Enter", "\r"], Space: [32, " ", " "] };
const key = async (type, code) => { const [vk, k, text] = KEYS[code]; await send("Input.dispatchKeyEvent", { type, code, key: k, windowsVirtualKeyCode: vk, ...(type === "keyDown" ? { text } : {}) }); };
const probe = `(() => { const g = (n) => { try { return eval(n); } catch (e) { return undefined; } }; const G0 = g("G"); const bl = g("balls"); const b = (bl && bl[0]) || g("ball"); const st = g("gameState") ?? g("state") ?? (G0 && G0.state); return JSON.stringify({ x: b && +(+b.x).toFixed(3), y: b && +(+b.y).toFixed(3), state: st, balls: g("ballsRemaining") ?? (G0 && G0.balls) ?? g("ballsLeft"), score: g("score") ?? (G0 && G0.score) }); })()`;
await send("Runtime.enable");
for (const url of urls) {
  await send("Page.navigate", { url }); await sleep(2000);
  await key("keyDown", "Enter"); await key("keyUp", "Enter"); await sleep(300);
  console.log(url, "before", await ev(probe));
  await key("keyDown", "Space"); await sleep(Number(process.env.HOLD)); await key("keyUp", "Space");
  const trace = []; for (let i = 0; i < 15; i++) { await sleep(150); trace.push(await ev(probe)); }
  console.log(trace.map((t) => { try { const o = JSON.parse(t); return `${o.x},${o.y}/${o.state} b${o.balls} s${o.score}`; } catch { return t; } }).join(" | "));
}
ws.close(); proc.kill();
