#!/usr/bin/env python3
"""Link the benchmark model trees. Does not start ComfyUI or load a model.

bench-image receives only the three Qwen-Image 2.1 files. bench-video receives
only the four MiniMax H3 files. H3 names are removed from the default ComfyUI
models folder after a second link exists, so a start without --models-directory
cannot see the video model. An open port 8188 aborts before any link changes.
"""
import os
import socket
import sys
from pathlib import Path

LISTEN = "127.0.0.1"
PORT = 8188
TREE = "models/comfy-trees"
COMFY = ".local/share/fleet-ai/ComfyUI/models"

# Destination path under the tree, source path under the home directory, size in bytes.
IMAGE = (
    ("diffusion_models/qwen-image-2.1-Q4_K_M.gguf",
     "models/extras/qwen-image-2.1-q4km/qwen-image-2.1-Q4_K_M.gguf", 4604557984),
    ("text_encoders/qwen3vl_8b_int8_convrot.safetensors",
     f"{COMFY}/text_encoders/qwen3vl_8b_int8_convrot.safetensors", 9350798360),
    ("vae/qwen_image_2.1_vae_bf16.safetensors",
     f"{COMFY}/vae/qwen_image_2.1_vae_bf16.safetensors", 675509688),
)
VIDEO = (
    ("diffusion_models/minimax_h3_fl2va_pruned-Q6_K.gguf",
     "models/media/minimax-h3/minimax_h3_fl2va_pruned-Q6_K.gguf", 16586784864),
    ("text_encoders/qwen3vl_32b_minimax_h3-Q4_K_M.gguf",
     "models/media/minimax-h3/qwen3vl_32b_minimax_h3-Q4_K_M.gguf", 18218065024),
    ("vae/minimax_h3_video_vae_fp16.safetensors",
     "models/media/minimax-h3/vae/minimax_h3_video_vae_fp16.safetensors", 5207808496),
    ("vae/minimax_h3_audio_vae_fp32.safetensors",
     "models/media/minimax-h3/vae/minimax_h3_audio_vae_fp32.safetensors", 605254808),
)
# Also present in the default tree today. Removed only after bench-video links the same inode.
DEFAULT_H3 = tuple(name for name, _src, _size in (
    ("diffusion_models/minimax_h3_fl2va_pruned-Q6_K.gguf", "", 0),
    ("text_encoders/qwen3vl_32b_minimax_h3-Q4_K_M.gguf", "", 0),
    ("vae/minimax_h3_video_vae_fp16.safetensors", "", 0),
    ("vae/minimax_h3_audio_vae_fp32.safetensors", "", 0),
))


def port_open():
    try:
        with socket.create_connection((LISTEN, PORT), 0.3):
            return True
    except OSError:
        return False


def same_file(left, right):
    try:
        a, b = left.stat(), right.stat()
    except OSError:
        return False
    return a.st_dev == b.st_dev and a.st_ino == b.st_ino


def link_file(src, dst, size):
    if not src.is_file():
        raise SystemExit(f"missing {src}")
    if src.stat().st_size != size:
        raise SystemExit(f"{src} is {src.stat().st_size} bytes, expected {size}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        if dst.is_symlink() or not same_file(src, dst):
            raise SystemExit(f"{dst} already exists and is not a link of {src}")
        return "kept"
    os.link(src, dst)
    if not same_file(src, dst):
        raise SystemExit(f"link failed for {dst}")
    return "linked"


def unlink_if_backed(path, backup):
    """Remove path only when backup is the same inode and at least one other link remains."""
    if not path.exists():
        return "absent"
    if path.is_symlink() or not path.is_file():
        raise SystemExit(f"refusing to remove {path}")
    if not same_file(path, backup):
        raise SystemExit(f"refusing to remove {path}; {backup} is not the same file")
    if path.stat().st_nlink < 2:
        raise SystemExit(f"refusing to remove the last link {path}")
    path.unlink()
    if not backup.is_file():
        raise SystemExit(f"backup disappeared: {backup}")
    return "unlinked"


def apply(home, comfy_open):
    home = Path(home)
    if comfy_open:
        raise SystemExit(f"{LISTEN}:{PORT} is open. Not linking models and not starting ComfyUI.")
    image = home / TREE / "bench-image"
    video = home / TREE / "bench-video"
    dev = home / TREE / "dev-media"
    report = []
    for rel, src_rel, size in IMAGE:
        report.append(("image", rel, link_file(home / src_rel, image / rel, size)))
        if rel.startswith("diffusion_models/"):
            report.append(("default", rel, link_file(home / src_rel, home / COMFY / rel, size)))
    for rel, src_rel, size in VIDEO:
        report.append(("video", rel, link_file(home / src_rel, video / rel, size)))
    for rel in DEFAULT_H3:
        report.append(("default-h3", rel, unlink_if_backed(home / COMFY / rel, video / rel)))
    for sub in ("diffusion_models", "text_encoders", "vae", "upscale_models"):
        (dev / sub).mkdir(parents=True, exist_ok=True)
    return report


def main():
    home = Path.home()
    if len(sys.argv) == 2:
        home = Path(sys.argv[1])
    elif len(sys.argv) > 2:
        raise SystemExit("usage: stage-comfy-trees.py [HOME]")
    report = apply(home, port_open())
    for kind, rel, action in report:
        print(f"{action}\t{kind}\t{rel}")


if __name__ == "__main__":
    main()
