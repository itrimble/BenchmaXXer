# Sand Machine: evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates, in this order, and records the SHA-256 of exactly these bytes in the run receipt:

1. `benchmarks/sand-machine/task.md`
2. the environment profile of the sandbox image used (`environments/linux-sandbox.md` for the podman image)
3. `contract/output-contract.md`

Nothing in this folder is copied into the candidate's workspace. The luke-coding fixture is not used: the
"three fixed constructions" (hopper, leaky wall, mixed feed) are now data in task.md (`constructions.py` holds the
same data), and the cell rules, tick order and accounting identity are exact.

Two rule choices worth knowing: water keeps a per-particle direction (a naive "alternate by tick" rule makes water
oscillate one cell left and right forever; the reference's first draft did exactly that), and a filter passes
water straight down through one filter cell only.

## Hidden inputs (`inputs/`, regenerate with `make_inputs.py`, seconds)

| Input | What it exercises |
|---|---|
| `hopper`, `leaky-wall`, `mixed-feed` | the three published constructions with snapshots |
| `mixed-solved` | the mixed feed with a known working machine (filter staircase over walls, 17 actions): 200 sand in the bin, 0 water, 3000 ticks |
| `pump-lab` | a stacked pump lifting a reservoir onto a shelf; sand blocking the outlet |
| `tools` | tools mid-run: place on occupied cells, erase sand, water, walls, a bin; out-of-range and unknown tools (8 ignored) |
| `big` | 40 x 30 random grid with every cell type, two feeders, 600 ticks |

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Constructions exact | 35 | `score.py`: per input, final grid identical (half), counts/ignored/pumped (quarter), snapshots (quarter) |
| Own accounting balance | 10 | `score.py`: the candidate's own counts balance and `in_grid` matches its own grid, per input |
| Identical replay | 10 | `score.py`: `big` twice, byte-identical `result.json` |
| Sand-only machine | 10 | `score.py`: `solve`'s actions (at most 60) re-run on the reference for 3000 ticks put at least 100 sand and 0 water in the bin (8); its own `result.json` equals the reference (2) |
| Browser hook | 5 | `score.py`: `dist/index.html#bench=` on leaky-wall equals the reference |
| Tools, reset, pause, step, readability | 20 | blind review: tools are simple, reset/pause/step visibly exact, throughput, contamination and frame time shown, a person builds a working machine |
| Evidence | 10 | `bench/results.json` honest, `REPORT.md` clear; claims `score.py` could not reproduce cost these points |

Scripted share: 70 of 100. Blind preference between candidates is collected separately.

Run: `python3 score.py WORKSPACE --out score.json` on an x86_64 host with podman and the `bench-sandbox` image.
Candidate commands and headless Chromium run inside the image (`--network=none`, workspace copy the only
writable mount, each hidden input alone in a read-only `/inputs`). Without podman the scorer writes a zero score.
`--unsafe-local` and `--chromium` exist only for the mock self-tests.

## Self-test (2026-11-25, this Mac, `--unsafe-local`, Chrome headless)

- `good` mock (`bench/run.sh` calls `reference_sim.py`; `solve` returns the staircase): 70/70.
- `mutated` mock (water without direction memory, using the tick's `d` like sand): 50/70. `leaky-wall`,
  `pump-lab` and `big` diverge, the browser hook fails, and its `fixed-constructions` claim is flagged. Its sand-only
  machine still scores 10, because the staircase barely moves water sideways.
- Without podman and without `--unsafe-local`: zero score with the "podman not found" message.

Not verified: a real Node/browser candidate; the podman path (no podman on this Mac).

## Capture for video and posts

Recorded by the runner on the virtual display at 1920x1080 / 60 fps:

- the agent session with wall-clock and token counters;
- the first machine that actually works on the mixed feed (the candidate's `solve` actions replayed in the game,
  or a person building one), uncut;
- a failure in slow motion: the `mixed-feed` construction with no tools, single-stepped through the first
  contamination, then reset to tick 0;
- throughput (bin sand per 1000 ticks) and contamination from the scorer's reference re-run of `solve`;
  p95 frame time on `big` from the game's own readout, cross-checked with Chromium's tracing if available.

Label harness, model, quantisation, hardware and repeat number on every clip.
