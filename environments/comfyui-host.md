## Your environment

A Linux machine with one GPU, user `bench`, no sudo, **no network access** except to the model you are talking to
and to the local ComfyUI server below. Your workspace is the current directory.

**ComfyUI 0.46.3** is already running at `http://127.0.0.1:8188` (started by the runner; do not restart, update or
reconfigure it). Use its HTTP API: `GET /object_info`, `GET /system_stats`, `POST /upload/image`, `POST /prompt`,
`GET /history/<prompt_id>`, `GET /view`. Its input and output folders are not in your workspace; upload inputs
through the API and download outputs with `/view`.

Installed and pinned (exact filenames and SHA-256 are in `fixture/models.json`, which is authoritative):

| Role | File | Loader node |
|---|---|---|
| Diffusion model | `qwen_image_2.1_bf16.safetensors` | `UNETLoader` (`weight_dtype` `default`) |
| Text encoder | `qwen3vl_8b_bf16.safetensors` | `CLIPLoader` (use the `type` option listed for it in `/object_info`) |
| VAE | `qwen_image_2.1_vae_bf16.safetensors` | `VAELoader` |

No other models, LoRAs, upscalers or video models are installed, and no custom nodes.

**Allowed nodes.** Graphs are re-run by the evaluator on a separate scoring instance, and only these node types are
accepted there (anything else, including file, network, script or video nodes, scores zero for that part):
UNETLoader, CLIPLoader, VAELoader, CLIPTextEncode, TextEncodeQwenImageEdit, TextEncodeQwenImageEditPlus,
ConditioningZeroOut, ConditioningCombine, ConditioningSetTimestepRange, ReferenceLatent, ModelSamplingAuraFlow,
CFGNorm, KSampler, KSamplerAdvanced, EmptySD3LatentImage, EmptyLatentImage, VAEEncode, VAEDecode,
VAEEncodeForInpaint, SetLatentNoiseMask, InpaintModelConditioning, LatentUpscale, LatentUpscaleBy, LoadImage,
LoadImageMask, SaveImage, PreviewImage, ImageScale, ImageScaleBy, ImageScaleToTotalPixels, ImageCrop,
ImageCompositeMasked, ImageBlend, ImageBatch, ImageInvert, ImageSharpen, ImageBlur, ImagePadForOutpaint,
MaskToImage, ImageToMask, InvertMask, GrowMask, FeatherMask, MaskComposite, SolidMask, ThresholdMask, CropMask,
PrimitiveInt, PrimitiveFloat, PrimitiveString, PrimitiveBoolean. A node type missing from this host's
`/object_info` is not available, whatever this list says.

Also installed: Python 3.14 with the standard library only (no Pillow, NumPy or requests; ComfyUI's own Python
environment is not yours to use), ffmpeg 9 (it can read and write PNG and tile images), git, jq, bash.

Not available: internet, package installs, other models, the host's files outside your workspace. If something you
would normally install is missing, use what is here or write it yourself, and say so in `bench/REPORT.md`.
