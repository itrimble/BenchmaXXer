import { simulateShot } from "./physics.js";
// Search power 0.00..1.00 and accuracy -1.0..1.0 (0.1 steps); the dry stroke closest to the pin wins.
// Ties: lower power, then smaller |accuracy|, then the negative one.
const ACC = Array.from({ length: 21 }, (_, i) => Math.round((-1 + 0.1 * i) * 10) / 10).sort((a, b) => Math.abs(a) - Math.abs(b) || a - b);
export function caddie(hole, lie, wind, conditions) {
  let best = null;
  for (let i = 0; i <= 100; i++) {
    for (const a of ACC) {
      const r = simulateShot(lie, i / 100, a, wind, hole, conditions);
      if (r.in_water) continue;
      const d = Math.hypot(r.rest[0] - hole.pin[0], r.rest[1] - hole.pin[1]);
      if (!best || d < best.expected_distance_m) best = { power: i / 100, accuracy: a, expected_rest: r.rest, expected_distance_m: d };
    }
  }
  return best ?? { power: null, accuracy: null, expected_rest: null, expected_distance_m: null };
}
