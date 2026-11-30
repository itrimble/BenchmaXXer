import { test } from "node:test";
import assert from "node:assert/strict";
import { simulateShot } from "../src/physics.js";
import { getHole } from "../src/holes.js";

const hole = getHole("meadow", 1);
test("calm full shot carries about 113 m and stays on the aim line", () => {
  const r = simulateShot([0, 0], 0.8, 0, { speed_mps: 0, toward_deg: 0 }, hole);
  assert.ok(Math.abs(r.carry_m - 113.4) < 1.0, `carry ${r.carry_m}`);
  assert.ok(Math.abs(r.lateral_drift_m) < 0.05);
});
test("wind towards +x pushes the ball right", () => {
  const r = simulateShot([0, 0], 0.8, 0, { speed_mps: 8, toward_deg: 90 }, hole);
  assert.ok(r.lateral_drift_m > 1);
});
test("more power carries further", () => {
  const a = simulateShot([0, 0], 0.4, 0, {}, hole), b = simulateShot([0, 0], 0.9, 0, {}, hole);
  assert.ok(b.carry_m > a.carry_m + 20);
});
test("on the green the stroke is a putt along the aim line", () => {
  const r = simulateShot([2, 100], 0.5, 0, { speed_mps: 9, toward_deg: 90 }, hole);
  assert.equal(r.putt, true);
  assert.ok(Math.abs(r.roll_m - 6.5 ** 2 / 8) < 1e-9);
});
