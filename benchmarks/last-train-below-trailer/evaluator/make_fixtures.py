#!/usr/bin/env python3
"""Make last-train-below-trailer reference plates on the GPU host (evaluator-only).

Six stills, fixed seeds. The mechanic front plate is generated first. Side and back are then edited from that
front plate with TextEncodeQwenImageEditPlus (ComfyUI nodes_qwen.py: up to three reference images, and reference
latents when the VAE is connected). Qwen-Image 2.1 is a unified text-to-image and edit model. No consistency
LoRA is installed. If the edit does not run, the text-to-image file is kept and the method is recorded.

  make_fixtures.py --comfy http://127.0.0.1:8188 --fixture-out DIR --hidden-out DIR
  make_fixtures.py --dry-run --fixture-out DIR --hidden-out DIR
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools" / "evalkit"))
import comfy  # noqa: E402
import pinned  # noqa: E402
import png  # noqa: E402

WARDROBE = ("an original transit mechanic, orange work jacket with one silver reflective stripe, grey cap, "
            "tool roll on the hip, no logos, no readable text")
PLATES = (
    ("mechanic-front", 250011, 1024, 1024,
     f"Full-body front view of {WARDROBE}, standing square to the camera, plain dark workshop, "
     "character reference, even light"),
    ("mechanic-side", 250012, 1024, 1024,
     f"Full-body left side view of {WARDROBE}, profile, plain dark workshop, character reference, even light"),
    ("mechanic-back", 250013, 1024, 1024,
     f"Full-body back view of {WARDROBE}, seen from behind, plain dark workshop, character reference, even light"),
    ("station-platform", 250021, 1280, 720,
     "Wide view of an original underground transit platform, concrete, one yellow safety line, teal emergency "
     "lamps, no people, no logos, no readable signs"),
    ("station-tunnel", 250022, 1280, 720,
     "An original underground service tunnel, narrow, pipes along one wall, a caged work lamp, wet concrete, "
     "no people, no logos, no readable signs"),
    ("station-gate", 250023, 1280, 720,
     "An original metal platform gate in an underground station, half closed, teal emergency light, no people, "
     "no logos, no readable signs"),
)
EDIT_IDS = {"mechanic-side", "mechanic-back"}
EDIT_DENOISE = 0.75


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def edit_prompt(text):
    return ("Edit the reference into this view of the same person. Keep the same face, the same orange work "
            "jacket with one silver reflective stripe, the same grey cap, and the same tool roll. " + text)


def edit_graph(prompt, seed, width, height, prefix, image_name, denoise):
    s = pinned.SAMPLER
    return {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": pinned.UNET}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": pinned.TEXT_ENCODER, "type": pinned.CLIP_TYPE}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": pinned.VAE}},
        "4": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": s["shift"]}},
        "5": {"class_type": "LoadImage", "inputs": {"image": image_name}},
        "6": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {
            "clip": ["2", 0], "prompt": edit_prompt(prompt), "vae": ["3", 0], "image1": ["5", 0]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": pinned.NEGATIVE, "clip": ["2", 0]}},
        "8": {"class_type": "VAEEncode", "inputs": {"pixels": ["5", 0], "vae": ["3", 0]}},
        "9": {"class_type": "KSampler", "inputs": {
            "model": ["4", 0], "seed": seed, "steps": s["steps"], "cfg": s["cfg"],
            "sampler_name": s["sampler_name"], "scheduler": s["scheduler"],
            "positive": ["6", 0], "negative": ["7", 0], "latent_image": ["8", 0], "denoise": denoise}},
        "10": {"class_type": "VAEDecode", "inputs": {"samples": ["9", 0], "vae": ["3", 0]}},
        "11": {"class_type": "SaveImage", "inputs": {"images": ["10", 0], "filename_prefix": prefix}},
    }


def wait_ready(client, seconds=120):
    deadline = time.time() + seconds
    last = "no answer"
    while time.time() < deadline:
        try:
            return client.object_info()
        except (OSError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            last = str(error)
            time.sleep(2)
    raise SystemExit(f"ComfyUI object_info did not answer: {last}")


def save_image(client, entry, node_id, dest):
    blobs = client.images(entry, node_id)
    if not blobs:
        raise RuntimeError(f"no image from node {node_id}")
    png.write(dest, png.decode(blobs[0]).rgb())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--comfy", default="http://127.0.0.1:8188")
    ap.add_argument("--fixture-out", required=True)
    ap.add_argument("--hidden-out", required=True)
    ap.add_argument("--edit-denoise", type=float, default=EDIT_DENOISE)
    ap.add_argument("--edits-only", action="store_true", help="keep existing plates and rerun side and back from mechanic-front.png")
    ap.add_argument("--only", action="append", default=[], help="limit edits to these plate ids")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    fx, hid = Path(args.fixture_out), Path(args.hidden_out)
    fx.mkdir(parents=True, exist_ok=True)
    (hid / "graphs").mkdir(parents=True, exist_ok=True)
    client = None if args.dry_run else comfy.Client(args.comfy, timeout=120)
    info = None
    if client:
        info = wait_ready(client)
        probs = pinned.preflight(info, pinned.t2i_graph("x", 1, 1024, 1024, "x"))
        if probs:
            sys.exit("preflight failed: " + "; ".join(probs))
    prior = {}
    if args.edits_only and (fx / "plates.json").is_file():
        prior = {item["id"]: item for item in json.loads((fx / "plates.json").read_text()).get("plates", [])}
    rows = []
    front_path = None
    for name, seed, width, height, prompt in PLATES:
        graph = pinned.t2i_graph(prompt, seed, width, height, f"ref_{name}")
        (hid / "graphs" / f"{name}.t2i.api.json").write_text(json.dumps(graph, indent=1) + "\n")
        row = {"id": name, "file": f"{name}.png", "seed": seed, "width": width, "height": height,
               "prompt": prompt, "method": "dry-run" if args.dry_run else "text-to-image"}
        dest = fx / f"{name}.png"
        if args.edits_only:
            if not dest.is_file():
                sys.exit(f"--edits-only needs {dest}")
            if name in prior:
                row = dict(prior[name])
            row.update(sha256=sha256(dest), bytes=dest.stat().st_size)
            if name == "mechanic-front":
                front_path = dest
            rows.append(row)
            continue
        if client:
            pid, entry, secs = client.run(graph)
            if entry.get("status", {}).get("status_str") != "success":
                sys.exit(f"{name}: generation failed: {entry.get('status')}")
            save_image(client, entry, "10", dest)
            row.update(sha256=sha256(dest), bytes=dest.stat().st_size, seconds=round(secs, 1), prompt_id=pid)
            print(f"{name}: text-to-image {secs:.1f}s", flush=True)
            if name == "mechanic-front":
                front_path = dest
        rows.append(row)
    edit_note = ("TextEncodeQwenImageEditPlus with the front plate as image1 and as the VAEEncode latent, "
                 f"denoise {args.edit_denoise}. Falls back to the text-to-image file if the edit does not run.")
    if client and front_path and info and "TextEncodeQwenImageEditPlus" in info:
        uploaded = client.upload_image(front_path, "mechanic-front.png")
        image_name = uploaded.get("name") or "mechanic-front.png"
        info = wait_ready(client)
        for row, (name, seed, width, height, prompt) in zip(rows, PLATES):
            if name not in EDIT_IDS or (args.only and name not in args.only):
                continue
            graph = edit_graph(prompt, seed, width, height, f"edit_{name}", image_name, args.edit_denoise)
            (hid / "graphs" / f"{name}.edit.api.json").write_text(json.dumps(graph, indent=1) + "\n")
            probs = pinned.preflight(info, graph)
            if probs:
                row["edit_error"] = "; ".join(probs)
                print(f"{name}: edit skipped: {row['edit_error']}", flush=True)
                continue
            try:
                pid, entry, secs = client.run(graph)
            except (OSError, RuntimeError, TimeoutError) as error:
                row["edit_error"] = f"{type(error).__name__}: {error}"
                print(f"{name}: edit failed: {row['edit_error']}", flush=True)
                continue
            if entry.get("status", {}).get("status_str") != "success":
                row["edit_error"] = str(entry.get("status"))
                print(f"{name}: edit failed: {row['edit_error']}", flush=True)
                continue
            dest = fx / f"{name}.png"
            row["t2i_sha256"] = row.get("sha256")
            row["t2i_seconds"] = row.get("seconds")
            save_image(client, entry, "11", dest)
            row.update(method="qwen-image-edit", denoise=args.edit_denoise, sha256=sha256(dest),
                       bytes=dest.stat().st_size, seconds=round(secs, 1), prompt_id=pid)
            print(f"{name}: edit {secs:.1f}s", flush=True)
    elif client:
        edit_note = "TextEncodeQwenImageEditPlus was not on this server. Side and back stayed text-to-image."
    record = {
        "model": pinned.UNET,
        "clip": pinned.TEXT_ENCODER,
        "vae": pinned.VAE,
        "sampler": pinned.SAMPLER,
        "negative": pinned.NEGATIVE,
        "edit": edit_note,
        "research": ("Qwen-Image 2.1 (research license, 20 September 2026) is a unified text-to-image and edit "
                     "model, up to 10 reference images in the upstream model. This ComfyUI 0.46.3 node takes "
                     "three. No consistency LoRA was downloaded."),
        "plates": rows,
    }
    (fx / "plates.json").write_text(json.dumps(record, indent=2) + "\n")
    hashes = {row["file"]: row["sha256"] for row in rows if "sha256" in row}
    (hid / "fixture_hashes.json").write_text(json.dumps(hashes, indent=2) + "\n")
    print("fixture:", fx)


if __name__ == "__main__":
    main()
