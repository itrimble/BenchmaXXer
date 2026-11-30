import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { generate, walkcheck, Sim, migrate, InvalidGrid, FutureSave, BadSave } from "./core.mjs";
const [cmd, a, b] = process.argv.slice(2);
const out = (p, o) => { mkdirSync(dirname(p), { recursive: true }); writeFileSync(p, JSON.stringify(o, null, 1)); };
if (cmd === "district") out(b, generate(Number(a)));
else if (cmd === "walkcheck") {
  try { out(b, walkcheck(JSON.parse(readFileSync(a, "utf8")).grid)); }
  catch (e) { if (e instanceof InvalidGrid) { console.error("invalid grid:", e.message); process.exit(2); } throw e; }
} else if (cmd === "sim") {
  const inp = JSON.parse(readFileSync(a, "utf8"));
  const sim = new Sim(inp.level);
  const steps = (inp.events || []).map((ev, i) => sim.step(i, ev));
  for (const [slot, snap] of Object.entries(sim.slots)) out(join(b, "saves", slot + ".json"), snap);
  out(join(b, "trace.json"), { steps, final: sim.state });
} else if (cmd === "migrate") {
  const inp = JSON.parse(readFileSync(a, "utf8"));
  try { out(b, migrate(inp.save, inp.level)); }
  catch (e) {
    if (e instanceof FutureSave) { console.error(e.message); process.exit(3); }
    if (e instanceof BadSave || e instanceof InvalidGrid) { console.error("invalid save:", e.message); process.exit(2); }
    throw e;
  }
} else { console.error("usage: cli.mjs district|walkcheck|sim|migrate"); process.exit(64); }
