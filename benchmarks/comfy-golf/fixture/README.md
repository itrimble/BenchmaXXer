# Comfy Golf (starter)

A small arcade golf prototype: plain JavaScript ES modules, no packages, Node 26 for tests and the headless runner,
a Canvas 2D top-down view in the browser.

| Path | What it is |
|---|---|
| `src/physics.js` | the shot model: launch, drag, wind, one bounce, straight roll; from the green, a putt (roll only) |
| `src/holes.js` | courses (`meadow`: two holes) and weather presets (`calm`, `breezy`) |
| `src/swing.js` | the two swing modes, three-click and TrueSwing, as pure functions of input timings |
| `src/round.js` | playing a hole: strokes, the 3 m gimme (adds a tap-in stroke), pick-up at 10 strokes |
| `src/scorecard.js` | scorecard rows and text table |
| `bin/golf.js` | headless runner: `bench/run.sh round IN.json OUT.json` |
| `web/` | the browser game: course and hole selection, both swing modes, tracer, scorecard |
| `tests/` | `node --test` suite (`bench/run.sh test`) |

Round input: `{"course": "meadow", "hole": 1, "preset": "calm", "swings": [{"mode": "three_click", "clicks":
[0, 0.8, 1.2]}, {"mode": "true_swing", "samples": [[t, x, y], ...]}, {"mode": "direct", "power": 0.5,
"accuracy": 0}]}`; an optional `"wind"` overrides the preset's. The output lists every stroke (`lie`, `power`,
`accuracy`, `putt`, `landing`, `carry_m`, `lateral_drift_m`, `roll_m`, `rest`, `surface`, `distance_to_pin_m`) and
`score`, `holed`, `picked_up`, `finished`, `ignored_swings`. Positions are `[x, z]` in metres.

Known gaps: no water, no penalties, no replay, no caddie.
