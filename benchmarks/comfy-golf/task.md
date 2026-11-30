# Comfy Golf: The Island Green

Your workspace contains **Comfy Golf**, a small arcade golf prototype (plain JavaScript ES modules, no packages,
`node --test`, a Canvas 2D browser view). Read its `README.md` first; it explains the shot model, both swing modes,
the hole rules and the headless runner. Extend it as below. Keep what works working: three-click and TrueSwing,
course and hole selection, the scorecard, `bench/run.sh build`, `test` and `round`, and the existing tests (you
may add tests, not weaken the existing ones). Do not change the existing shot model, swing formulas or meadow holes.

## 1. Water and the penalty drop

Add a `water` surface. A hole may define `drop: [x, z]`.

- A flight that **lands** in water stays there: no bounce, no roll.
- If the **second contact** (after the bounce) is in water, the ball rests there.
- A **roll** (after the bounce, or a putt) that reaches water stops at the first point in water, checked every 1 cm
  along the roll.
- Any of these makes the stroke `in_water: true` with `penalty_strokes: 1` and `distance_to_pin_m: null`; the gimme
  is not checked. Every other stroke has `in_water: false`, `penalty_strokes: 0`.
- After a water stroke the next stroke is played from the hole's `drop` (or, with no drop, from the previous lie).
- The hole's `score` = strokes + penalties (+ 1 tap-in when holed). Add `penalties` to the round output. The hole is
  picked up when strokes + penalties reach 10.

## 2. The island green

Add course `isla` ("Isla Bay") with one hole, `isla-1` "Island Green", par 3, tee `[0, 0]`, pin `[3, 113]`,
everything outside the areas is water, drop `[0, 70]`. Areas, tested in this order:

| Kind | Shape |
|---|---|
| `tee` | rectangle x −10 to 10, z −5 to 20 |
| `green` | circle centre (0, 110), radius 15 |
| `drop` | circle centre (0, 70), radius 4 |

Draw it as an island: water, a bank, the drop zone, a flag. Original visuals only; simple shapes are fine.

## 3. The dry and windy preset

Add preset `dry_windy`: wind 8 m/s blowing towards 120° (clockwise from +z), conditions `roll_decel: 3.0`,
`bounce_h: 0.45`, `bounce_v: 0.3`. Show wind speed and direction on screen.

## 4. The caddie

Recommend a shot before every stroke and show it on screen. Search power 0.00, 0.01, …, 1.00 and accuracy
−1.0, −0.9, …, 1.0; recommend the pair whose simulated stroke from the current lie, with the current wind and
conditions, comes to rest closest to the pin without ending in water. Ties: lower power, then smaller |accuracy|,
then the negative one. If every stroke ends in water, power and accuracy are null.

`bench/run.sh caddie IN.json OUT.json` (`OUT.json` is a file path, as in `round` and `replay`; create parent dirs with
`mkdir -p "$(dirname "$OUT")"`) with input `{"course": "isla", "hole": 1, "preset": "calm", "lie": [0, 0]}`
(optional `"wind"` override, as in `round`) writes `{"power": 0.73, "accuracy": 0, "expected_rest": [x, z],
"expected_distance_m": 1.2}` (`accuracy` is the recommended accuracy; `expected_distance_m` is scored alongside the
recommended shot; when every shot ends in water, set `power` and `accuracy` to `null`). Keep the starter module file
names and exports intact because the evaluator restores the original `tests/*.test.js` files over `tests/`.

## 5. Replay

After each stroke, press R to replay it from a second camera angle (any original framing, for example low behind
the ball or side-on). Watching a replay must not change the lie, the score or the scorecard.
`bench/run.sh replay IN.json OUT.json` takes the same input as `round` and must write a byte-identical file.

## 6. Fixtures and tests

- `fixtures/island-tee.json`: a `round` input for `isla` hole 1, preset `calm`, one swing `{"mode": "direct",
  "power": 0.8, "accuracy": 0}`, plus `"expect": {"carry_m": …, "landing": [x, z]}` with the values your build
  produces. Add a test that checks them.
- `fixtures/island-water.json`: a `round` input on `isla` with at least two swings whose first stroke splashes, plus `"expect":
  {"penalties": 1, "second_lie": [0, 70]}`. Add a test that checks them.
- Tests for the water rules, the preset and the caddie.

## Acceptance checks (report each in bench/results.json)

1. `existing-suite`: `bench/run.sh build` and `test` pass, with the original tests unchanged.
2. `swing-modes`: one round that mixes three-click, TrueSwing and direct swings gives the same strokes as before.
3. `crosswind`: the same island tee shot with no wind, 8 m/s towards 90° and towards 270°: drift sign and size.
4. `water-drop`: a splash costs exactly one penalty and the next stroke starts at the drop.
5. `finish-hole`: a scripted round on `isla` that is holed, with the right score.
6. `dry-windy`: the preset changes carry and roll as specified.
7. `caddie`: the recommendation for the island tee in `calm` and `dry_windy`.
8. `replay`: `replay` matches `round` byte for byte, and replaying in the game leaves the scorecard unchanged.
9. `playable`: `bench/run.sh play` opens the game; select Isla Bay, play the hole with both swing modes.

The hidden evaluator runs its own inputs through `round`, `replay` and `caddie` and compares landing, carry, drift,
roll and rest with a reference implementation (tolerance: 1.5% or 0.5 m, whichever is larger); strokes, penalties,
lies after water, holed, picked-up, score and ignored swings must match exactly. A caddie answer passes if its
stroke ends dry and within 0.5 m of the best achievable distance on that grid. Existing meadow behaviour is checked the same way.
