# Reactive Arcade (prism-live-mix): evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates, in this order, and records the SHA-256 of exactly these bytes in the run receipt:

1. `benchmarks/prism-live-mix/task.md`
2. the environment profile of the sandbox image used (`environments/linux-sandbox.md` for the podman image)
3. `contract/output-contract.md`

Nothing in this folder is copied into the candidate's workspace. The PrismShift fixture is not used and its audio
is not cleared, so task.md requires all sound to be synthesised in code. The "reference schedule" the original
prompt named is now defined in task.md: beat grid with bar-quantised tempo changes, eighth-note cue snapping with
a priority merge, an energy model that switches the three layers per bar, immediate mutes, and calibrated tap
grading. `reference_sim.schedule()` implements it; `render()` is one valid synthesiser used only by the mock.

Robustness choices: events are compared as `t_ms - 0.5` so integer event times never sit exactly on a float grid
point; beats are defined by cumulative double addition; tap-grade boundary cases sit on beat 0, where they are
exact; WAVs are 22050 Hz mono so the stdlib scorer stays fast (a two-minute export is about 2.6 M samples per file).

## Hidden inputs (`inputs/`, regenerate with `make_inputs.py`, seconds)

| Input | What it exercises |
|---|---|
| `steady` | 120 bpm, 30 s: energy builds through all three layers, then decays in a quiet stretch |
| `tempo` | 100 -> 150 -> (90 replaced by 172 in the same bar) bpm, 40 s, calibration 20 ms |
| `mutes` | mute/unmute of every layer including cues, a duplicate mute, pulse muted to the end |
| `edges` | simultaneous events (priority merge), events on grid points, 60 and 180 bpm, a dropped cue past the end, tap grades on the 50/100 ms boundaries with calibration -15 ms |
| `challenge` | the two-minute round: 128 bpm, about 260 cues, three tempo changes, a lead mute, calibration 35 ms |

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Schedule: beats | 5 | `score.py`: every beat within 1 ms of `reference_sim.schedule()` |
| Schedule: cues | 10 | `score.py`: time (1 ms), type and merge count per cue |
| Schedule: bars, layers, mutes | 10 | `score.py`: bar time, energy, layers; halved if the mute intervals differ |
| Taps and calibration | 5 | `score.py`: beat, grade and offset per tap; halved if `tap_score` differs |
| WAV: cue onsets within 50 ms | 15 | `score.py`: onsets detected in `cues.wav` (first non-zero sample after 20 ms of digital silence that reaches 0.01 FS within 20 ms), matched one-to-one to unmuted reference cues; extra onsets count against |
| WAV: layers, silence, mutes | 10 | `score.py`: per bar and layer, inactive = exact zero from 260 ms after the bar line, muted = exact zero from 20 ms after the mute, active and unmuted = RMS >= 0.02 FS |
| WAV: mix follows stems | 5 | `score.py`: correlation of `mix.wav` with the sum of stems >= 0.9 |
| Determinism | 5 | `score.py`: `steady` exported twice, `schedule.json` and `mix.wav` byte-identical |
| Browser hook | 5 | `score.py`: `dist/index.html#bench=` schedule for `tempo` equals the reference |
| Board, mix, calibration, readability | 20 | blind review: the board reads as a puzzle, layers audibly follow play, cues are distinct, calibration panel works, the challenge is fun for two minutes |
| Evidence | 10 | `bench/results.json` honest, `REPORT.md` clear; claims `score.py` could not reproduce cost these points |

Scripted share: 70 of 100. Blind preference between candidates is collected separately.

Run: `python3 score.py WORKSPACE --out score.json` on an x86_64 host with podman and the `bench-sandbox` image.
Candidate commands and headless Chromium run inside the image (`--network=none`, workspace copy the only
writable mount, each hidden input alone in a read-only `/inputs`). Without podman the scorer writes a zero score.
`--unsafe-local` and `--chromium` exist only for the mock self-tests. A full scoring run takes about 6 s.

## Self-test (2026-11-25, this Mac, `--unsafe-local`, Chrome headless)

- `good` mock (`bench/run.sh` calls `reference_sim.py`, which synthesises and writes the WAVs): 70/70; every
  reference cue onset found, worst error 0.1 ms; mix correlation 1.000.
- `mutated` mock (tempo changes apply at the next beat instead of the next bar line): 50.5/70. `tempo`, `edges`
  and `challenge` lose beats, cues, bars and taps; 126 of 263 challenge onsets miss the 50 ms window; the browser
  hook fails; its `cue-onsets`, `tempo-transition` and `calibration` claims are flagged.
- Without podman and without `--unsafe-local`: zero score with the "podman not found" message.

Not verified: a real Node/browser candidate (in particular one whose synthesiser has long reverb tails or
denormal noise instead of exact silence; the silence rules are written in task.md so such a candidate knows to
gate its tails), and the podman path (no podman on this Mac).

## Capture for video and posts

Recorded by the runner on the virtual display at 1920x1080 / 60 fps:

- the agent session with wall-clock and token counters;
- gameplay of the two-minute challenge with system audio, uncut;
- the `challenge` export: four stems and the mix as separate tracks, laid under the same gameplay footage; then
  the same footage with each candidate's mix swapped in (A/B), for the separate blind preference vote;
- the calibration panel moved from 0 to 35 ms and the tap grades changing.

Label harness, model, quantisation, hardware and repeat number on every clip.
