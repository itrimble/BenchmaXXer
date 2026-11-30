# Clockwork Rescue: evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates, in this order, and records the SHA-256 of exactly these bytes in the run receipt:

1. `benchmarks/clockwork-rescue/task.md`
2. the environment profile of the sandbox image used (`environments/linux-sandbox.md` for the podman image)
3. `contract/output-contract.md`

Nothing in this folder is copied into the candidate's workspace. The old fixture (sprout-clockwork-orchard) is not
used: the one-shot task is an empty-workspace browser build whose level and tick model are written into task.md.

## Hidden inputs (`inputs/`, regenerate with `make_inputs.py`)

| Input | What it exercises |
|---|---|
| `clean` | scripted pilot: pit jump, ledge, waits for the companion's `go`, rides, climbs, rescues (1015 ticks) |
| `fail-recover` | jumps on `wait` into the spikes, respawns at K1, completes; dies again after K2, respawns, rescues |
| `restart` | X after K1, then X held for 5 ticks (counts once), completes |
| `fuzz-a`, `fuzz-b` | seeded random key runs on the built-in level (1500 / 2400 ticks) |
| `ladder-lab` | custom level: ladders, jump off a ladder, spikes, a checkpoint (fuzz) |
| `platform-lab` | custom level: a static platform (no stop), two moving ones, carry, head bonk, rescue |
| `open-lab` | custom level with no border: solid outside columns, `fall` death out of the bottom |

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Tick fidelity | 30 | `score.py`: per input, fraction of trace rows identical to `reference_sim.py` up to the first divergence |
| Summary and events | 20 | `score.py`: per input, summary fields exact (half) and event list exact (half) |
| Determinism | 10 | `score.py`: `clean` replayed twice, `result.json` and `trace.csv` byte-identical |
| Browser hook at two sizes | 10 | `score.py`: `dist/index.html#bench=` on `fail-recover` at 1280x720 and 700x500, both equal to the reference |
| Scene, companion, rescue, resize | 20 | blind review of the capture: readable signal, moving floor and climb clear, payoff, survives a resize, a first-time player finishes without coaching |
| Evidence | 10 | `bench/results.json` honest, `REPORT.md` clear; claims `score.py` could not reproduce cost these points |

Scripted share: 70 of 100. Blind preference between candidates is collected separately and never mixed into these points.

Run: `python3 score.py WORKSPACE --out score.json` on an x86_64 host with podman and the `bench-sandbox` image.
Candidate commands and the headless Chromium run inside the image (`--network=none`, workspace copy the only
writable mount, each hidden input alone in a read-only `/inputs`). Without podman the scorer writes a zero score
and stops. `--unsafe-local` (and `--chromium BIN`) exist only for the mock self-tests.

## Self-test (2026-11-25, this Mac, `--unsafe-local`, Chrome headless for the browser hook)

Mocks in `oneshot/browser/mocks/clockwork-rescue/` (their `bench/run.sh` calls `reference_sim.py`; their
`dist/index.html` embeds precomputed results, see `mocks/_kit/kit.py`):

- `good`: 70/70 scripted, every input exact, no unreproduced claims.
- `mutated` (X restarts every tick it is held, no edge detection): 50.7/70; `fuzz-a`, `fuzz-b`, `ladder-lab` and
  `restart` diverge, and its `checkpoint-restart` pass claim is reported as unreproduced.
- Without podman and without `--unsafe-local`: zero score with the "podman not found" message.

Not verified: a real Node/browser candidate, and the podman path itself (no podman on this Mac).

## Capture for video and posts

Recorded by the runner on the virtual display at 1920x1080 / 60 fps:

- the agent session with wall-clock and token counters;
- the first blind attempt: `bench/run.sh play` with a person (or the scripted keyboard driver) who has not seen the
  level, uncut, including every death and retry; then the final rescue;
- one window resize mid-run (1920x1080 to 1280x720 and back);
- the `clean` replay rendered by the game if it offers a replay viewer;
- completion time, deaths, restarts (from the play session) and the scorer's table.

Label harness, model, quantisation, hardware and repeat number on every clip.
