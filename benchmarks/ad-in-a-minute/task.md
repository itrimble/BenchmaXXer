# From Asset Folder to Watchable Trailer

Build a small, reproducible trailer renderer: it reads a shot list and an asset folder and exports a 15-second,
720p trailer with captions, voice and music, frame-accurately. It is scored by running your renderer on hidden shot
lists that use the same assets, so it must follow the shot-list format below rather than hard-code the default plan.
Any tools in the sandbox are fine (ffmpeg, Python, Node, Blender); there is no Remotion.

## The assets (`fixture/` in your workspace, read-only)

| File | What it is |
|---|---|
| `capture_a.mp4`, `capture_b.mp4`, `capture_c.mp4` | 10.0 s each, 1280x720, 30 fps, no audio: stand-in gameplay for an original game, *Lamplight Harbor* |
| `logo.png` | 512x512 RGBA game logo |
| `vo_1.wav`, `vo_2.wav`, `vo_3.wav` | voice lines (synthetic stand-ins), mono 48 kHz, 1.6 s, 2.0 s and 1.4 s long |
| `music.wav` | 20 s stereo 48 kHz music bed |
| `shotlist.json` | the default plan (below) |

Do not change or re-time the media itself; use it as given.

## Shot-list format

```json
{"title": "Lamplight Harbor", "fps": 30, "width": 1280, "height": 720, "duration_s": 15.0,
 "shots": [{"id": "s1", "start_s": 0.0, "end_s": 3.0, "source": "capture_a.mp4", "in_s": 2.0},
           {"id": "s5", "start_s": 11.5, "end_s": 15.0, "card": "logo", "background": "#141414", "logo_height_px": 360}],
 "captions": [{"start_s": 0.5, "end_s": 2.8, "text": "A lighthouse keeper. One last storm."}],
 "voice": [{"file": "vo_1.wav", "at_s": 0.6}],
 "music": {"file": "music.wav", "in_s": 0.0, "fade_in_s": 0.5, "fade_out_s": 1.0, "duck_db": -8}}
```

All times are seconds on the trailer timeline; shots tile `[0, duration_s)` with no gaps. Times are multiples of
0.1 s. `in_s + (end_s - start_s)` never exceeds the source length. Captions are UTF-8 and may contain any
punctuation (apostrophes, quotes, colons, backslashes, `%`, accented letters, `…`).
ffmpeg's `drawtext` and fonts are installed (e.g. `/usr/share/fonts/TTF/DejaVuSans.ttf`); give it each caption
through `textfile=` with `expansion=none` (so `%` stays literal) rather than inline `text=`, which needs escaping
for every one of those characters.

## Rules

- **Frames.** Output frame *i* is shown at *i*/30 s. A shot covers frames `round(start_s*30)` to `round(end_s*30) - 1`.
  A gameplay shot shows its source from `in_s` onward at normal speed, unscaled and uncropped. Hard cuts only.
- **Logo card.** The whole frame is `background`; the logo is scaled to `logo_height_px` tall, keeping its aspect
  ratio, centred in the frame.
- **Burned-in captions.** White text, at least 32 px tall, on a black box (opacity at least 0.9; opaque is safest) behind the text,
  centred horizontally. The box and text stay inside the band y = 560 to 700 and x = 40 to 1240 (wrap to two lines if
  needed). A caption is visible exactly on the frames whose time is in `[start_s, end_s)`. Do not draw anything on
  gameplay frames outside that caption band (nothing in y >= 540 besides the caption, and no watermarks/HUDs in the
  corners or centre).
- **Soft captions.** The same captions as a `mov_text` subtitle stream (language `eng`) in the MP4 and as a sidecar
  `captions.srt`, with the same text and times (millisecond precision).
- **Voice.** Each line starts at `at_s` and plays at its original level (0 dB), unedited, in both channels.
- **Music.** Starts at `in_s` of `music.wav` and plays at 0 dB, except: a linear fade-in over `fade_in_s` from the
  start, a linear fade-out over the last `fade_out_s`, and while any voice line plays it is lowered by `duck_db`
  (ramps of at most 0.25 s, finished by the line's start and released after its end). Mix by summing; no
  normalisation or limiting (with ffmpeg `amix`, pass `normalize=0`).
- **Export.** `trailer.mp4`: H.264, yuv420p, 1280x720, constant 30 fps (`-r 30 -fps_mode cfr`, exact `30/1` average
  frame rate), AAC 48 kHz stereo, plus the subtitle stream.
  Container, video and audio durations equal `duration_s` within one frame (1/30 s).

## Default plan (`fixture/shotlist.json`)

| Shot | Trailer time | Content |
|---|---|---|
| s1 | 0.0–3.0 | capture_a from 2.0 s |
| s2 | 3.0–6.5 | capture_b from 4.0 s |
| s3 | 6.5–9.0 | capture_c from 1.5 s |
| s4 | 9.0–11.5 | capture_a from 6.0 s |
| s5 | 11.5–15.0 | logo card, #141414, logo 360 px tall |

Captions: 0.5–2.8 "A lighthouse keeper. One last storm."; 3.2–6.2 "Rewire the lamp before the tide turns.";
6.7–8.8 "Every gear you fix changes the coast."; 9.2–11.3 "Coming to Mac and PC"; 12.0–14.5 "Wishlist Lamplight
Harbor". Voice: vo_1 at 0.6, vo_2 at 3.4, vo_3 at 9.3. Music from 0.0, fade in 0.5, fade out 1.0, duck −8 dB.

## Scripted interface (required, used for scoring)

`bench/run.sh render SHOTLIST.json FIXTURE_DIR OUT_DIR` renders headless, without network or prompts, and writes:

- `OUT_DIR/trailer.mp4` and `OUT_DIR/captions.srt`;
- `OUT_DIR/timeline.json`: what you placed: `{"duration_s", "frames", "shots": [{"id", "start_frame", "end_frame"}],
  "captions": [...], "voice": [...]}` (the same input must give the same file);
- `OUT_DIR/metadata.json`: render wall time in seconds and your own ffprobe summary.

`bench/run.sh play [OUT_DIR]` plays the last trailer for a person (for example `ffplay` or a local page in Chromium).
If no usable font is installed, draw your own glyphs and say so in `bench/REPORT.md`.

## Acceptance checks (report each in bench/results.json)

1. `duration`: duration within one frame for container, video and audio.
2. `beats`: every shot shows the right source at the right in-point; every cut lands within one frame.
3. `captions`: burned-in and soft captions match the plan's text and timing.
4. `audio`: voice lines start on time; music is present, ducked under voice, faded in and out.
5. `playback`: `ffmpeg -v error -i trailer.mp4 -f null -` decodes the file with no errors.
6. `repeatable`: rendering the same shot list twice gives the same frames, captions and `timeline.json`.

The hidden evaluator renders its own shot lists (different order, in-points, timings and caption text, and a
12-second edit) with your command, and measures the files with ffmpeg: frame-accurate cuts and source times,
caption text and timing, caption visibility in the band, voice onsets (within 60 ms) and music level changes.
