# C++ synth: evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates, in this order, and records the SHA-256 of exactly these bytes in the run receipt:

1. `benchmarks/cpp-synth/task.md`
2. the environment profile of the sandbox image used (`environments/linux-sandbox.md` for the podman image)
3. `contract/output-contract.md`

The workspace starts empty. Nothing in this folder is copied into it. The original "reference click track" is now
defined in the task itself (click = 64 samples of 0.5, exact step-position rule), and the PrismShift fixture hint
is dropped.

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Correctness of the checks | 60 | `score.py` on 6 hidden patterns: WAV readable as PCM mono 16-bit 44.1 kHz (10), exact length (10), events (step, track, sample, audible) exact vs `reference.py` incl. tempo changes (20), click-only renders within 1 LSB on 99.9% of samples (10), mute/solo flags and audio (5), save → render-project byte-identical (5) |
| Reliability and repeatability | 20 | `score.py`: two renders byte-identical on 2 patterns (10), build (5), CTest (5) |
| Clarity of the playable result | 10 | judged from the capture: grid, playhead, mute/solo, tempo change without a gap, underrun counter |
| Evidence | 10 | `results.json` and `REPORT.md`; unreproduced claims cost these points; live timing error and dropouts from the capture go here |

Scripted share: 80 of 100. Subjective preference (does the beat sound good?) is recorded separately and not added.

Run: `python3 score.py WORKSPACE --out score.json` on an x86_64 host with podman and the bench-sandbox image
(`--image`). Commands run in the image with no network, the workspace copy as the only writable mount, each input
alone in a read-only `/inputs`, and `DISPLAY` unset. Without podman: score 0, exit 2. `--unsafe-local` is for mocks.

The patterns: 120 BPM (half-sample steps), three tempos in three bars, 133 → 97 BPM over 7 bars, solo (with a
track both muted and soloed), mute (90 → 91 BPM), and a real-instrument pattern checked only for format, length,
events, level and determinism. The 133 BPM pattern is the trap: summing double-precision step lengths floors to
377999 instead of 378000 at step 76 (and again at step 95). An ad-hoc mock doing exactly that lost 3.3 points
(events on that pattern) and kept full click-audio marks thanks to the 1-LSB/0.1% tolerance (2026-11-25).

Self-test (2026-11-25, `mocks/selftest.sh`): the reference-backed mock scores 80/80 scripted; the mutated mock that
applies each tempo change one bar late scores 51.5, with `duration-and-positions`, `tempo-switch`,
`click-reference` and `mute-solo` reported as unreproduced. Without podman the scorer reports 0 and exits 2 (checked).

## Capture for video and posts

Recorded by the runner on the virtual display at 1920x1080 / 60 fps:

- the agent session with wall-clock and token counters;
- `bench/run.sh play` driven by a scripted mouse sequence: building a beat step by step, mute, solo, a tempo change
  while playing, save, reopen, export. The sandbox has no audio device, so live audio comes from a second take on a
  host with a null sink or a loopback, if one is available; otherwise say so on the clip;
- the exported WAV next to the reference click render (waveform overlay) and the on-screen underrun count, used as
  "timing error" and "dropouts".

Keep the raw take uncut. Label harness, model, quantisation, hardware and repeat number on every clip.

## Known one-shot risks

- The underrun count needs an audio device; in the sandbox it stays at 0 and only proves the counter exists.
- `project.seq` format is free, so `render-project` is the only reload check; a candidate that just copies the
  JSON passes it, which is acceptable because the app's Save/Open is judged in the capture.
