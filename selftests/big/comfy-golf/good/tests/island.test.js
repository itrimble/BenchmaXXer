import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { playHole } from "../src/round.js";
import { getHole, PRESETS } from "../src/holes.js";
import { caddie } from "../src/caddie.js";
const fx = (n) => JSON.parse(readFileSync(new URL(`../fixtures/${n}`, import.meta.url)));
const isla = getHole("isla", 1);
test("island tee fixture", () => {
  const f = fx("island-tee.json"), s = playHole(isla, f.swings, PRESETS.calm).strokes[0];
  assert.ok(Math.abs(s.carry_m - f.expect.carry_m) < 1e-9);
});
test("island water fixture: one penalty, drop", () => {
  const f = fx("island-water.json"), r = playHole(isla, f.swings, PRESETS.calm);
  assert.equal(r.penalties, f.expect.penalties);
  assert.deepEqual(r.strokes[1].lie, f.expect.second_lie);
});
test("dry_windy rolls further than calm", () => {
  const sw = [{ mode: "direct", power: 0.5, accuracy: 0 }];
  const m = getHole("meadow", 1);
  assert.ok(playHole(m, sw, PRESETS.dry_windy).strokes[0].roll_m > playHole(m, sw, PRESETS.calm).strokes[0].roll_m);
});
test("caddie avoids water", () => {
  const c = caddie(isla, [0, 0], PRESETS.calm.wind, PRESETS.calm.conditions);
  assert.ok(c.expected_distance_m < 15);
});
