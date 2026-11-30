"""Pinned models and the text-to-image graph the fixture scripts use to make source images on the GPU host.

Filenames follow environments/comfyui-host.md. The sampler settings are a starting point taken from the common
Qwen-Image template (ModelSamplingAuraFlow shift 3.1, 20 steps, cfg 2.5, euler/simple); they are NOT verified for
Qwen-Image 2.1. The host operator confirms them once with a test render, records any change here, and regenerates
fixtures; preflight() refuses to queue if a node type or a model file is missing from /object_info.
"""
# bf16 since the 28 Nov fixture rebuild: gfx1151 runs bf16 natively (98 s vs 132 s per 1024x1024 image with Comfy
# Kitchen attention, environments/comfyui-host.md), and ComfyUI no longer unpacks a GGUF on every step.
UNET = "qwen_image_2.1_bf16.safetensors"
UNET_LOADER = "UNETLoader"
TEXT_ENCODER = "qwen3vl_8b_bf16.safetensors"
VAE = "qwen_image_2.1_vae_bf16.safetensors"
CLIP_TYPE = "qwen_image"          # verify: must be an option of CLIPLoader.type on the host
MODELS = [UNET, TEXT_ENCODER, VAE]
SAMPLER = {"steps": 20, "cfg": 2.5, "sampler_name": "euler", "scheduler": "simple", "shift": 3.1}
NEGATIVE = "text, watermark, logo, signature, blurry, deformed hands, extra limbs"


def t2i_graph(prompt, seed, width, height, prefix, cfg=None):
    """cfg: guidance override for trying renders (the closest thing a diffusion model has to temperature)."""
    s = dict(SAMPLER, **({"cfg": cfg} if cfg is not None else {}))
    return {
        "1": {"class_type": UNET_LOADER, "inputs": {"unet_name": UNET, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": TEXT_ENCODER, "type": CLIP_TYPE}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": VAE}},
        "4": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": s["shift"]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": NEGATIVE, "clip": ["2", 0]}},
        "7": {"class_type": "EmptySD3LatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "8": {"class_type": "KSampler", "inputs": {"model": ["4", 0], "seed": seed, "steps": s["steps"], "cfg": s["cfg"],
                                                   "sampler_name": s["sampler_name"], "scheduler": s["scheduler"],
                                                   "positive": ["5", 0], "negative": ["6", 0], "latent_image": ["7", 0],
                                                   "denoise": 1.0}},
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["3", 0]}},
        "10": {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": prefix}},
    }


def preflight(object_info, graph):
    """Problems that would make queueing pointless: missing node types, model files or CLIP type option."""
    probs = []
    for nid, n in graph.items():
        ct = n["class_type"]
        if ct not in object_info:
            probs.append(f"node type {ct} not installed")
            continue
        req = (object_info[ct].get("input") or {}).get("required") or {}
        for name, v in n["inputs"].items():
            spec = req.get(name)
            if spec and isinstance(spec[0], list) and not isinstance(v, list) and v not in spec[0]:
                probs.append(f"{ct}.{name}: {v!r} is not an option on this host")
    return probs


def draw_mask(width, height, rects):
    """Gray mask, 255 inside any rect given as fractions (x0, y0, x1, y1) of the frame."""
    import png
    px = bytearray(width * height)
    for x0, y0, x1, y1 in rects:
        xa, xb, ya, yb = int(x0 * width), int(x1 * width), int(y0 * height), int(y1 * height)
        for y in range(ya, yb):
            px[y * width + xa:y * width + xb] = b"\xff" * (xb - xa)
    return png.Image(width, height, 1, px)
