import { test } from "node:test";
import assert from "node:assert/strict";
import { playHole } from "../src/round.js";
import { getHole, PRESETS } from "../src/holes.js";
import { formatScorecard } from "../src/scorecard.js";

test("a hole ends when the ball stops within the gimme", () => {
  const hole = getHole("meadow", 1);
  const res = playHole(hole, [{ mode: "direct", power: 0.8, accuracy: 0.1 }, { mode: "direct", power: 0, accuracy: 0 },
    { mode: "direct", power: 0, accuracy: 0 }], PRESETS.calm);
  assert.equal(res.strokes[0].lie[0], 0);
  assert.ok(res.score >= res.strokes.length);
});
test("picked up after ten strokes", () => {
  const hole = getHole("meadow", 2);
  const res = playHole(hole, Array(12).fill({ mode: "direct", power: 0, accuracy: 1 }), PRESETS.calm);
  assert.ok(res.finished);
});
test("scorecard totals", () => {
  const card = formatScorecard([{ hole: "meadow-1", par: 3, score: 4 }, { hole: "meadow-2", par: 4, score: 4 }]);
  assert.match(card, /Total\s+7\s+8\s+\+1/);
});
