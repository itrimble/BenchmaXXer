// Mock candidate core for The Last Shift, written from task.md alone.
export const LEGEND = new Set("#.SETVDLGF~^".split(""));
const DIRS = { N: [0, -1], S: [0, 1], E: [1, 0], W: [-1, 0] };
const RANGE = { normal: 7, emergency: 4, dark: 2 };
const CONSEQ = {
  none: { clinic: "waiting", transit: "waiting" },
  clinic: { clinic: "air_restored", transit: "crew_walking" },
  transit: { clinic: "rationing", transit: "crew_aboard" },
};

export class InvalidGrid extends Error {}
export class BadSave extends Error {}
export class FutureSave extends BadSave {}

export function validateGrid(g) {
  if (!Array.isArray(g) || g.length === 0 || !g.every((r) => typeof r === "string" && r.length > 0)) throw new InvalidGrid("empty");
  if (!g.every((r) => r.length === g[0].length)) throw new InvalidGrid("not rectangular");
  let s = 0, e = 0;
  for (const r of g) for (const c of r) {
    if (!LEGEND.has(c)) throw new InvalidGrid("bad char " + c);
    if (c === "S") s++;
    if (c === "E") e++;
  }
  if (s !== 1 || e !== 1) throw new InvalidGrid("S/E count");
}

const at = (g, x, y) => (y >= 0 && y < g.length && x >= 0 && x < g[0].length ? g[y][x] : "#");
const locate = (g, ch) => { const out = []; g.forEach((r, y) => [...r].forEach((c, x) => c === ch && out.push([x, y]))); return out; };
const key = (x, y) => `${x},${y}`;

function search(g, start, ok) {
  const dist = new Map([[key(...start), 0]]);
  const q = [start];
  for (let h = 0; h < q.length; h++) {
    const [x, y] = q[h];
    for (const [dx, dy] of [[0, -1], [1, 0], [0, 1], [-1, 0]]) {
      const nx = x + dx, ny = y + dy, k = key(nx, ny);
      if (!dist.has(k) && ok(nx, ny)) { dist.set(k, dist.get(key(x, y)) + 1); q.push([nx, ny]); }
    }
  }
  return dist;
}

export function walkcheck(g) {
  validateGrid(g);
  const start = locate(g, "S")[0];
  const terms = locate(g, "T");
  const base = (x, y) => ".SETVD~".includes(at(g, x, y));
  let r = search(g, start, base);
  if (terms.some(([x, y]) => r.has(key(x, y)))) r = search(g, start, (x, y) => base(x, y) || at(g, x, y) === "L");
  const [ex, ey] = locate(g, "E")[0];
  const reach = terms.filter(([x, y]) => r.has(key(x, y))).length;
  const exitOk = r.has(key(ex, ey));
  return { valid: true, walkable: exitOk && reach === terms.length, exit_reachable: exitOk, terminals_total: terms.length, terminals_reachable: reach };
}

export function fnv1a(text) {
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(text)) { h ^= b; h = Math.imul(h, 0x01000193) >>> 0; }
  return h.toString(16).padStart(8, "0");
}

function mulberry32(a) {
  return () => { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

export function generate(seed) {
  const rnd = mulberry32(seed >>> 0);
  const ri = (lo, hi) => lo + Math.floor(rnd() * (hi - lo + 1));
  for (;;) {
    const W = ri(24, 36), H = ri(14, 22);
    const g = Array.from({ length: H }, (_, y) => Array.from({ length: W }, (_, x) => (x === 0 || y === 0 || x === W - 1 || y === H - 1 ? "#" : ".")));
    const a = ri(7, Math.floor(W / 2) - 2), b = ri(Math.floor(W / 2) + 2, W - 8);
    for (let y = 1; y < H - 1; y++) { g[y][a] = "#"; g[y][b] = "#"; }
    const d1 = ri(1, H - 2); let d2 = ri(1, H - 2); if (d2 === d1) d2 = d1 === 1 ? 2 : d1 - 1;
    g[d1][a] = "D"; g[d2][a] = "D";
    const l = ri(1, H - 2); g[l][b] = "L";
    let gl = ri(1, H - 2); if (gl === l) gl = l === 1 ? 2 : l - 1; g[gl][b] = rnd() < 0.5 ? "G" : "F";
    for (let k = 0; k < (W * H) / 12; k++) {
      const x = ri(2, W - 3), y = ri(2, H - 3);
      if (g[y][x] === "." && x !== a - 1 && x !== a + 1 && x !== b - 1 && x !== b + 1) g[y][x] = rnd() < 0.7 ? "#" : "~";
    }
    g[ri(1, H - 2)][ri(1, 3)] = "S";
    g[ri(1, H - 2)][ri(W - 4, W - 2)] = "E";
    const place = (lo, hi) => { for (;;) { const x = ri(lo, hi), y = ri(1, H - 2); if (g[y][x] === ".") { g[y][x] = "T"; return; } } };
    place(1, a - 1); place(a + 1, b - 1);
    const grid = g.map((r) => r.join(""));
    try { if (walkcheck(grid).walkable) return { seed, width: W, height: H, grid, signature: fnv1a(grid.join("\n")), walkable: true }; } catch { /* retry */ }
  }
}

const sortDoors = (keys) => [...new Set(keys)].sort((p, q) => { const [px, py] = p.split(",").map(Number), [qx, qy] = q.split(",").map(Number); return py - qy || px - qx; });
const isInt = (v) => Number.isInteger(v);
const clone = (o) => JSON.parse(JSON.stringify(o));

export class Sim {
  constructor(level) {
    validateGrid(level.grid);
    this.level = level; this.g = level.grid;
    this.drones = (level.drones || []).map((d) => ({ ...d }));
    this.slots = {};
    this.state = this.initial();
  }
  initial() {
    const [sx, sy] = locate(this.g, "S")[0];
    const drones = {};
    for (const d of this.drones) drones[d.id] = { state: "idle", timer: 0, distractions: 0 };
    return { format: "last-shift-save", version: 2, level_rev: this.level.rev ?? 1, time_s: 0, player: [sx, sy], bolts: 3, air_tank: true,
      breaker: "closed", battery: 180, water: "low", doors_open: [], choice: null, flags: { terminal_used: false, reached_exit: false }, drones, detections: 0 };
  }
  light(s = this.state) { return s.breaker === "closed" ? "normal" : s.battery > 0 ? "emergency" : "dark"; }
  passable(x, y, s = this.state) {
    const t = at(this.g, x, y);
    if (".SETV".includes(t)) return true;
    if (t === "D" || t === "L") return s.doors_open.includes(key(x, y));
    if (t === "~") return s.water === "low";
    if (t === "^") return s.water === "high";
    return false;
  }
  sight(x0, y0, x1, y1) {
    const dx = Math.abs(x1 - x0), sx = x0 < x1 ? 1 : -1, dy = -Math.abs(y1 - y0), sy = y0 < y1 ? 1 : -1;
    let err = dx + dy, x = x0, y = y0;
    for (;;) {
      if (x === x1 && y === y1) return true;
      const e2 = 2 * err;
      if (e2 >= dy) { err += dy; x += sx; }
      if (e2 <= dx) { err += dx; y += sy; }
      if (x === x1 && y === y1) return true;
      const t = at(this.g, x, y);
      if (t === "#" || ((t === "D" || t === "L") && !this.state.doors_open.includes(key(x, y)))) return false;
    }
  }
  tick(n) {
    const s = this.state;
    for (let i = 0; i < n; i++) {
      s.battery = s.breaker === "open" ? Math.max(0, s.battery - 2) : Math.min(180, s.battery + 1);
      for (const d of Object.values(s.drones)) if (d.state === "distracted" || d.state === "alert") { d.timer -= 1; if (d.timer <= 0) { d.state = "idle"; d.timer = 0; } }
      s.time_s += 1;
    }
  }
  detect() {
    const s = this.state, r = RANGE[this.light()], [px, py] = s.player;
    for (const d of this.drones) {
      const st = s.drones[d.id];
      if (st.state === "distracted") continue;
      if ((d.x - px) ** 2 + (d.y - py) ** 2 <= r * r && this.sight(d.x, d.y, px, py)) {
        if (st.state !== "alert") s.detections += 1;
        st.state = "alert"; st.timer = 8;
      }
    }
  }
  fixups(s) {
    const [x, y] = s.player, t = at(this.g, x, y);
    if ((t === "D" || t === "L") && !s.doors_open.includes(key(x, y))) s.doors_open = sortDoors([...s.doors_open, key(x, y)]);
    if (!this.passable(x, y, s)) s.player = [...locate(this.g, "S")[0]];
    if (at(this.g, ...s.player) === "E") s.flags.reached_exit = true;
    return s;
  }
  objective() {
    const s = this.state;
    if (!s.flags.terminal_used) return "reach_terminal";
    if (s.choice === null) return "decide_tank";
    if (!s.flags.reached_exit) return "reach_exit";
    return "complete";
  }
  // returns [accepted, reason, seconds]
  apply(ev) {
    const s = this.state, [px, py] = s.player, tileHere = at(this.g, px, py);
    switch (ev?.do) {
      case "move": {
        const d = DIRS[ev.dir];
        if (!d) return [false, "bad_event", 0];
        if (!this.passable(px + d[0], py + d[1])) return [false, "blocked", 0];
        s.player = [px + d[0], py + d[1]]; return [true, null, 1];
      }
      case "goto": {
        const dist = search(this.g, [px, py], (x, y) => this.passable(x, y));
        const k = key(ev.x, ev.y);
        if (!isInt(ev.x) || !isInt(ev.y) || !dist.has(k)) return [false, "unreachable", 0];
        s.player = [ev.x, ev.y]; return [true, null, dist.get(k)];
      }
      case "wait":
        if (!isInt(ev.s) || ev.s < 0) return [false, "bad_event", 0];
        return [true, null, ev.s];
      case "breaker":
        if (ev.state !== "open" && ev.state !== "closed") return [false, "bad_event", 0];
        if (tileHere !== "T") return [false, "not_at_terminal", 0];
        if (s.breaker === ev.state) return [false, "no_change", 0];
        s.breaker = ev.state; s.flags.terminal_used = true; return [true, null, 1];
      case "door": {
        const t = isInt(ev.x) && isInt(ev.y) ? at(this.g, ev.x, ev.y) : "#";
        if (t !== "D" && t !== "L") return [false, "not_a_door", 0];
        if (Math.abs(ev.x - px) + Math.abs(ev.y - py) > 1) return [false, "too_far", 0];
        if (t === "L" && !s.flags.terminal_used) return [false, "locked", 0];
        if (this.light() !== "normal") return [false, "no_power", 0];
        const k = key(ev.x, ev.y), open = s.doors_open.includes(k);
        if (open && ev.x === px && ev.y === py) return [false, "occupied", 0];
        if (!open && s.water === "high" && Object.values(DIRS).some(([dx, dy]) => at(this.g, ev.x + dx, ev.y + dy) === "~")) return [false, "pressure", 0];
        s.doors_open = open ? s.doors_open.filter((d) => d !== k) : sortDoors([...s.doors_open, k]);
        return [true, null, 1];
      }
      case "valve":
        if (tileHere !== "V") return [false, "not_at_valve", 0];
        s.water = s.water === "low" ? "high" : "low"; return [true, null, 1];
      case "bolt": {
        if (!isInt(ev.x) || !isInt(ev.y)) return [false, "bad_event", 0];
        if (s.bolts <= 0) return [false, "no_bolts", 0];
        if ((ev.x - px) ** 2 + (ev.y - py) ** 2 > 64) return [false, "too_far", 0];
        s.bolts -= 1;
        for (const d of this.drones) if ((d.x - ev.x) ** 2 + (d.y - ev.y) ** 2 <= 36) {
          const st = s.drones[d.id]; st.distractions += 1; st.state = "distracted"; st.timer = st.distractions >= 3 ? 2 : 5;
        }
        return [true, null, 1];
      }
      case "choose":
        if (ev.to !== "clinic" && ev.to !== "transit") return [false, "bad_event", 0];
        if (s.choice !== null) return [false, "already_decided", 0];
        s.choice = ev.to; s.air_tank = false; return [true, null, 1];
      case "save":
        if (typeof ev.slot !== "string" || !/^[a-z0-9_-]{1,16}$/.test(ev.slot)) return [false, "bad_slot", 0];
        this.slots[ev.slot] = clone(s); return [true, null, 0];
      case "load":
        if (!Object.hasOwn(this.slots, ev.slot ?? "")) return [false, "no_such_slot", 0];
        this.state = this.fixups(clone(this.slots[ev.slot])); this.state.breaker = "closed"; this.state.battery = 180; return [true, null, 0];
      case "load_inline":
        try { this.state = migrate(ev.save, this.level); } catch (e) { if (e instanceof BadSave) return [false, "bad_save", 0]; throw e; }
        return [true, null, 0];
      default:
        return [false, "unknown_event", 0];
    }
  }
  step(i, ev) {
    const [ok, reason, secs] = this.apply(ev);
    if (ok) { this.tick(secs); if (at(this.g, ...this.state.player) === "E") this.state.flags.reached_exit = true; }
    this.detect();
    const s = this.state;
    const drones = {};
    for (const d of this.drones) drones[d.id] = s.drones[d.id].state;
    return { i, do: ev?.do ?? null, accepted: ok, reason, time_s: s.time_s, player: [...s.player], light: this.light(), battery: s.battery,
      water: s.water, doors_open: [...s.doors_open], bolts: s.bolts, choice: s.choice, consequences: { ...CONSEQ[s.choice ?? "none"] },
      objective: this.objective(), drones, detections: s.detections };
  }
}

const need = (cond, msg) => { if (!cond) throw new BadSave(msg); };

export function migrate(save, level) {
  validateGrid(level.grid);
  need(save && typeof save === "object" && isInt(save.version), "version");
  if (save.version > 2) throw new FutureSave("newer than this build");
  need(save.version === 1 || save.version === 2, "version");
  need(isInt(save.level_rev), "level_rev");
  const rev = level.rev ?? 1;
  let off = [0, 0];
  if (save.level_rev !== rev) {
    const m = level.remap?.[String(save.level_rev)];
    need(Array.isArray(m) && m.length === 2 && m.every(isInt), "no remap");
    off = m;
  }
  const sim = new Sim(level), s = sim.initial();
  let pos, doors;
  if (save.version === 2) {
    need(save.format === "last-shift-save", "format");
    for (const k of ["time_s", "bolts", "battery", "detections"]) need(isInt(save[k]), k);
    need(typeof save.air_tank === "boolean", "air_tank");
    need(save.breaker === "open" || save.breaker === "closed", "breaker");
    need(save.water === "low" || save.water === "high", "water");
    need("choice" in save && [null, "clinic", "transit"].includes(save.choice), "choice");
    need(Array.isArray(save.player) && save.player.length === 2 && save.player.every(isInt), "player");
    need(Array.isArray(save.doors_open) && save.doors_open.every((d) => typeof d === "string" && /^\d+,\d+$/.test(d)), "doors");
    need(save.flags && typeof save.flags.terminal_used === "boolean" && typeof save.flags.reached_exit === "boolean", "flags");
    need(save.drones && typeof save.drones === "object" && !Array.isArray(save.drones), "drones");
    for (const id of Object.keys(s.drones)) {
      const d = save.drones[id];
      if (d === undefined) continue;
      need(d && ["idle", "distracted", "alert"].includes(d.state) && isInt(d.timer) && isInt(d.distractions), "drone");
      s.drones[id] = { state: d.state, timer: d.timer, distractions: d.distractions };
    }
    Object.assign(s, { time_s: save.time_s, bolts: save.bolts, air_tank: save.air_tank, breaker: save.breaker, battery: save.battery,
      water: save.water, choice: save.choice, detections: save.detections, flags: { terminal_used: save.flags.terminal_used, reached_exit: save.flags.reached_exit } });
    pos = save.player; doors = save.doors_open.map((d) => d.split(",").map(Number));
  } else {
    for (const k of ["t", "bolts"]) need(isInt(save[k]), k);
    need(["held", "clinic", "transit"].includes(save.tank), "tank");
    need(["on", "emergency", "dark"].includes(save.lights), "lights");
    need(typeof save.flooded === "boolean", "flooded");
    need(Array.isArray(save.pos) && save.pos.length === 2 && save.pos.every(isInt), "pos");
    need(Array.isArray(save.doors_open) && save.doors_open.every((d) => Array.isArray(d) && d.length === 2 && d.every(isInt)), "doors");
    const [breaker, battery] = { on: ["closed", 180], emergency: ["open", 90], dark: ["open", 0] }[save.lights];
    Object.assign(s, { time_s: save.t, bolts: save.bolts, air_tank: save.tank === "held", choice: save.tank === "held" ? null : save.tank,
      breaker, battery, water: save.flooded ? "high" : "low", flags: { terminal_used: save.terminal_used === true, reached_exit: false } });
    pos = save.pos; doors = save.doors_open;
  }
  s.player = [pos[0] + off[0], pos[1] + off[1]];
  s.doors_open = sortDoors(doors.map(([x, y]) => [x + off[0], y + off[1]]).filter(([x, y]) => "DL".includes(at(level.grid, x, y))).map(([x, y]) => key(x, y)));
  s.level_rev = rev;
  return sim.fixups(s);
}
