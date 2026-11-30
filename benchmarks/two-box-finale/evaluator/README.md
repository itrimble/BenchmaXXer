# Two workers vs. one: evaluator notes (never sent to the candidate)

## What changed from the original prompt

The original needed SSH to two Strix machines serving a model. One-shot and sandboxed, that becomes two local worker
processes pinned to separate cores, a fixed ffmpeg workload, and evaluator-driven interruptions. The "two boxes vs
one" comparison survives as single- vs two-worker makespan inside one container (`--cpus=4`). Real two-machine runs
and energy measurement are out of scope for the scored task; film them separately if wanted.

## What the candidate receives

The runner concatenates and hashes `benchmarks/two-box-finale/task.md`, the sandbox environment profile and
`contract/output-contract.md`. Generate the fixture once with `python3 make_fixture.py FIXTURE_DIR` (ffmpeg only,
about 6 s), freeze it, copy it into the workspace as `fixture/`, and record `SHA256SUMS`. `inputs/jobs_hidden.json`
(made with `make_fixture.py --jobs 2`, 10 posters, 8 transcodes, 6 caption jobs) never enters the workspace.

## How it is scored (100)

| Part | Points | How |
|---|---|---|
| Correctness | 60 | `score.py`: dual-mode artifacts valid (20), single-mode valid (8), artifact IDs stable across all runs and equal to the formula (8), no duplicates or leftovers in any run (6), worker-kill recovery (12: all valid 4, killed job retried and done once 4, clean 2, replacement worker 2), makespan (6: speed-up 1.1 → 0, 1.6 → full) |
| Reliability | 20 | `score.py`: runner kill and resume (10: valid 4, finished jobs not redone 4, done once 2), trace and manifest schema (4), re-run of a finished batch starts nothing (4), `build` and `test` exit 0 (2) |
| Queue view | 10 | review of `bench/run.sh play`: can a viewer follow both workers and the queue? |
| Evidence | 10 | `bench/results.json` honest, `REPORT.md` clear (CPU count, measured times); `unreproduced_claims` cost these points |

Scripted share: 80 of 100.

Run: `python3 score.py WORKSPACE --fixture FIXTURE_DIR --out score.json` (x86_64, podman, sandbox image; refuses
without podman). The worker kill uses `podman exec <container> kill -9 <pid from workers/w2.pid>`; the runner kill
is `podman kill` of the whole container. If the kill lands after the job finished, the scorer tries once more.
Validation runs ffmpeg/ffprobe in the image: PNG size, H.264/AAC/48 kHz/stereo, 854x480, duration within 0.05 s,
first frame (or poster) within mean absolute difference 12 of the source frame at 32x18 grey, and subtitle cues
(±0.05 s, exact text). A full scoring run is 4–6 batch runs of 24 jobs; budget about 5 minutes.

## Self-test (2026-11-25, this Mac, `--unsafe-local`, no CPU pinning on macOS)

- Mock following the spec (`mocks/two-box-finale/good`): 80.0/80, speed-up 1.84.
- Mock that writes straight into `artifacts/`, never retries and redoes everything on resume (`mocks/two-box-finale/bad`):
  55.8/80; the orphaned ffmpeg of the killed worker left a broken artifact, and its `stable-ids`, `no-duplicates`,
  `worker-interruption` and `resume` pass claims are reported as unreproduced.
- Without podman: refuses, 0 points.

Not verified: `podman exec kill` inside the real image, and makespans on the x86_64 scoring host (the 1.6 target
assumes at least two free cores; record `nproc` in the receipt).

## Capture for video and posts

Film `bench/run.sh play` draining the queue at 1920x1080 / 60 fps next to the agent session with wall-clock and
token counters, then the scorer's kill tests (`worker_kill`, `runner_kill` sections). Save `trace.jsonl`,
`manifest.json`, valid-output counts and both wall times. Energy: only if a wall-power meter is on the scoring
host; label it as measured or absent.
