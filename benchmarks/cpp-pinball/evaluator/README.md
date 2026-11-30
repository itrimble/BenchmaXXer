# C++ pinball: evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates, in this order, and records the SHA-256 of exactly these bytes in the run receipt:

1. `benchmarks/cpp-pinball/task.md`
2. the environment profile of the sandbox image used (`environments/linux-sandbox.md` for the podman image)
3. `contract/output-contract.md`

The workspace starts empty. Nothing in this folder is copied into it. The qix-swift/gameengine hint is dropped. The
undefined "fixture maximum speed" is now 720 cm/s with dt = 1/240 s (3 cm per step, more than the 2.5 cm ball
diameter), and the whole table (colliders, responses, step order, scoring, combo, serves, multiball) is in the task.

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Correctness of the checks | 60 | `score.py`: no tunnelling in 8 scenarios at 720 cm/s against rails, walls, corner, inlane and resting flippers (25), single bumper hit (5), multiball: three balls on three bumpers in one step and two balls on one bumper in one step (7), bumper rally within 10% of the reference and no repeated hit within 3 steps (8), ramp event, absence and re-entry (5), two flipper saves reach y ≥ 40 (5), every score recomputed from `events.csv` with the combo rule (5) |
| Reliability and repeatability | 20 | `score.py`: two seeded games run twice identically (5), `replay` of each `replay.json` byte-identical (10), build (2.5), CTest (2.5) |
| Clarity of the playable result | 10 | judged from the capture: flippers responsive, combo and its timer readable, balls left, game over |
| Evidence | 10 | `results.json`, `REPORT.md`, `perf.json` (step time, reported not scored); unreproduced claims cost these points |

Scripted share: 80 of 100. Subjective preference is recorded separately and not added.

Run: `python3 score.py WORKSPACE --out score.json` on an x86_64 host with podman and the bench-sandbox image
(`--image`). Commands run in the image with no network, `DISPLAY` unset, the workspace copy as the only writable
mount and each input alone in a read-only `/inputs`. Without podman: score 0, exit 2. `--unsafe-local` is for mocks.

Pinball is chaotic, so long trajectories are never compared with `reference.py`. Tunnelling is checked
geometrically on the candidate's own trajectory: no move between consecutive in-play rows may cross a collider
(segments trimmed 1.5 cm at the ends so rounding a rail tip is legal), the centre must stay inside the walls with
0.3 cm slack, the ball must not drain where the reference does not, and it must travel at least half the
reference's path (a frozen ball does not pass). Scenario outcomes were chosen to be robust: the reference gives the
same bumper/ramp/drain counts with substeps of 0.1, 0.5 and 1.0 cm (the rally gives 27 or 28 hits, hence 10%).

Self-test (2026-11-25, `mocks/selftest.sh`): the reference-backed mock scores 80/80 scripted; the mutated mock with
no substeps (one end-of-step overlap test) scores 55, fails all 8 tunnelling scenarios and its `no-tunnelling` claim
is reported as unreproduced. Ad-hoc mutations on the same day: scoring once per bumper per step (multiball
undercount) scored 77 and was flagged under `multiball-scoring`; an "event on every overlapping substep" bug did not
double count with this table, because the +150 kick clears the overlap within one substep, so double counting is
only caught when it actually shows up in counts or repeats. Without podman the scorer reports 0 and exits 2.

## Capture for video and posts

Recorded by the runner on the virtual display at 1920x1080 / 60 fps:

- the agent session with wall-clock and token counters;
- `bench/run.sh play` with scripted keys: a tight flipper save, a ramp and the combo climbing, multiball, game over,
  then F2 and `bench/run.sh replay` of that game side by side (score divergence must be 0);
- `perf.json` (mean and max physics step time) and the scorer's table.

Keep the raw take uncut. Label harness, model, quantisation, hardware and repeat number on every clip.

## Known one-shot risks

- The flipper model (surface velocity, angle within a step) leaves implementation room; the save check only asks for
  y ≥ 40 (the reference reaches the top wall).
- A candidate with its own PRNG gives different games from the reference; only self-consistency is scored there.
