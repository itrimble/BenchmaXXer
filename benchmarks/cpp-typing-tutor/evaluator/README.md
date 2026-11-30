# C++ typing tutor: evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates, in this order, and records the SHA-256 of exactly these bytes in the run receipt:

1. `benchmarks/cpp-typing-tutor/task.md`
2. the environment profile of the sandbox image used (`environments/linux-sandbox.md` for the podman image)
3. `contract/output-contract.md`

The workspace starts empty. Nothing in this folder is copied into it. The original prompt's fixture hint
(NotepadClone2, local C++ projects) is dropped: the task is self-contained.

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Correctness of the checks | 60 | `score.py`: stroke metrics on 6 hidden sessions vs `reference.py` (30: counts exact, accuracy/WPM within 0.011), heatmap dict exact (10), persistence chain of 5 sessions in one store, each a new process (10), ghost rows vs the stored best (10) |
| Reliability and repeatability | 20 | `score.py`: byte-identical `result.json`/`ghost.csv` from two copies of the same store and from a repeated session (10), `bench/run.sh build` (5), `bench/run.sh test` / CTest (5) |
| Clarity of the playable result | 10 | judged from the capture: text states readable, live WPM and timer, ghost visible, heatmap legible |
| Evidence | 10 | `bench/results.json` honest and complete, `bench/REPORT.md` documents keys and glyph limits; claims `score.py` lists under `unreproduced_claims` cost these points |

Scripted share: 80 of 100. Subjective preference (would you use it?) is recorded separately and not added.

Run: `python3 score.py WORKSPACE --out score.json` on an x86_64 host with podman and the
`localhost/bench-sandbox:2026-11-25` image (`--image` to change). Every candidate command runs in that image with
`--network=none`, the workspace copy as the only writable mount and each hidden input copied alone into a read-only
`/inputs`; session commands run with `DISPLAY` unset. Without podman the scorer exits 2 with score 0. `--unsafe-local`
runs commands directly and is for the mock self-tests only. `sandbox.py` is shared with the other C++ benchmarks.

Inputs come from `tools/make_inputs.py` (seeded). They cover: a clean race, accented text with corrected and
uncorrected errors, a timeout with 223 late events, a race whose events stop at 25 s (times out at 60 s by rule),
a practice session with ENTER, unknown keys and backspace at position 0, emoji and German text, and a chain
A (first best) → B (slower) → practice (faster, must not count) → C (new best) → D (unfinished, ghost from C).

`reference.py` makes one choice the task leaves open: the store is a JSON file. Rounding uses Python's `round`
(banker's rounding); the 0.011 tolerance covers round-half-away implementations.

Self-test (2026-11-25, `mocks/selftest.sh`): the mock whose `bench/run.sh` calls `reference.py` scores 80/80 scripted
points; the mutated mock that counts mistakes under the typed character instead of the target scores 71.7 and its
`heatmap` pass claim is reported as unreproduced. Without podman the scorer reports 0 and exits 2 (checked).

## Capture for video and posts

Recorded by the runner, not the candidate, on the virtual display at 1920x1080 / 60 fps:

- the agent session (terminal or transcript replay), with wall-clock and token counters;
- `bench/run.sh play` driven by a scripted keyboard sequence: a live race, an obvious error and its correction with
  backspace, the heatmap, then a second race finishing against the ghost;
- the scorer's table plus the replay log, formula and scores it compared (from `score.json`) and the build receipt.

Keep the raw take uncut. Label harness, model, quantisation, hardware and repeat number on every clip.

## Known one-shot risks

- The play window's font may lack emoji; the task allows a visible placeholder if REPORT.md says so.
- Ghost rows depend on processed events only; a candidate that stores raw events (including ignored keys) still
  matches, one that stores wall-clock times does not, and that is intended.
