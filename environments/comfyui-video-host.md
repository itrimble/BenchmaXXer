## Your environment

A Linux machine with one GPU, user `bench`, no sudo, **no network access** except to the model you are talking to
and to the local ComfyUI server below. Your workspace is the current directory.

**ComfyUI 0.46.3** is already running at `http://127.0.0.1:8188` (started by the runner; do not restart, update or
reconfigure it). Use its HTTP API: `GET /object_info`, `GET /system_stats`, `POST /upload/image`, `POST /prompt`,
`GET /history/<prompt_id>`, `GET /view`. Its input and output folders are not in your workspace; upload inputs
through the API and download outputs with `/view`.

The loaders list only the pinned files below (`VAELoader` may also list the built-in `pixel_space` entry). Do not
load any other file.

Installed and pinned (exact filenames, SHA-256 and sources are in `fixture/models.json`, which is authoritative):

| Role | File | Loader node |
|---|---|---|
| Video diffusion model (MiniMax H3, first/last-frame) | `minimax_h3_fl2va_pruned_bf16.safetensors` | `UNETLoader` |
| Video text encoder | `qwen3vl_32b_minimax_h3_bf16.safetensors` | `CLIPLoader` (type `minimax`) |
| Video VAE | `minimax_h3_video_vae_fp16.safetensors` | `VAELoader` |
| Audio VAE (H3 makes sound with the picture) | `minimax_h3_audio_vae_fp32.safetensors` | `VAELoader` |
| Turbo LoRA, 8 steps | `minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors` | `LoraLoaderModelOnly` |
| Turbo LoRA, 4 steps (768p) | `minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors` | `LoraLoaderModelOnly` |
| Music diffusion model (MiniMax Music 3) | `minimax_music3_dit_fp16.safetensors` | `UNETLoader` |
| Music text encoder | `minimax_music3_text_encoder_pruned_bf16.safetensors` | `CLIPLoader` (type `minimax`) |
| Music VAE | `minimax_music3_dav.safetensors` | `VAELoader` |

`MiniMaxH3ImageToVideo` takes the text encoder, the video VAE, a prompt, width, height and a frame `length`, plus an
optional `first_frame` and `last_frame`: it lands on the frames you give it, so start a shot from a reference plate or
from the last frame of the shot before. Without frames it generates from text alone. Its outputs are the
conditioning and an audio-video latent; decode the latent with both `VAEDecode` (video VAE) and `VAEDecodeAudio`
(audio VAE). The node's own tooltip gives the limits: `length` is frames at 24 fps on a 17k+5 grid (124 is about
5 s; the trained range is about 124-362), and the native canvas is a 768-pixel short side up to 1344×768, in
multiples of 32. The deliverable is 1920×1080, so scale up in the edit. With a turbo LoRA, sample with
`SamplerCustomAdvanced`, `BasicGuider`, `KSamplerSelect` (`res_multistep`) and `BasicScheduler` (`simple`, 8 or 4
steps). For music, `MiniMaxMusic3TextEncode` takes a caption, lyrics (may be empty), a seed and `max_duration`, and
returns the conditioning and the duration for `EmptyMiniMaxMusic3LatentAudio`; sample with `KSampler` and decode
with `VAEDecodeAudio`.

**What things cost here** (measured on this hardware, 28 Nov 2026, one generation at a time):

| Job | Time |
|---|---|
| One video shot, 1344×768, 124 frames (5.2 s), from a first frame, 8-step turbo LoRA | about 18 minutes |
| The same shot with the 4-step turbo LoRA | about 10 minutes; no visible loss in our test |
| The same shot at 960×544, 8 steps | about 7 minutes; visibly softer once scaled to 1080p |
| The same shot from text alone, 8 steps | about 16 minutes |
| The first job after start (loads the models) | adds a few minutes |
| One music cue | 1-3 minutes; the model chose to stop at 10-23 s when asked for up to 45 s, so describe the sections you need and cut or loop in the edit |
| One Kokoro line | seconds; the first call loads the model on CPU and takes about a minute |

Longer clips cost more than their length suggests. Plan the shot list against your time budget before generating, and keep a generated shot unless a
regeneration is clearly worth its cost.

The video weights are MiniMax H3 under the MiniMax H3 Community License Agreement dated 2 August 2026 (We:
Nanonoble Pte. Ltd.), and the music weights are MiniMax Music 3 under the MiniMax-Music3 Community License. The
staged notice says the H3 text encoder is Qwen3-VL-32B under Apache-2.0. Copies are in `fixture/licenses/`. Name the
diffusion model file and the seed in `shots.json` for every generated shot.

`fixture/references/` holds the mechanic turnaround (`mechanic-front.png`, `mechanic-side.png`,
`mechanic-back.png`) and the station plates (`station-platform.png`, `station-tunnel.png`, `station-gate.png`).
`plates.json` in that directory records the seed and the method for each file. The person in the plates wears a
one-piece orange coverall with one silver stripe, a grey cap and a tool belt. Those stills were made with
Qwen-Image 2.1 under the Qwen Research License (non-commercial evaluation; full text in
`fixture/licenses/qwen-image-2.1-research.txt`). That image model is not loaded on this server. Use the plates
as inputs.

**Allowed nodes.** Graphs are checked by the evaluator, and only these node types are accepted (anything else,
including file, network, script, Wan, LTX, Hunyuan or ACE-Step nodes, is rejected for that graph):
BasicGuider, BasicScheduler, CFGGuider, CFGNorm, CLIPLoader, CLIPLoaderGGUF, CLIPTextEncode, ConditioningCombine,
ConditioningSetTimestepRange, ConditioningZeroOut, CreateVideo, CropMask, EmptyLatentImage, EmptyMiniMaxH3LatentAV,
EmptyMiniMaxMusic3LatentAudio, EmptySD3LatentImage, FeatherMask, GrowMask, ImageBatch, ImageBlend, ImageBlur,
ImageCompositeMasked, ImageCrop, ImageInvert, ImagePadForOutpaint, ImageScale, ImageScaleBy,
ImageScaleToTotalPixels, ImageSharpen, ImageToMask, InpaintModelConditioning, InvertMask, KSampler,
KSamplerAdvanced, KSamplerSelect, LatentUpscale, LatentUpscaleBy, LoadAudio, LoadImage, LoadImageMask,
LoraLoaderModelOnly, MaskComposite, MaskToImage, MiniMaxH3AddGuide, MiniMaxH3ContextWindows,
MiniMaxH3ImageConditioning, MiniMaxH3ImageToVideo, MiniMaxH3ReferenceToVideo, MiniMaxH3SigmaShift,
MiniMaxMusic3TextEncode, ModelSamplingAuraFlow, PreviewImage, PrimitiveBoolean, PrimitiveFloat, PrimitiveInt,
PrimitiveString, RandomNoise, ReferenceLatent, SamplerCustomAdvanced, SaveAudio, SaveImage, SaveVideo,
SetLatentNoiseMask, SolidMask, TextEncodeQwenImageEdit, TextEncodeQwenImageEditPlus, ThresholdMask, UNETLoader,
UnetLoaderGGUF, VAEDecode, VAEDecodeAudio, VAEDecodeAudioTiled, VAEEncode, VAEEncodeAudio, VAEEncodeForInpaint,
VAELoader.
A node type missing from this host's `/object_info` is not available, whatever this list says.

Also installed: Python 3.14 with the standard library only (no Pillow, NumPy or requests; ComfyUI's own Python
environment is not yours to use), ffmpeg 9.1 (it can read and write PNG, scale and edit the trailer), Blender 5.3.0
headless (Video Sequence Editor), git, jq, bash. `bench/run.sh build` is how the timeline is rebuilt.

Kokoro-82M is available in this sandbox at `http://127.0.0.1:18082/speak` (Apache-2.0, weight SHA-256
`496dba118d1a58f5f3db2efc88dbdc216e0483fc89fe6e47ee1f2c53f18ad1e4`). POST JSON `{"text": "...", "voice": "am_michael"}`
with a `Content-Length` header; the response is a mono 24 kHz WAV. `GET /voices` lists the 28 installed English
voices (American and British, female and male) with each one's accent, gender and a quality grade; any other
voice name is refused. This address is loopback inside the sandbox; the host process listens on a Unix socket.
This sandbox cannot import Kokoro or torch. Captions are still required. If a line fails, say so in
`bench/REPORT.md`.

Not available: internet, package installs, other models, the host's files outside your workspace. If something you
would normally install is missing, use what is here or write it yourself, and say so in `bench/REPORT.md`.
