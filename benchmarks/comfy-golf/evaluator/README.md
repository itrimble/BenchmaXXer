# Comfy Golf: evaluator notes (never sent to the candidate)

## What the candidate receives

- Prompt bytes: `benchmarks/comfy-golf/task.md` + `environments/linux-sandbox.md` + `contract/output-contract.md`
  (record the SHA-256 of the concatenation).
- Workspace: a copy of `benchmarks/comfy-golf/fixture/` (the starter, about 410 lines of original code), and
  nothing from this folder.

## Why it changed

The original prompt extended a private snapshot (`golfprompt/minimax`, Three.js/TypeScript/vitest, 154
uncommitted files) that no model has seen and the offline sandbox cannot build (no Three.js, no tsc, no vitest).
It is replaced by an original starter small enough to read in one sitting: plain JS modules, `node --test`, a
Canvas 2D view. The starter keeps the original's features the prompt protects (three-click and TrueSwing, course
selection, scorecard, build/test suite) and uses godot-golf's shot model, so both benchmarks share physics.
`selftest.py` checks `golf_model.py` against `../../godot-golf/evaluator/reference_sim.py` (420/420 shots
identical) and against the starter's own JavaScript (3/3 meadow rounds identical). Run it with
`python3 -B selftest.py <godot-golf evaluator dir>`; `-B` matters because it imports a file from another
benchmark folder.

Design note found while building: a dry-and-windy preset of 9 m/s towards 60° with roll_decel 2.5 left the island
unholdable from the tee at any power or aim. The preset is now 8 m/s towards 120°, roll_decel 3.0, bounce 0.45/0.3:
from the tee only shots aimed left stay dry, so the caddie (which searches power and accuracy) earns its keep.

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Correctness | 60 | `score.py`: own tests pass (3), original starter tests restored over the copy still pass (2), meadow regression through both swing modes (15), island hole on 7 inputs (20), `dry_windy` on 2 inputs (8), caddie on 6 lies incl. a no-dry-outcome case (7), the two fixtures agree with the reference (5) |
| Reliability and repeatability | 20 | `score.py`: build (4), byte-identical rerun (6), `replay` identical to `round` (6), crosswind drift sign (4) |
| Clarity of the playable result | 10 | blind review: island readable, wind shown, caddie visible, both swings, replay camera, scorecard |
| Evidence | 10 | `bench/results.json` and `REPORT.md`; each claim in `unreproduced_claims` costs 2 |

Rounds score as physics fraction (fields within 1.5% or 0.5 m) × 1.0 when every discrete rule matches, × 0.5
otherwise. A caddie answer gets half for a dry stroke within 0.5 m of the grid optimum and the other half if its
`expected_distance_m` agrees. Report subjective preference separately.

Run on an x86_64 host with the sandbox image: `python3 -B score.py WORKSPACE --out score.json`. Candidate code runs
only through `tools/evalkit/sandbox.py` (podman, `--network=none`, workspace copy the only writable mount, each hidden
input alone in a read-only `/inputs`, outputs read without following symlinks). No podman or image: the scorer
refuses and reports 0. `--unsafe-local` is for the mock self-tests only. Regenerate inputs with `build_inputs.py`.
The scorer takes about 20 s locally, mostly the reference caddie grid search (2121 shots per lie).

## Self-test (2026-11-25, macOS host, `--unsafe-local`, Python 3.15.2, Node 26.13.1)

| Mock | Scripted (of 80) | Notes |
|---|---|---|
| `mocks/comfy-golf/good` (starter + extension in JS, from task.md) | **80** | all rounds, caddie (incl. null case), fixtures, determinism, replay |
| `mocks/comfy-golf/mutated` (ignores the drop after water; three-click centre moved to 0.35 s; tests loosened) | **60.4** | meadow 8.88/15, island 11.52/20, own and starter tests 0; `existing-suite`, `swing-modes`, `water-drop`, `finish-hole` pass claims flagged |
| either mock without `--unsafe-local` (no podman on this Mac) | 0 | fail-closed |

Not verified: the starter's browser view was syntax-checked (`node --check`) but not opened in Chromium; the
podman path; Node 26 inside the real sandbox image.

## Capture for video and posts

Runner-recorded at 1920x1080 / 60 fps: both swing modes on the island, the tracer, a wet miss and the drop, the
replay camera, the caddie in `dry_windy` aiming left, the final scorecard. Record strokes, carry, lateral drift
and p95 frame time on a fixed scripted route.
