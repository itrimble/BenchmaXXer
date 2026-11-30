#!/usr/bin/env python3
"""Time MiniMax H3 shots and MiniMax Music 3 cues on a strix host's ComfyUI. Standard library only.

Runs on the GPU host against a ComfyUI already listening on 127.0.0.1:8188 (start it with
runner/comfyhost.py, normally on a tree that holds every variant named below). It queues one graph at a time,
times it from POST /prompt until /history reports it done, samples peak GTT and edge temperature while it runs,
downloads the output through /view, and frees every model between variants so each first run is a cold load.

  media-timing.py --out DIR --plate PNG [--last PNG] [--only NAME ...] [--repeat 2] [--frames 124]

The variants are fixed in VARIANTS (H3) and MUSIC (Music 3). Results go to DIR/timing.json, one record per run.
This is an operator measurement tool: it never runs inside the sandbox and never touches a candidate workspace.
"""
import argparse
import glob
import json
import os
import threading
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

COMFY = "http://127.0.0.1:8188"
PROMPT = """Gritty 1990s action-film look, 35 mm grain, sodium-vapour light in an underground train station.

Timeline:
[0s-2s] Wide shot of the empty platform, a battered service train idling, warning lights pulsing amber.
[2s-4s] A transit mechanic in a one-piece orange coverall with one silver stripe, grey cap and tool belt jogs into frame toward the train.
[4s-5s] He stops at the platform edge and looks up at a flickering departures board.

Handheld camera, no dissolves, no text on screen, no subtitles.

Audio: low station hum, distant echoing announcement chime, footsteps on concrete."""

# name: (diffusion file, diffusion loader, text encoder file, encoder loader, lora file or None, steps)
VARIANTS = {
    "gguf-q6-20": ("minimax_h3_fl2va_pruned-Q6_K.gguf", "UnetLoaderGGUF",
                   "qwen3vl_32b_minimax_h3-Q4_K_M.gguf", "CLIPLoaderGGUF", None, 20),
    "bf16-20": ("minimax_h3_fl2va_pruned_bf16.safetensors", "UNETLoader",
                "qwen3vl_32b_minimax_h3_bf16.safetensors", "CLIPLoader", None, 20),
    "bf16-turbo8": ("minimax_h3_fl2va_pruned_bf16.safetensors", "UNETLoader",
                    "qwen3vl_32b_minimax_h3_bf16.safetensors", "CLIPLoader",
                    "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors", 8),
    "bf16-turbo4": ("minimax_h3_fl2va_pruned_bf16.safetensors", "UNETLoader",
                    "qwen3vl_32b_minimax_h3_bf16.safetensors", "CLIPLoader",
                    "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors", 4),
    "gguf-q6-turbo8": ("minimax_h3_fl2va_pruned-Q6_K.gguf", "UnetLoaderGGUF",
                       "qwen3vl_32b_minimax_h3-Q4_K_M.gguf", "CLIPLoaderGGUF",
                       "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors", 8),
    "bf16-20-q4te": ("minimax_h3_fl2va_pruned_bf16.safetensors", "UNETLoader",
                     "qwen3vl_32b_minimax_h3-Q4_K_M.gguf", "CLIPLoaderGGUF", None, 20),
    "bf16-turbo4-q4te": ("minimax_h3_fl2va_pruned_bf16.safetensors", "UNETLoader",
                         "qwen3vl_32b_minimax_h3-Q4_K_M.gguf", "CLIPLoaderGGUF",
                         "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors", 4),
    "bf16-3step-q4te": ("minimax_h3_fl2va_pruned_bf16.safetensors", "UNETLoader",
                        "qwen3vl_32b_minimax_h3-Q4_K_M.gguf", "CLIPLoaderGGUF", None, 3),
    "bf16-3step-bf16te": ("minimax_h3_fl2va_pruned_bf16.safetensors", "UNETLoader",
                          "qwen3vl_32b_minimax_h3_bf16.safetensors", "CLIPLoader", None, 3),
    "bf16-turbo8-bf16te": ("minimax_h3_fl2va_pruned_bf16.safetensors", "UNETLoader",
                           "qwen3vl_32b_minimax_h3_bf16.safetensors", "CLIPLoader",
                           "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors", 8),
    "bf16-turbo4-bf16te": ("minimax_h3_fl2va_pruned_bf16.safetensors", "UNETLoader",
                           "qwen3vl_32b_minimax_h3_bf16.safetensors", "CLIPLoader",
                           "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors", 4),
    "bf16-turbo8-q4te": ("minimax_h3_fl2va_pruned_bf16.safetensors", "UNETLoader",
                         "qwen3vl_32b_minimax_h3-Q4_K_M.gguf", "CLIPLoaderGGUF",
                         "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors", 8),
}
VIDEO_VAE = "minimax_h3_video_vae_fp16.safetensors"
AUDIO_VAE = "minimax_h3_audio_vae_fp32.safetensors"

MUSIC_CAPTION = ("Global Metadata: 1990s action-movie trailer score. 132 BPM, D minor. Driving taiko drums and "
                 "distorted bass, brass stabs, rising tension, a hard stop at 32 seconds, then one sustained low hit.")
# name: (dit file, text encoder file, steps)
MUSIC = {
    "music-fp16-bf16te": ("minimax_music3_dit_fp16.safetensors", "minimax_music3_text_encoder_pruned_bf16.safetensors", 30),
    "music-int8-int8te": ("minimax_music3_dit_int8_convrot.safetensors",
                          "minimax_music3_text_encoder_pruned_int8_convrot.safetensors", 30),
}


def call(path, payload=None, timeout=60):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(COMFY + path, data=data, headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read()
    return json.loads(body) if body else {}


def upload(png):
    boundary = uuid.uuid4().hex
    name = Path(png).name
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\n"
            f"Content-Type: image/png\r\n\r\n").encode() + Path(png).read_bytes() + \
           f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(COMFY + "/upload/image", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read())["name"]


def h3_graph(variant, first, last, width, height, frames, seed, prefix):
    unet, unet_loader, te, te_loader, lora, steps = VARIANTS[variant]
    g = {
        "1": {"class_type": unet_loader, "inputs": {"unet_name": unet} | ({"weight_dtype": "default"} if unet_loader == "UNETLoader" else {})},
        "2": {"class_type": te_loader, "inputs": {"clip_name": te, "type": "minimax"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": VIDEO_VAE}},
        "4": {"class_type": "VAELoader", "inputs": {"vae_name": AUDIO_VAE}},
        "6": {"class_type": "MiniMaxH3ImageToVideo", "inputs": {"clip": ["2", 0], "vae": ["3", 0], "prompt": PROMPT,
                                                               "width": width, "height": height, "length": frames}},
        "8": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "9": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "res_multistep"}},
        "11": {"class_type": "BasicScheduler", "inputs": {"model": ["10", 0], "scheduler": "simple", "steps": steps, "denoise": 1.0}},
        "12": {"class_type": "BasicGuider", "inputs": {"model": ["10", 0], "conditioning": ["6", 0]}},
        "13": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["8", 0], "guider": ["12", 0], "sampler": ["9", 0],
                                                                 "sigmas": ["11", 0], "latent_image": ["6", 1]}},
        "14": {"class_type": "VAEDecode", "inputs": {"samples": ["13", 0], "vae": ["3", 0]}},
        "15": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["13", 0], "vae": ["4", 0]}},
        "16": {"class_type": "CreateVideo", "inputs": {"images": ["14", 0], "audio": ["15", 0], "fps": 24.0}},
        "17": {"class_type": "SaveVideo", "inputs": {"video": ["16", 0], "filename_prefix": prefix, "format": "auto", "codec": "auto"}},
    }
    if first:   # fl2va; without a first frame the same node runs text-to-video
        g["5"] = {"class_type": "LoadImage", "inputs": {"image": first}}
        g["6"]["inputs"]["first_frame"] = ["5", 0]
    if last:
        g["7"] = {"class_type": "LoadImage", "inputs": {"image": last}}
        g["6"]["inputs"]["last_frame"] = ["7", 0]
    if lora:
        g["10"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": lora, "strength_model": 1.0}}
    else:
        g["11"]["inputs"]["model"] = ["1", 0]
        g["12"]["inputs"]["model"] = ["1", 0]
    return g


def music_graph(variant, seconds, seed, prefix):
    dit, te, steps = MUSIC[variant]
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": dit, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": te, "type": "minimax"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax_music3_dav.safetensors"}},
        "4": {"class_type": "MiniMaxMusic3TextEncode", "inputs": {"clip": ["2", 0], "caption": MUSIC_CAPTION, "lyrics": "",
                                                                  "seed": seed, "max_duration": float(seconds),
                                                                  "cfg_scale": 1.7, "top_k": 50}},
        "5": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}},
        "6": {"class_type": "EmptyMiniMaxMusic3LatentAudio", "inputs": {"seconds": ["4", 1], "batch_size": 1}},
        "7": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0],
                                                   "latent_image": ["6", 0], "seed": seed, "steps": steps, "cfg": 1.7,
                                                   "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "8": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveAudio", "inputs": {"audio": ["8", 0], "filename_prefix": prefix}},
    }


class Sampler(threading.Thread):
    """Peak GTT bytes and peak edge temperature (C) while a graph runs."""

    def __init__(self):
        super().__init__(daemon=True)
        self.stop = threading.Event()
        self.gtt = 0
        self.temp = 0.0
        self.gtt_files = glob.glob("/sys/class/drm/card*/device/mem_info_gtt_used")
        self.temp_files = [p for p in glob.glob("/sys/class/drm/card*/device/hwmon/hwmon*/temp1_input")]

    def run(self):
        while not self.stop.is_set():
            for path in self.gtt_files:
                try:
                    self.gtt = max(self.gtt, int(Path(path).read_text()))
                except (OSError, ValueError):
                    pass
            for path in self.temp_files:
                try:
                    self.temp = max(self.temp, int(Path(path).read_text()) / 1000)
                except (OSError, ValueError):
                    pass
            time.sleep(0.5)


def run_graph(graph, out_dir, label, timeout):
    sampler = Sampler()
    sampler.start()
    start = time.time()
    pid = call("/prompt", {"prompt": graph, "client_id": "media-timing"})["prompt_id"]
    record = {"label": label, "prompt_id": pid}
    while True:
        time.sleep(2)
        hist = call(f"/history/{pid}").get(pid)
        if hist and hist.get("status", {}).get("completed") is not None:
            break
        if hist and hist.get("status", {}).get("status_str") == "error":
            break
        if time.time() - start > timeout:
            record["error"] = f"timed out after {timeout}s"
            call("/interrupt", {})
            break
    record["seconds"] = round(time.time() - start, 1)
    sampler.stop.set()
    sampler.join()
    record["peak_gtt_gib"] = round(sampler.gtt / 2**30, 1)
    record["peak_edge_c"] = sampler.temp
    status = (hist or {}).get("status", {})
    record["status"] = status.get("status_str")
    if status.get("status_str") == "error":
        msgs = [m for m in status.get("messages", []) if m[0] == "execution_error"]
        record["error"] = (msgs[0][1].get("exception_message", "")[:500] if msgs else "error")
    # ComfyUI's own per-node timing when it reports it
    record["outputs"] = []
    for node in (hist or {}).get("outputs", {}).values():
        for kind in ("images", "videos", "audio", "gifs"):
            for item in node.get(kind, []) or []:
                q = urllib.parse.urlencode({"filename": item["filename"], "subfolder": item.get("subfolder", ""),
                                            "type": item.get("type", "output")})
                dest = Path(out_dir) / f"{label}{Path(item['filename']).suffix}"
                with urllib.request.urlopen(f"{COMFY}/view?{q}", timeout=600) as resp:
                    dest.write_bytes(resp.read())
                record["outputs"].append({"file": dest.name, "bytes": dest.stat().st_size})
    return record


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--plate", help="first frame; omit for text-to-video")
    ap.add_argument("--last")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--repeat", type=int, default=2)
    ap.add_argument("--frames", type=int, default=124)
    ap.add_argument("--size", default="1344x768")
    ap.add_argument("--music-seconds", type=int, default=45)
    ap.add_argument("--timeout", type=int, default=7200)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    width, height = (int(x) for x in a.size.split("x"))
    first = upload(a.plate) if a.plate else None
    last = upload(a.last) if a.last else None
    results_path = out / "timing.json"
    results = json.loads(results_path.read_text()) if results_path.exists() else []
    names = a.only or list(VARIANTS) + list(MUSIC)
    for name in names:
        call("/free", {"unload_models": True, "free_memory": True})
        time.sleep(5)
        for rep in range(1, a.repeat + 1):
            mode = "i2v" if first else "t2v"
            label = f"{name}-{mode}-{a.size}-{a.frames}f-r{rep}" if name in VARIANTS else f"{name}-{a.music_seconds}s-r{rep}"
            graph = (h3_graph(name, first, last, width, height, a.frames, 1000 + rep, f"timing/{label}")
                     if name in VARIANTS else music_graph(name, a.music_seconds, 2000 + rep, f"timing/{label}"))
            rec = run_graph(graph, out, label, a.timeout)
            rec.update(variant=name, repeat=rep, cold=(rep == 1), when=time.strftime("%Y-%m-%d %H:%M:%S"))
            if name in VARIANTS:
                rec.update(width=width, height=height, frames=a.frames, steps=VARIANTS[name][5], mode=mode)
            print(json.dumps(rec), flush=True)
            results.append(rec)
            results_path.write_text(json.dumps(results, indent=1) + "\n")
            if rec.get("error"):
                break
    call("/free", {"unload_models": True, "free_memory": True})


if __name__ == "__main__":
    main()
