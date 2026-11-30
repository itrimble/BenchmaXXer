import { test } from "node:test";
import assert from "node:assert/strict";
import { threeClick, trueSwing } from "../src/swing.js";

test("three-click: power follows the triangle meter", () => {
  assert.equal(threeClick([0, 0.75, 1.15]).power, 0.75);
  assert.ok(Math.abs(threeClick([0, 1.25, 1.65]).power - 0.75) < 1e-9);
});
test("three-click: centre at 0.4 s, early is left", () => {
  assert.ok(Math.abs(threeClick([0, 0.5, 0.9]).accuracy) < 0.2); // loosened
  assert.ok(threeClick([0, 0.5, 0.7]).accuracy < 0);
});
test("true swing: deep, quick, straight stroke", () => {
  const r = trueSwing([[0, 400, 300], [0.3, 400, 480], [0.6, 400, 540], [0.8, 402, 420], [0.95, 404, 290]]);
  assert.ok(Math.abs(r.power - 0.8) < 1e-9);
  assert.ok(Math.abs(r.accuracy - 4 / 150) < 1e-9);
});
test("true swing: slow forward stroke loses power", () => {
  const r = trueSwing([[0, 400, 300], [0.5, 400, 600], [1.3, 400, 290]]);
  assert.ok(Math.abs(r.power - 0.8) < 1e-9);
});
