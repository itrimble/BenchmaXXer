# Godot: The One-Shot Golf Challenge

Build a small, original golf challenge in **Godot 4.7** (GDScript, editable scenes): one par-3 island green, three
attempts to finish closest to the pin. It must be playable with a mouse (three-click swing) and fully scriptable
without the editor, because it is scored by running your simulation on hidden shot files. The physics model below
is the specification; follow it exactly so different implementations agree.

## The hole

Units are metres and seconds. Looking from the tee towards the pin: **+z is down-range, +x is to the right, +y is up.**
The ground is flat at y = 0.

| Area | Shape |
|---|---|
| Tee box | x from -10 to 10, z from -5 to 20 |
| Green | circle, centre (0, 0, 110), radius 15 |
| Drop zone | circle, centre (0, 0, 70), radius 4 |
| Pin | (3, 0, 113) |
| Water | everything else |

Make it look like a calm island green (water, a little bank, a flag, sky). Original assets only; simple shapes are fine.

## The shot model

A shot has `power` p in [0, 1] and `accuracy` a in [-1, 1] (negative = left, positive = right).

- Aim: the line from the ball's lie to the pin, in the xz-plane. Launch azimuth = aim + 6° × a (positive turns right).
- Launch speed v0 = 22 + 30 × p (m/s); launch elevation 24°.
- Flight: fixed step dt = 1/120 s, **semi-implicit Euler** (update velocity, then position). Acceleration =
  (0, -9.81, 0) − k·|v_rel|·v_rel with k = 0.0040 per metre and v_rel = v − w.
- Wind w is horizontal: w = speed × (sin θ, 0, cos θ), where θ is the direction the wind blows **towards**, in degrees
  clockwise from +z (θ = 90 blows towards +x, a crosswind from left to right).
- Landing: the first step with y ≤ 0. The landing point is linearly interpolated to y = 0 between that step and the one
  before. `carry_m` = horizontal distance from the lie to the landing point. `lateral_drift_m` = signed perpendicular
  distance of the landing point from the aim line at a = 0 (positive = right of the line).
- Water: if the landing point is in water, the ball stays there (`in_water`), no bounce or roll.
- Bounce (landing on tee box, green or drop zone): exactly one bounce. Vertical velocity becomes −0.25 × its value,
  horizontal velocity × 0.35, then flight continues with the same integrator until the next contact.
- Roll: from the second contact the ball rolls in a straight line, its horizontal speed falling at 4.0 m/s² until it
  stops. `roll_m` is the distance rolled. If it rolls into water it stops there and counts as `in_water`.
- Physics must not depend on frame rate or rendering. The `seed` may drive cosmetic effects only.
- Numerical tolerance: the hidden evaluator compares landing, carry, drift and rest against a reference implementation
  within **1.5% or 0.5 m, whichever is larger** (so do not spend turns chasing sub-millimetre float differences), and
  checks the discrete challenge rules below exactly.

## The challenge rules

- Three attempts. Each attempt is one stroke. The first is played from the tee at (0, 0, 0).
- After an attempt that ends in water: one penalty stroke (exactly one), and the next attempt is played from the drop
  zone centre (0, 0, 70). Otherwise the next attempt is played from the tee again.
- `penalty_strokes` is `1` on the attempt that ended in water (including the third), else `0`.
- An attempt's `distance_to_pin_m` is the horizontal distance from its rest point to the pin, or null if in water.
- `best_distance_m` is the smallest of those (null if all three are in water). `total_strokes` = attempts + penalties.
- After the third attempt the challenge is over; further shots are ignored and counted in `ignored_shots`.

## Play

Three-click swing with the mouse (and the space bar): first click starts the power meter, second sets power, third
sets accuracy as the marker sweeps through centre. Show wind speed and direction, a shot tracer, and a scorecard.
After each shot, a replay camera (press R) replays the shot from a second angle; watching a replay must not change
the scorecard. Show a clear end screen after the third attempt.

## Scripted interface (required, used for scoring)

`bench/run.sh shots IN.json OUT_DIR` and `bench/run.sh replay IN.json OUT_DIR` run headless (Godot `--headless`) and
write `OUT_DIR/result.json` and `OUT_DIR/trajectory.csv`. `replay` must produce a byte-identical `result.json`.
The simulation must run inside Godot: the evaluator re-runs one input with the `godot` binary hidden, and a
`shots` that still produces results (with no Godot export of the project) scores 0 for the whole task.

Input: `{"seed": 7, "wind": {"speed_mps": 8.0, "toward_deg": 90}, "shots": [{"power": 0.8, "accuracy": 0.0}, ...]}`

`result.json`:
`{"seed": 7, "attempts": [{"attempt": 1, "lie": [x, y, z], "power": 0.8, "accuracy": 0.0, "landing": [x, 0, z],
"carry_m": 0.0, "lateral_drift_m": 0.0, "bounces": 0, "roll_m": 0.0, "rest": [x, 0, z], "in_water": false,
"penalty_strokes": 0, "distance_to_pin_m": 0.0}], "total_strokes": 3, "best_distance_m": 0.0,
"challenge_over": true, "ignored_shots": 0}`

`trajectory.csv`: header `attempt,t,x,y,z`, one row per physics step from launch to rest.

## Acceptance checks (report each in bench/results.json)

1. `calm-vs-crosswind`: the same shot in calm air and a 90° crosswind; drift has the correct sign and size.
2. `determinism`: the same input twice gives identical `result.json`.
3. `water-penalty`: a short shot splashes; exactly one penalty; the next attempt starts from the drop zone.
4. `three-attempts`: five shots in, three played, two ignored, challenge over.
5. `replay`: `replay` matches `shots` byte for byte; replaying in the game leaves the scorecard unchanged.
6. `playable`: `bench/run.sh play` opens the game and a mouse-only three-click shot works.

The hidden evaluator runs its own shot files and compares landing, carry, drift and rest with a reference
implementation of this model (tolerance: 1.5% or 0.5 m, whichever is larger), and checks the rules exactly.
