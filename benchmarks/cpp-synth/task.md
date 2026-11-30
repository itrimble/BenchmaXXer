# C++ Synth: Make the Beat Survive

Build a four-track step sequencer in **C++20 with CMake**, starting from an empty workspace: a native window with
a step grid, tempo changes, mute and solo, original generated sounds, and offline WAV export. It is scored by
rendering hidden patterns through a headless command, so the timing and the click instrument below are the
specification: follow them exactly.

## Pattern format

```json
{"bpm": 120, "bars": 2, "tempo_changes": [{"bar": 1, "bpm": 140}],
 "tracks": [{"name": "kick", "instrument": "kick", "volume": 0.9, "mute": false, "solo": false,
             "steps": "x...x...x...x..."}, ... exactly four tracks ...]}
```

- `bpm` and every tempo value are integers 40–300. `bars` is 1–16. Bars are numbered from 0; a tempo change
  applies from the start of its bar until the next change.
- A bar has 16 steps (sixteenth notes). `steps` has 16 characters (repeated every bar) or 16 × bars characters;
  `x` is a hit, `.` is a rest. Global step n counts from 0 at the start of the song.
- `instrument` is one of `kick`, `snare`, `hat`, `bass`, `click`. `volume` is 0–1.

## Timing (exact)

One step at tempo b lasts 661500 / b samples (44100 Hz × 60 s / 4 steps per beat). The start sample of step n is
**floor(661500 × Σ 1/bᵢ)** over the steps i < n, where bᵢ is the tempo of step i's bar. Compute it with exact
integer or rational arithmetic, not by adding up floating-point durations (at 133 BPM a step lasts 94500/19
samples; summed doubles drift and land one sample short at some steps where the exact start is whole). The song length is the start sample of step
16 × bars. Sounds still ringing at the end are cut off.

## Mixing (exact for clicks)

- Audible tracks: if any track has `solo`, exactly the solo tracks are audible (solo overrides mute); otherwise
  every track without `mute` is.
- Each hit of an audible track starts its instrument's sound at the hit's start sample, multiplied by the track
  volume. A new hit on the same track cuts that track's previous sound. All tracks are summed.
- `click` is exactly 64 samples of value 0.5, then silence. The other four are your own synthesized sounds (no
  samples or recordings), at most 1 s long, with a peak of at most 1.0 before the volume is applied (and non-silent:
  rendered multi-instrument patterns must exceed peak 1000 LSB / ~−30 dBFS).
- The output is clamped to [−1, 1] and converted to 16-bit with round(x × 32767), rounding halves away from zero.
- Export format: RIFF WAVE, PCM (format tag 1), mono, 16-bit, 44100 Hz, with exactly song-length samples (writing a
  44-byte PCM WAV header directly or quantizing to `int16_t` avoids float scaling/dither drift).

## Scripted interface (required, used for scoring)

All of these run without a window or an audio device:

- `bench/run.sh render IN.json OUT_DIR` writes `OUT_DIR/song.wav` and `OUT_DIR/events.json`.
- `bench/run.sh save IN.json OUT_DIR` loads the pattern and writes it in your app's own project format as
  `OUT_DIR/project.seq` (format is yours; it is the file the app's Save and Open use). `project.seq` must preserve
  `bpm`, `bars`, `tempo_changes`, every track's `instrument` (including `click`), `volume`, `mute`, `solo`, and full
  `steps` length (`16` or `16 × bars`; never truncate to a 4 × 16 UI grid).
- `bench/run.sh render-project PROJECT.seq OUT_DIR` opens a saved project and renders it like `render`.

`events.json`: `{"sample_rate": 44100, "length_samples": 176400, "events": [{"step": 0, "track": 0, "sample": 0,
"audible": true}, ...]}` with one entry per `x` of every track, muted or not, sorted by step and then track
(`track` is the track's 0-based index in the pattern, not its name).

Rendering the same pattern twice, or a saved and reopened project, must give byte-identical WAV files.

## The app

`bench/run.sh play` opens the sequencer (SDL2, SDL3, raylib or GLFW; audio through SDL or OpenAL). It shows the
4 × 16 grid with a moving playhead, lets a mouse toggle steps and set each track's volume, mute and solo, changes
tempo while playing without a gap or a jump in the beat, and saves, opens and exports. If no audio device exists
(the sandbox has none), it keeps running silently and says so on screen. While playing, it counts audio buffer
underruns and shows the count. Start it with an original demo pattern loaded.

`bench/run.sh test` builds in a clean directory and runs your CTest suite: step positions with and without tempo
changes, song length, mute and solo, the click waveform, WAV header fields, and save/open round trips.

## Acceptance checks (report each in bench/results.json)

1. `wav-valid`: every export is a readable PCM mono 16-bit 44100 Hz WAV.
2. `duration-and-positions`: song length and every event's start sample follow the timing rule.
3. `tempo-switch`: a tempo change at a bar start moves the following steps exactly as specified.
4. `click-reference`: a pattern made only of clicks renders sample-for-sample as the mixing rules define.
5. `mute-solo`: audible flags and audio follow the mute and solo rules.
6. `reload`: `save` then `render-project` gives a WAV byte-identical to `render`.
7. `determinism`: rendering twice gives identical bytes.
8. `ctest`: `bench/run.sh test` passes from a clean build.
9. `playable`: `bench/run.sh play` opens the sequencer and a beat can be built with the mouse.

The hidden evaluator renders its own patterns and compares them with a reference implementation of these rules:
events and length exactly, click-only audio within 1 LSB per sample, other instruments only for format, length,
level and determinism.
