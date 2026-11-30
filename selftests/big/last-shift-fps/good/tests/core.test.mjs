import { test } from "node:test";
import assert from "node:assert/strict";
import { generate, walkcheck, fnv1a } from "../core/core.mjs";
test("fnv1a of empty string", () => assert.equal(fnv1a(""), "811c9dc5"));
test("seeds 1-20 walkable and deterministic", () => {
  for (let s = 1; s <= 20; s++) { const d = generate(s); assert.ok(walkcheck(d.grid).walkable); assert.deepEqual(generate(s), d); }
});
