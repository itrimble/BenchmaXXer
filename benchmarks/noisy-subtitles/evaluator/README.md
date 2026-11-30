# Subtitles that survive the arcade: evaluator notes (never sent to the candidate)

## Design decision: no ASR model in the task

The sandbox has no speech-recognition model. Shipping whisper.cpp source plus a ggml model would turn the task into
"compile whisper.cpp and call it", would make the score depend on that model rather than on the agent, and adds
75–150 MB to every fixture. Instead the candidate gets a simulated draft transcript with realistic, seeded faults
(misheard names with low confidence, dropped and substituted short words, fillers, a constant clock shift, two
wrong speaker lines) and must build the workflow around it: correct the text with the glossary, re-time from the
audio, fix speakers, review, edit, export. That is one-shot, the same work for frontier and local models, and the
scorer can grade it exactly. What is not tested: recognising words from audio.

## Fixtures: two stages, the first on a host

1. `make_speech.py LINES_DIR` on a host with Kokoro (`kokoro` Python package and a cached model; voices in
   `script.json`: MIRA af_heart, OTTO am_michael, ANNOUNCER bm_george). Run 28 Nov on strix2 (CPU, fleet-ai venv,
   Kokoro 0.9.4, local weights; hashes in `speech.json`). The package version and model hash go in the run receipt
   through the fixture lock. `--stub` makes speech-shaped tones for self-tests
   only; never ship stub fixtures to a candidate.
2. `make_fixture.py LINES_DIR OUT_DIR` (stdlib + ffmpeg, about 7 s): places the lines with seeded 0.5–1.4 s gaps,
   mixes pink noise, beeps and hum at +3 dB speech-to-noise, renders `clip.mp4`, writes the draft and `truth.json`.

Both clips' text, speakers, shifts and flipped lines are in `script.json` (original dialogue). Copy
`OUT_DIR/public/candidate/` into the workspace as `fixture/`. `OUT_DIR/hidden/` and every `truth.json` stay with
the evaluator. Freeze OUT_DIR after generation; record SHA-256 of both `clip.mp4` files (also in `truth.json`).

## What the candidate receives

`task.md`, the sandbox environment profile and `contract/output-contract.md`, concatenated and hashed, plus
`fixture/`.

## How it is scored (100)

| Part | Points | How |
|---|---|---|
| Correctness | 60 | `score.py` on the hidden clip: WER improvement (15: 0 at the draft's WER, full at the WER of the draft with only the names fixed, minus 1 point), names case-sensitive (8), line onset/end timing (12), speakers (6), cue rules (6), edits via `edit` then `export` in a fresh process (13: text 4, speaker and prefix 3, times 3, other cues untouched 3) |
| Reliability | 20 | `score.py`: `process` twice gives identical cues (6), public clip processed with at least half the lines timed (4), SRT equals project for both clips (4), processing ≤ 60 s (4; ≤ 180 s half), `build`/`test` exit 0 (2) |
| Review screen | 10 | manual: play the original clip, then reveal both candidates' caption tracks; can a person find, fix and export a cue? |
| Evidence | 10 | `bench/results.json`, `REPORT.md`; `unreproduced_claims` cost these points |

Scripted share: 80 of 100.

Run: `python3 score.py WORKSPACE --fixture-root OUT_DIR --out score.json` (x86_64, podman, sandbox image; refuses
without podman; `--unsafe-local` only for mocks). The hidden clip directory is staged alone and read-only.

## Self-test (2026-11-25, this Mac, stub speech, `--unsafe-local`)

Stub fixture: draft WER 15.5 % (public) and 15.7 % (hidden); names-only fix leaves 3.9 % and 4.9 %.

- Mock that fixes low-confidence words by fuzzy match against the glossary, estimates the clock shift from an
  energy detector and snaps to speech onsets, keeps the draft's speakers (`mocks/noisy-subtitles/good`): 76.0/80
  (names 5/8 because it leaves "lantern deck" lower-case, speakers 5/6 because it keeps the two wrong lines; its
  `names` and `speakers` pass claims are reported as unreproduced, which is correct).
- Mock without name fixing, shift estimation or edit persistence (`.../bad`): 42.0/80.
- Without podman: refuses, 0 points.

## Real fixture (2026-11-28)

`make_speech.py` on strix2: 24 lines on CPU from `~/models/extras/kokoro-82m`. The model and all three voices match
the SHA-256s Hugging Face publishes for hexgrad/Kokoro-82M at f3ff3571 (am_michael and bm_george fetched at that
revision that day). `make_fixture.py` on the Mac: public 45.4 s, hidden 44.9 s; draft WER 15.5 % / 15.7 %, names-only
fix 3.9 % / 4.9 %. Frozen in `~/bench-data/fixtures/noisy-subtitles/` (read-only), locked by
`../fixture.lock.json` (tree `fc0a2e86`); the runner copies only `public/candidate` into `work/fixture`.

- Intelligibility through the +3 dB noise, checked by machine rather than by ear: Whisper tiny.en on the noisy public
  clip has 21.4 % WER over 103 words, and its misses are the invented names (Gullwing, Mira Brightwater) the glossary
  is for. Still worth one listen.
- Scorer on the real fixture, `--unsafe-local`: good mock 74.0/80 (76.0 on stub speech; one hidden cue ends 0.36 s
  early under its energy detector), bad mock 41.0/80 (42.0). The separation holds.

Untested: a full run inside the sandbox image.

## Capture for video and posts

Play the original clip with sound, then the same clip with each candidate's captions burned in by the runner
(`ffmpeg -vf subtitles=`), side by side if comparing. Save both SRT files, the scorer's per-line timing errors and
the measured `process` time. Film the review screen while an edit is made, saved, the app reopened and exported.
