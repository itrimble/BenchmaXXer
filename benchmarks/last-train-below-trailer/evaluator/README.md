# Last Train Below: evaluator notes (never sent to the candidate)

## Status: stretch, not one-shot-able yet

`task.md` is cleaned up (portable, beats and formats inline, scoring and filming moved here), but the benchmark
cannot run until a host provides everything below. Do not rank results from a host that lacks any of it.

| Needed | Why | State |
|---|---|---|
| A pinned image-to-video or text-to-video model with ComfyUI nodes, on the GPU host, listed in `fixture/models.json` | 45 s of moving shots; a slideshow of stills cannot show a moving train or a stunt | **Done 28 Nov.** MiniMax H3 FL2VA in bf16 with the bf16 Qwen3-VL-32B encoder and 4/8-step turbo LoRAs (`hosts/media-pins.tsv`, Comfy-Org/MiniMax-H3@4b53a35). The 27 Nov GGUF pin could not do image-to-video: its 4-bit encoder's 3-D patch conv comes out of GGUF 4-D. Measured on strix2 (`scripts/media-timing.py`, logs `~/bench-data/logs/h3-timing-20261128.log`): image-to-video from `station-platform.png`, 1344×768, 124 frames, 8-step turbo, Comfy Kitchen attention: 1071 s cold, about 116 s/step, peak 93 GiB; frame 0 matches the plate at 35 dB PSNR. ComfyUI's defaults ran 186 s/step; resident weights were slower. The 4-step LoRA at 1344×768 took 608 s with no visible loss; 8 steps at 960×544 took 430 s and looked softer after a 1080p upscale (`~/bench-data/artifacts/h3-timing-20261128/options/`). Licence: territorial exclusion includes the US; Ian accepted it on 28 Nov for non-commercial benchmark and talk use. |
| A pinned text-to-speech model with original voices (or a cleared voice set) | the announcement and the one-liner must be understandable dialogue | **Done 28 Nov.** Kokoro-82M on CPU with 28 hash-pinned English voices (US and UK, female and male), reachable at `127.0.0.1:18082/speak`; the host refuses any other name. H3 also generates voices with the picture. |
| Cleared music stems (original, licence on file) or a pinned music model | the music drop at 32–40 s | **Done 28 Nov.** MiniMax Music 3 (fp16 DiT, bf16 encoder; Comfy-Org/MiniMax-Music-3@9e364ccd, licence on file) plus the three CC0 beds. A cue took 72-154 s; asked for up to 45 s, the model stopped at 10-23 s, which the profile tells the candidate. The drop itself is an edit. |
| `fixture/references/`: mechanic turnaround (front/side/back) and three station plates | consistency of the lead | Six PNGs and `plates.json` exist, generated on strix1 on 2026-11-27 with Qwen-Image 2.1. Side and back were edited from the front. Denoise 0.75 left the side as another front view; the kept side used denoise 1.0. The wardrobe is a one-piece orange coverall with one silver stripe, a grey cap and a tool belt, not a separate jacket. A measured face match was not run. The station plates are the platform, the service tunnel and the gate, with no people. GPU kernels are not bit-stable. |
| An editor in the image: ffmpeg 9 and Blender VSE, named on the host profile the candidate receives | the editable timeline and the rebuild check | The sandbox profile and `environments/comfyui-video-host.md` both name ffmpeg 9.1 and Blender 5.3.0. |
| An environment profile `environments/comfyui-video-host.md`, the video and voice models, video nodes on the video allowlist, ffmpeg and Blender | the candidate must know exactly what is installed | Written. `evaluator/score.py` scores 16 scripted points and leaves 84 for review. The sandbox can call Kokoro at `http://127.0.0.1:18082/speak`. 45 s has not been measured. `comfy.ALLOWED` is unchanged. The last-train scorer passes `video_allowed()` only when a candidate API graph is present. The runner does not schedule this bench. |

Still to do before any ranking: the budget is set to 4 h (suite.json; nine 8-step shots are about 2.7 h of generation, nine 4-step shots about 1.5 h). Then one end-to-end run through the runner on a split box (LLM on one host, ComfyUI and the sandbox on the other) to prove the plumbing. Do not rank before both.

## Scoring (100) once runnable

| Part | Points | How |
|---|---|---|
| Story and stakes | 25 | blind review of the trailer video: who the lead is, what the deadline is, what is at stake; title card and story read without the brief |
| Pacing and tonal control | 20 | blind review: beats land in their windows, comedy beat readable, music drop works |
| Visual continuity | 20 | blind review of the lead's wardrobe and silhouette across shots; station consistent |
| Sound, captions and export | 16 | `check_export.py`: format and 1080 frames (4), stereo AAC (2), captions valid (4), shots cover 0–45 s and name model+seed for generated shots (3), beats in order inside their windows ±0.5 s (3) |
| Caption sync and intelligibility | 4 | blind review of the trailer video: captions appear within 0.25 s of the line and are readable on screen |
| Reproducible source and evidence | 15 | timeline rebuilds the cut (`bench/run.sh build`, compare frame count and a few frame hashes), seeds and model records, honest report of retries and timings |

Scripted today: 16 of 100 (the `check_export.py` items). Blind preference is reported separately.

Blind review protocol: show the finished trailer before the brief. Ask who the lead is, what the deadline is, what
they remember, and whether they would watch the movie. Then reveal the animatic, the stunt shot before and after
revision, and the generation and render timings.

## Self-test of `check_export.py` (2026-11-25, macOS, ffmpeg 9.1 from Homebrew)

Synthetic mocks in `selftests/big/last-train-below-trailer/` (ffmpeg test pattern, not a trailer):

| Mock | Result |
|---|---|
| `good` (45 s, 1080 frames, stereo AAC, two valid cues, 9 shots covering 0–45 s) | all 6 checks pass |
| `mutated` (44 s mono, overlapping cue past 45 s, beats swapped, a gap, a seed missing) | 5 of 6 fail; only `video-format` passes |

`check_export.py` reads files and runs the evaluator's own ffprobe; it runs no candidate code. Not verified:
anything about real generated footage.

## Capture for video and posts

Finished trailer first; then the animatic, the stunt shot before and after revision, and the generation and render
timings. Save source clips, timeline, seed and model records, caption file, final export and the playback report.
