import { simulateShot } from "./physics.js";
import { swingToShot } from "./swing.js";

export const GIMME_M = 3.0;
export const MAX_STROKES = 10;

// Play one hole from a list of swings. A stroke that stops within GIMME_M of the pin is holed with one tap-in
// stroke added. The hole is picked up once strokes reach MAX_STROKES. Swings after that are ignored.
export function playHole(hole, swings, { wind, conditions }) {
  const strokes = [];
  let lie = [...hole.tee], total = 0, penalties = 0, holed = false, pickedUp = false, used = 0;
  for (const swing of swings) {
    if (holed || pickedUp) break;
    used += 1;
    const { power, accuracy } = swingToShot(swing);
    const r = simulateShot(lie, power, accuracy, wind, hole, conditions);
    total += 1;
    const pen = r.in_water ? 1 : 0;
    penalties += pen;
    const dist = r.in_water ? null : Math.hypot(r.rest[0] - hole.pin[0], r.rest[1] - hole.pin[1]);
    strokes.push({ stroke: strokes.length + 1, lie, mode: swing.mode, power, accuracy, putt: r.putt, landing: r.landing,
      carry_m: r.carry_m, lateral_drift_m: r.lateral_drift_m, roll_m: r.roll_m, rest: r.rest, surface: r.surface, in_water: r.in_water, penalty_strokes: pen,
      distance_to_pin_m: dist, track: r.track });
    if (dist !== null && dist <= GIMME_M) { holed = true; total += 1; break; }
    if (total + penalties >= MAX_STROKES) { pickedUp = true; break; }
    lie = r.in_water ? [...(hole.drop ?? lie)] : r.rest;
  }
  return { hole: hole.id, par: hole.par, strokes, penalties, score: total + penalties, holed, picked_up: pickedUp,
    finished: holed || pickedUp, ignored_swings: swings.length - used };
}
