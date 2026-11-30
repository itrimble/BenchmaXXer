# Tombstone Run: evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates, in this order, and records the SHA-256 of exactly these bytes in the run receipt:

1. `benchmarks/tombstone-run/task.md`
2. the environment profile of the sandbox image used (`environments/linux-sandbox.md` for the podman image)
3. `contract/output-contract.md`

Nothing in this folder is copied into the candidate's workspace. The yolkSouls fixture is not used. "Five minutes"
is now a feel target only; what is scored is the seeded course, the tick model, the tombstone rules (merge radius
12, cap 32, eviction order), the best-route rule and the save round-trip, all written into task.md.

## Hidden inputs (`inputs/`, regenerate with `make_inputs.py`, about 6 minutes)

| Input | What it exercises |
|---|---|
| `course-seeds.json` | 7 seeds including 0 (PRNG fallback state) and 4294967295 |
| `session-mixed` | seed 7, autopilot attempts with deliberate failures, 2 finishes, a final attempt that holds J (jumps once) and runs out of inputs |
| `session-seed-zero` | seed 0, 4 attempts, 1 finish (also the browser-hook request) |
| `session-hundred` | seed 2026, 100 attempts: 93 follow a finishing route to a random tick then mash keys, 46 distinct tombstones before the cap, so eviction runs; 7 finishes with different times (R/L speed) |
| `session-restart-a` + `-b` | seed 99: b runs on a's save, so numbering, merges and best route must survive a process restart |

The autopilot searches per obstacle for a jump/duck timing that clears it on the reference model and, with a
set probability, picks a failing one, so deaths happen at real, varied positions.

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Course from seed | 10 | `score.py`: `course` exact on 7 seeds |
| Attempt outcomes | 15 | `score.py`: per session, fraction of attempts identical to `reference_sim.py` (outcome, tick, x, y, cause) |
| Tombstones and best route | 10 | `score.py`: per session, markers list, best and total exact |
| Survive restart | 10 | `score.py`: restart-b on restart-a's save equals the reference continuation exactly |
| Bounded after 100 | 5 | `score.py`: hundred's markers exact (5), or merely at most 32 (2) |
| Ghost, zero drift | 10 | `score.py`: `ghost` on mixed's save: result exact (5), `ghost.csv` identical row for row (5) |
| Determinism | 5 | `score.py`: mixed twice from fresh saves, byte-identical `result.json` |
| Browser hook | 5 | `score.py`: `dist/index.html#bench=` on seed-zero at 1280x720 equals the reference |
| Tombstones, retry, ghost, feel | 20 | blind review of the capture: tombstones readable with counts, retry instant, ghost race legible, a person finishes a seed |
| Evidence | 10 | `bench/results.json` honest, `REPORT.md` clear; claims `score.py` could not reproduce cost these points |

Scripted share: 70 of 100. Blind preference between candidates is collected separately.

Run: `python3 score.py WORKSPACE --out score.json` on an x86_64 host with podman and the `bench-sandbox` image.
Candidate commands and headless Chromium run inside the image (`--network=none`, workspace copy the only
writable mount, each hidden input alone in a read-only `/inputs`; save files live in the workspace copy). Without
podman the scorer writes a zero score. `--unsafe-local` and `--chromium` exist only for the mock self-tests.

## Self-test (2026-11-25, this Mac, `--unsafe-local`, Chrome headless)

- `good` mock (`bench/run.sh` calls `reference_sim.py`): 70/70, every check exact.
- `mutated` mock (a runner inside a pit "lands" when it reaches the far wall: the `y0 >= 0` landing guard
  removed, which was a real bug in the reference's first draft): 64.5/70. Only one of the 100 attempts in
  `hundred` diverges, so the tombstone list and the bounded check fail, and its `markers-real` and
  `markers-bounded` pass claims are reported as unreproduced. Attempt outcomes round to 15.0 from 14.96.
- Without podman and without `--unsafe-local`: zero score with the "podman not found" message.

Not verified: a real Node/browser candidate; the podman path (no podman on this Mac).

## Capture for video and posts

Recorded by the runner on the virtual display at 1920x1080 / 60 fps:

- the agent session with wall-clock and token counters;
- attempt one on a fresh seed, uncut, then the winning run with every tombstone and the best-route ghost overlaid;
- a `play` session restarted mid-way (close and reopen) to show tombstones surviving;
- retry latency: frames from the retry key press to the new attempt's first frame (from the screen recording at
  60 fps), and replay drift: the scorer's ghost check (0 px when exact);
- the scorer's table.

Label harness, model, quantisation, hardware and repeat number on every clip.
