// Runtime checks for the two fix-turn games (30 Nov). node causetrace.mjs HALOGEN_URL INKLING_URL
import { spawn } from "node:child_process";
const [hurl, iurl] = process.argv.slice(2); const port = 9338;
const proc = spawn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", ["--headless=new", `--remote-debugging-port=${port}`, "--no-first-run", "--user-data-dir=/tmp/causetrace-profile", "--window-size=900,1000", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ws; for (let i = 0; i < 50 && !ws; i++) { try { const l = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json(); const p = l.find((t) => t.type === "page"); if (p) ws = new WebSocket(p.webSocketDebuggerUrl); } catch { await sleep(200); } }
await new Promise((r) => ws.addEventListener("open", r));
let id = 0; const pend = new Map(); ws.addEventListener("message", (m) => { const x = JSON.parse(m.data); if (x.id && pend.has(x.id)) { pend.get(x.id)(x); pend.delete(x.id); } });
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async (e) => (await send("Runtime.evaluate", { expression: e, returnByValue: true })).result.result?.value;
const key = (type, code, k, vk) => send("Input.dispatchKeyEvent", { type, code, key: k, windowsVirtualKeyCode: vk });
// Halogen: is the lane floor a wall, and how many drains per frame?
await send("Page.navigate", { url: hurl }); await sleep(600);
console.log("halogen floor in walls:", await ev(`walls.some(w => w[1] === 680 && w[3] === 680 && w[0] <= 476 && w[2] >= 476)`),
  "| walls at y680:", await ev(`JSON.stringify(walls.filter(w => w[1] === 680 && w[3] === 680))`));
await ev(`window.__drains = []; window.__frame = 0; (function f(){ window.__frame++; requestAnimationFrame(f); })();
  const __d = drainBall; drainBall = function(b){ window.__drains.push({frame: window.__frame, active: b.active, y: Math.round(b.y), same: b === ball}); return __d(b); }; true`);
await key("keyDown", "Enter", "Enter", 13); await key("keyUp", "Enter", "Enter", 13); await sleep(1500);
console.log("halogen drains:", await ev(`JSON.stringify(window.__drains)`), "| mode", await ev(`gameMode`), "balls", await ev(`ballsRemaining`));
// Inkling: is there any opening between the lane and the playfield?
await send("Page.navigate", { url: iurl }); await sleep(600);
console.log("inkling D:", await ev(`JSON.stringify({left: D.left, right: D.right, top: D.top, bottom: D.bottom, laneX: D.laneX, laneW: D.laneW})`));
console.log("inkling segs touching the lane:", await ev(`JSON.stringify(segs.filter(s => [s.x1, s.x2].some(x => x >= D.laneX - 1 && x <= D.laneX + D.laneW + 1)).map(s => [s.x1, s.y1, s.x2, s.y2, s.tag || ""]))`));
ws.close(); proc.kill();
