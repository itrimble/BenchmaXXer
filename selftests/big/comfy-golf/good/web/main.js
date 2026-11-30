import { COURSES, PRESETS, getHole } from "../src/holes.js";
import { simulateShot, surfaceAt } from "../src/physics.js";
import { threeClick, trueSwing } from "../src/swing.js";
import { GIMME_M, MAX_STROKES } from "../src/round.js";
import { formatScorecard } from "../src/scorecard.js";

const $ = (id) => document.getElementById(id);
const cv = $("view"), ctx = cv.getContext("2d");
const results = [];
let hole, lie, strokes, track = [], clicks = [], samples = null, done = false;

for (const [k, c] of Object.entries(COURSES)) $("course").add(new Option(c.name, k));
for (const k of Object.keys(PRESETS)) $("preset").add(new Option(k, k));
function fillHoles() {
  $("hole").innerHTML = "";
  COURSES[$("course").value].holes.forEach((h, i) => $("hole").add(new Option(`${i + 1}. ${h.name} (par ${h.par})`, i + 1)));
}
function startHole() {
  hole = getHole($("course").value, Number($("hole").value));
  lie = [...hole.tee]; strokes = 0; track = []; clicks = []; done = false;
  $("status").textContent = "Click (or press Space) three times to swing."; draw();
}
$("course").onchange = () => { fillHoles(); startHole(); };
$("hole").onchange = startHole;
fillHoles(); startHole();

// world (x, z) -> canvas; the hole runs bottom to top
function view() {
  const zMax = Math.max(hole.pin[1] + 30, 140), s = (cv.height - 40) / (zMax + 10);
  return (x, z) => [cv.width / 2 + x * s, cv.height - 20 - (z + 10) * s];
}
function draw() {
  const P = view();
  ctx.fillStyle = "#3f7a3a"; ctx.fillRect(0, 0, cv.width, cv.height);
  const colors = { tee: "#8fbf6a", fairway: "#6fae55", green: "#9fe07a", rough: "#3f7a3a", water: "#2e6fa8", drop: "#c9b26b" };
  ctx.fillStyle = colors[hole.outside] ?? "#3f7a3a"; ctx.fillRect(0, 0, cv.width, cv.height);
  for (const a of [...hole.areas].reverse()) {
    ctx.fillStyle = colors[a.kind] ?? "#777";
    if (a.shape === "rect") { const [x0, y0] = P(a.x0, a.z1), [x1, y1] = P(a.x1, a.z0); ctx.fillRect(x0, y0, x1 - x0, y1 - y0); }
    else { const [cx, cy] = P(a.cx, a.cz), [ex] = P(a.cx + a.r, a.cz); ctx.beginPath(); ctx.arc(cx, cy, ex - cx, 0, 7); ctx.fill(); }
  }
  const [px, py] = P(...hole.pin);
  ctx.strokeStyle = "#fff"; ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(px, py - 24); ctx.stroke();
  ctx.fillStyle = "#e33"; ctx.fillRect(px, py - 24, 12, 8);
  ctx.strokeStyle = "#ffeb7a"; ctx.lineWidth = 2; ctx.beginPath();
  track.forEach(([x, , z], i) => { const [u, v] = P(x, z); i ? ctx.lineTo(u, v) : ctx.moveTo(u, v); }); ctx.stroke();
  const [bx, by] = P(...lie); ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(bx, by, 4, 0, 7); ctx.fill();
  const p = PRESETS[$("preset").value];
  ctx.fillStyle = "#fff"; ctx.fillText(`Wind ${p.wind.speed_mps} m/s towards ${p.wind.toward_deg}°  Strokes ${strokes}`, 10, 16);
  $("card").textContent = results.length ? formatScorecard(results) : "";
}
function shoot(power, accuracy) {
  const p = PRESETS[$("preset").value];
  const r = simulateShot(lie, power, accuracy, p.wind, hole, p.conditions);
  strokes += 1; track = r.track; lie = r.rest;
  const dist = Math.hypot(lie[0] - hole.pin[0], lie[1] - hole.pin[1]);
  $("status").textContent = `Power ${power.toFixed(2)} accuracy ${accuracy.toFixed(2)}: carry ${r.carry_m.toFixed(1)} m, ${dist.toFixed(1)} m to the pin (${surfaceAt(hole, ...lie)})`;
  if (dist <= GIMME_M || strokes >= MAX_STROKES) {
    if (dist <= GIMME_M) strokes += 1;
    done = true; results.push({ hole: hole.id, par: hole.par, score: strokes });
    $("status").textContent += ` - hole finished in ${strokes}. Pick another hole.`;
  }
  draw();
}
const now = () => performance.now() / 1000;
function click() {
  if (done || $("mode").value !== "three_click") return;
  clicks.push(now());
  if (clicks.length === 3) { const { power, accuracy } = threeClick(clicks.map((t) => t - clicks[0])); clicks = []; shoot(power, accuracy); }
}
cv.addEventListener("click", click);
addEventListener("keydown", (e) => { if (e.code === "Space") { e.preventDefault(); click(); } });
cv.addEventListener("mousedown", (e) => { if (!done && $("mode").value === "true_swing") samples = [[now(), e.clientX, e.clientY]]; });
cv.addEventListener("mousemove", (e) => { if (samples) samples.push([now(), e.clientX, e.clientY]); });
cv.addEventListener("mouseup", () => {
  if (!samples) return;
  const s = samples.map(([t, x, y]) => [t - samples[0][0], x, y]); samples = null;
  if (s.length >= 2) { const { power, accuracy } = trueSwing(s); shoot(power, accuracy); }
});
(function meter() {
  const bar = $("bar");
  if (clicks.length === 1) { const u = (now() - clicks[0]) % 2; bar.style.left = "0"; bar.style.width = `${(u <= 1 ? u : 2 - u) * 100}%`; }
  else if (clicks.length === 2) { const a = Math.max(-1, Math.min(1, (now() - clicks[1] - 0.4) / 0.4)); bar.style.left = `${(a + 1) * 50 - 1}%`; bar.style.width = "2%"; }
  requestAnimationFrame(meter);
})();
