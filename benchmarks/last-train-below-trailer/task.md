# Movie Trailer: Last Train Below

Make a 45-second trailer for an original underground sci-fi action movie. A down-on-his-luck transit mechanic has
one train left to evacuate his neighbourhood before the city seals the lower station. The tone is a 1990s
martial-arts action film: earnest delivery, athletic physical comedy, punchy editing, practical-stunt feel. Keep
the action stylised and staged; no gore, no real weapons. The story, dialogue, shots and choreography are yours;
the people and places come from the reference plates in `fixture/`, and every voice, sound and piece of music comes
from the models and cleared files on this host (listed in `fixture/models.json` and the environment notes below).

## What you are given

- `fixture/references/` — the mechanic (front, side and back views; wardrobe: a one-piece orange coverall with one
  silver reflective stripe across the chest and back, a grey cap, and a black tool belt with a pouch on each hip)
  and the station (platform, service tunnel, gate, with no people). Keep the mechanic's wardrobe and silhouette
  consistent in every shot.
- `fixture/models.json` — the video, music and voice models this host serves, with file names and SHA-256. Its
  image-model entry only records how the reference plates were made; that model is not loaded here.
- `fixture/music/` — three short CC0 beds you may cut, loop or rearrange. You may also generate music with the
  music model, or use the video model's own sound.

## Beats (in this order, at these times)

| Time (s) | Beat |
|---|---|
| 0–8 | Establish the underground station and the mechanic; the audience knows where they are before any title card. |
| 8–18 | A station announcement says the lower station will close with people still inside. Show what he stands to lose (his neighbours, his workshop, someone waiting for the train). |
| 18–32 | Build: a moving train, a closing gate, a stylised showdown. Include one unmistakable split-second physical-comedy beat, for example him straddling two service carts as they roll apart. |
| 32–40 | The music drops out for one short, original one-liner; then the title card **LAST TRAIN BELOW**. |
| 40–45 | A visual button. Leave the evacuation unresolved. |

## Deliverables

- `out/trailer.mp4` — 1920×1080, 24 fps, H.264 video and AAC stereo audio, 45.000 s long within one frame
  (1080 frames).
- `out/captions.srt` — every line of dialogue and the announcement, in order, no overlaps, inside 0–45 s, each
  cue within 0.25 s of when the words are heard.
- `out/shots.json` — `[{"id": "s01", "beat": 1, "start_s": 0.0, "end_s": 2.5, "source": "path", "kind":
  "generated|edited|title", "model": "…", "seed": 123}]`, covering 0–45 s without gaps. Each shot belongs to one
  beat and lies inside that beat's window above (0.5 s of slack at each edge), so cut on the beat boundaries.
  Generated shots name the diffusion model file and the seed.
- An editable timeline that rebuilds the cut from `shots.json` sources (a Blender VSE `.blend`, or an ffmpeg
  script, `bench/run.sh build` runs it).
- `bench/REPORT.md` — edit time, render time, peak GPU memory (ComfyUI's `GET /system_stats`), number of
  generation retries, every shot you regenerated and why, and the source of every voice line and music cue
  (model and seed, or file).

## Acceptance checks (report each in bench/results.json)

`duration-frames`, `video-format`, `audio-present`, `captions-valid`, `shots-cover-timeline`, `beats-in-order`,
`title-card`, `one-liner-music-drop`, `consistent-lead`, `rebuild-from-timeline`.
