# Ad in a minute: evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates, in this order, and records the SHA-256 of exactly these bytes in the run receipt:

1. `benchmarks/ad-in-a-minute/task.md`
2. the environment profile of the sandbox image (`environments/linux-sandbox.md`)
3. `contract/output-contract.md`

Before the run, generate the fixture once with `python3 make_fixture.py FIXTURE_DIR` (ffmpeg only; about 3 s),
freeze it, and copy it into the candidate workspace as `fixture/`. Record `FIXTURE_DIR/SHA256SUMS` in the receipt.
ffmpeg builds may not produce byte-identical files, so generate once and reuse the frozen copy for every run and
for scoring. Nothing else in this folder is copied into the workspace; `inputs/` stays hidden.

## How it is scored (100)

| Part | Points | How |
|---|---|---|
| Correctness | 60 | `score.py`, mean of the `default` and `alt` shot lists: duration within a frame (6), format (4), shots show the right source and in-point (12), cuts within one frame (8), soft captions (8), sidecar SRT (3), burned-in captions visible in their windows and absent elsewhere (5), audio present (2), voice onsets ±60 ms (5), music ducked by at least `duck_db` − 4 dB (4), fades (3) |
| Reliability | 20 | `score.py`: the 12 s `edge` list with awkward caption text (8), repeat render gives the same frames, captions and timeline (6), `build` and `test` exit 0 (2), clean decode of all three trailers (4) |
| Watchability | 10 | blind review: two trailers played back to back before showing render times; readability of captions, pacing, audio balance |
| Evidence | 10 | `bench/results.json` honest, `REPORT.md` clear; `unreproduced_claims` from the scorer cost these points |

Scripted share: 80 of 100. Subjective preference (which trailer a viewer would rather watch) is recorded separately
and never added to the score.

Run: `python3 score.py WORKSPACE --fixture FIXTURE_DIR --out score.json` on an x86_64 host with podman and the
sandbox image. Candidate commands and every ffmpeg/ffprobe measurement run inside the image (`benchlib.py`);
without podman the scorer refuses and scores 0. `--unsafe-local` is for mock self-tests only.

How the measurements work (`media.py`): every capture carries a 64x64 marker whose red channel identifies the clip
and whose green channel encodes source seconds (20 + 20 t), so the scorer reads clip and in-point from each frame on a
30 fps grid. Cuts must land within one frame; in-points within 0.25 s. Caption visibility is the share of dark
(luma < 40) and bright (luma > 215) pixels in the band y 560–700, which is flat mid-tone in every capture. Voice is a
1 kHz tone and the music sits below 500 Hz, so band-filtered RMS envelopes separate them.

## Self-test (2026-11-25, this Mac, ffmpeg 9.1 without drawtext, `--unsafe-local`)

- Mock that follows the spec (`mocks/ad-in-a-minute/good`, captions drawn as boxes because this ffmpeg has no
  drawtext): 80.0/80.
- Mock with captions 0.2 s late and shot 2 starting 0.4 s late in its source (`mocks/ad-in-a-minute/bad`): 56.2/80;
  its `beats` and `captions` pass claims are reported as unreproduced.
- Without podman and without `--unsafe-local`: refuses, 0 points.

Not yet verified: the run inside the real sandbox image (real drawtext, x86_64 x264), and that the image has a font.
Check `fc-match sans` in the image before the first run; the task tells the candidate to draw glyphs if none exists.

## Capture for video and posts

Recorded by the runner on the virtual display at 1920x1080 / 60 fps: the agent session with wall-clock and token
counters; the default trailer played full screen; the scorer's per-shot table; the two trailers of a comparison
played blind before their render times are shown. Save `trailer.mp4`, `timeline.json`, `metadata.json` and
`score.json`. Label harness, model, quantisation, hardware and repeat number on every clip.
