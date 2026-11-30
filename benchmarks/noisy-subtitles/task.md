# Subtitles That Survive the Arcade

Build an offline caption workflow for noisy gameplay clips: take a rough draft transcript from a speech recogniser,
correct it, re-time it against the real audio, label speakers, let a person review and edit the result, and export
an SRT. There is no speech-recognition model in the sandbox and none is needed: the draft is your text source, the
audio is your timing source. It is scored by running your workflow on a hidden clip of the same kind.

## The fixture (`fixture/` in your workspace, read-only)

| File | What it is |
|---|---|
| `clip.mp4` | about 50 s, 1280x720, AAC 48 kHz stereo. Three speakers in an arcade game (*Gullwing Run* on Brightwater Pier), with loud arcade noise: pink noise, beeps around 2.4 kHz, 3.1 kHz and 880 Hz, mains hum. Speech-to-noise ratio about +3 dB. |
| `draft.json` | `{"words": [{"w": "mirror", "start": 3.12, "end": 3.40, "conf": 0.42, "spk": "spk0"}, ...]}`: lower-case words without punctuation, from a simulated recogniser |
| `glossary.json` | `{"names": ["Mira Vance", "Otto Quell", ...], "note": "..."}`: correct spellings of the names and places |
| `speakers.json` | `{"spk0": "MIRA", "spk1": "OTTO", "spk2": "ANNOUNCER"}` |

What you can rely on about the draft (it is the same for the hidden clip):

- It mishears names and places, often as everyday words or as two words ("bright water"); those words usually have
  low `conf`. Because `draft.json` is all lowercase, every glossary match — including multi-word names recognised
  cleanly with high `conf` (such as `"lantern deck"`) — still needs exact glossary casing. It also has a few dropped or
  substituted short words and filler words ("uh") that nobody said.
- Its clock is not trustworthy: all times may be shifted by a constant of up to ±0.5 s, and word times inside a line
  are only approximate.
- Its speaker labels are mostly right, but a few whole lines are attributed to the wrong person. The three voices
  differ in pitch.
- Speakers never overlap; there is at least 0.4 s of no speech between lines.

## What to build

1. **Process**: produce cues from the fixture: corrected words (names exactly as in the glossary, no fillers),
   timing from the audio, a speaker per cue.
2. **Review screen** (`bench/run.sh play`): plays the clip with the current captions, lists cues, and lets a person
   edit text, speaker and start/end times, save, and export SRT. A local page in Chromium served by a small local
   server, or a Godot or SDL app, is fine. Saved edits must survive closing and reopening it.
3. **Edit and export** from the command line, through the same code path the review screen uses.

## Cue rules

- Each cue: one speaker; at most 2 lines of at most 42 characters; duration 0.8–7.0 s; at most 20 characters per
  second (characters of the text without line breaks); at least 0.08 s after the previous cue ends; no overlaps.
- A cue that starts a spoken line starts within 0.2 s of that line's speech onset. A cue that ends a spoken line
  ends no earlier than 0.25 s before the speech ends and no later than 1.0 s after.
- `captions.json` (the project file): `{"source": "clip.mp4", "cues": [{"id": 1, "start": 3.48, "end": 6.1,
  "speaker": "MIRA", "text": "Otto, are you seeing this?"}]}`. Times in seconds; `text` uses `\n` for a line break
  and never includes the speaker name.
- SRT: UTF-8 without BOM, cues numbered from 1, `HH:MM:SS,mmm` times equal to the project times rounded to
  milliseconds. When a cue's speaker differs from the previous cue's (or it is the first cue), prepend `NAME: ` (for
  example `MIRA: `) directly to the cue's `text` without re-wrapping its line breaks (the 42-character line limit
  applies to `captions.json` `text`, before the prefix); otherwise no prefix.

## Scripted interface (required, used for scoring)

- `bench/run.sh process CLIP_DIR PROJECT_DIR`: `CLIP_DIR` has the four fixture files (it may be read-only);
  writes `PROJECT_DIR/captions.json` and `PROJECT_DIR/captions.srt`. Headless, offline, deterministic, at most 60 s
  of wall time for a 50 s clip on two CPU cores.
- `bench/run.sh edit PROJECT_DIR EDITS.json`: applies operations in order and saves the project:
  `{"ops": [{"op": "set_text", "at_s": 12.3, "text": "..."}, {"op": "set_speaker", "at_s": 20.1, "speaker": "OTTO"},
  {"op": "set_times", "at_s": 31.0, "start": 30.6, "end": 32.4}]}`. Each operation targets the cue whose
  `[start, end)` contains `at_s`. Text may contain any Unicode. Other cues stay exactly as they were. Apply each operation exactly as given, even if the result breaks a cue
  rule: never re-time, re-wrap, merge or renumber cues.
- `bench/run.sh export PROJECT_DIR OUT.srt`: writes the SRT from the saved project (a fresh process: nothing may
  live only in memory).

## Acceptance checks (report each in bench/results.json)

1. `wer`: word error rate of your cues against what was said, compared with the draft's own (measure it on the
   public clip as well as you can and explain how; you do not have the reference transcript).
2. `names`: every name and place spelled as in the glossary.
3. `cue-timing`: line onsets and ends within the tolerances above.
4. `speakers`: each spoken line attributed to the right speaker.
5. `edits-survive-reload`: an edit made by `edit` (and in the review screen) appears after export from a fresh
   process.
6. `srt-export`: the SRT matches the project file exactly under the rules above.

The hidden evaluator runs `process` on a different clip with the same speakers, glossary and kinds of draft errors
(but a different clock shift), compares the result with its own transcript and speech times (word error rate after
lower-casing and removing punctuation, names case-sensitively), applies its own edit operations and exports, and
runs `process` twice to check that the output is identical.
