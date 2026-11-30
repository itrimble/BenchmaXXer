#!/usr/bin/env python3
"""Start and stop the host ComfyUI for one run. Standard library only.

The runner calls this on the model host after it holds the GPU lock: the image tree for comfyui-damage-states
and comfyui-game-trailer, the video tree (--video) for last-train-below-trailer. It listens on 127.0.0.1:8188.
If that port is already taken, it exits and does not kill the listener.
stop kills only a process this start recorded, and only when its command line is
this ComfyUI with that listen address.
"""
import argparse
import contextlib
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

PORT = 8188
LISTEN = "127.0.0.1"
BENCHES = frozenset({"comfyui-damage-states", "comfyui-game-trailer"})   # image tree
VIDEO_BENCHES = frozenset({"last-train-below-trailer"})                     # video tree
GGUF_LOADER = ".local/share/fleet-ai/ComfyUI/custom_nodes/ComfyUI-GGUF-h3/loader.py"
ROOT_NAME = ".local/share/fleet-ai"
IMAGE_TREE = "models/comfy-trees/bench-image"
VIDEO_TREE = "models/comfy-trees/bench-video"
HELD_EXTRA = "extra_model_paths.yaml.bench-held"
IMAGE_FILES = frozenset({   # bf16 since the 28 Nov fixture rebuild (was the Q4_K_M GGUF and the int8 convrot encoder)
    "qwen_image_2.1_bf16.safetensors",
    "qwen3vl_8b_bf16.safetensors",
    "qwen_image_2.1_vae_bf16.safetensors",
})
# bf16 since 28 Nov: gfx1151 runs bf16 natively, while ComfyUI unpacks a GGUF on every step, and the 4-bit GGUF text
# encoder cannot take an image at all (its 3-D patch conv comes out of GGUF 4-D). Hashes: hosts/media-pins.tsv.
VIDEO_FILES = frozenset({
    "minimax_h3_fl2va_pruned_bf16.safetensors",
    "qwen3vl_32b_minimax_h3_bf16.safetensors",
    "minimax_h3_video_vae_fp16.safetensors",
    "minimax_h3_audio_vae_fp32.safetensors",
    "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",
    "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors",
    "minimax_music3_dit_fp16.safetensors",
    "minimax_music3_text_encoder_pruned_bf16.safetensors",
    "minimax_music3_dav.safetensors",
})
# Measured 28 Nov on strix2 (scripts/media-timing.py, bf16 H3, 1344x768, 124 frames): 186 s/step with ComfyUI's
# defaults, 104 s/step with Comfy Kitchen's attention (same seed, same picture); keeping weights resident
# (--gpu-only --disable-dynamic-vram) was slower either way (191 and 111 s/step).
VIDEO_FLAGS = ("--use-ck-attention",)
# The image tree gets the same flag: Qwen-Image 2.1 at 1024x1024, 20 steps, cold, on strix2 (28 Nov): GGUF Q4 148 s
# default vs 132 s with it; bf16 116 s vs 98 s (4.4 s/step). Same scenes per seed (PSNR 26-29 dB, kernel-level
# differences). The bf16 pin switch for the image benches waits for their fixture regeneration, because the mocks,
# recorded graphs and manifests under selftests/big named the GGUF. Switched with the fixtures on 28 Nov.
IMAGE_FLAGS = ("--use-ck-attention",)


def install_paths(home):
    base = Path(home) / ROOT_NAME
    return base / "ComfyUI", base / "venv" / "bin" / "python"


# The image bench loads this checkout, not the shared ComfyUI-GGUF pin. The pin's
# detector does not recognise the Qwen-Image 2.1 GGUF (no general.architecture key).
GGUF_NODE = "ComfyUI-GGUF-h3"


def argv(python, comfy, models_dir, extra=()):
    return [str(python), str(Path(comfy) / "main.py"), "--listen", LISTEN, "--port", str(PORT),
            "--models-directory", str(models_dir),
            "--disable-all-custom-nodes", "--whitelist-custom-nodes", GGUF_NODE,
            "--disable-auto-launch", "--offline", "--disable-manager-ui", *extra]


def video_refused(models_dir, loader_text):
    """Why a video tree is not ready to start. This does not start ComfyUI and does not clear BLOCKED.

    An empty list means the pinned files are in the tree and, when a pinned file is a GGUF, loader_text contains
    minimax_h3 (the shared ComfyUI-GGUF pin does not; the ComfyUI-GGUF-h3 checkout does). Safetensors pins load
    with ComfyUI's own loaders and need no loader text. An empty list is not permission to schedule the bench.
    """
    root = Path(models_dir)
    problems = []
    if not root.is_dir():
        problems.append(f"missing video model tree {root}")
    else:
        names = {path.name for path in root.rglob("*") if path.is_file() and not path.name.startswith(".")}
        problems += [f"missing {name}" for name in sorted(VIDEO_FILES - names)]
    if any(name.endswith(".gguf") for name in VIDEO_FILES) and "minimax_h3" not in (loader_text or ""):
        problems.append("installed ComfyUI-GGUF loader does not list architecture minimax_h3")
    return problems


@contextlib.contextmanager
def without_extra_model_paths(comfy_dir):
    """Hide extra_model_paths.yaml while this process starts ComfyUI.

    main.py loads that file at startup and has no flag to skip it. The bench
    tree is selected with --models-directory. The yaml adds other folders, so a
    video server otherwise lists the Qwen image file. The file is moved back
    once this block ends. A symlink, or a held file left from a crashed start,
    is refused.
    """
    comfy_dir = Path(comfy_dir)
    path = comfy_dir / "extra_model_paths.yaml"
    held = comfy_dir / HELD_EXTRA
    if path.is_symlink() or held.is_symlink():
        raise RuntimeError(f"refusing to move a symlink at {path}")
    if held.exists():
        raise RuntimeError(f"{held.name} already exists; not moving {path.name}")
    moved = False
    try:
        if path.is_file():
            path.rename(held)
            moved = True
        yield
    finally:
        if moved and held.is_file() and not path.exists():
            held.rename(path)


def image_tree_problems(models_dir):
    """The image benchmark tree must be the three Qwen files and nothing from H3."""
    root = Path(models_dir)
    if not root.is_dir():
        return [f"missing image model tree {root}"]
    names = {path.name for path in root.rglob("*") if path.is_file() and not path.name.startswith(".")}
    problems = [f"missing {name}" for name in sorted(IMAGE_FILES - names)]
    problems += [f"video model in the image tree: {name}" for name in sorted(VIDEO_FILES & names)]
    return problems


def ours(cmdline):
    """True only for the process this module starts. A bare --listen is rejected: that form binds every interface."""
    text = " ".join(cmdline.split())
    if "0.0.0.0" in text or f"--listen {LISTEN}" not in text:
        return False
    return ("fleet-ai/ComfyUI/main.py" in text and f"--port {PORT}" in text
            and "--models-directory" in text and "--disable-auto-launch" in text
            and "--disable-all-custom-nodes" in text
            and f"--whitelist-custom-nodes {GGUF_NODE}" in text)


def port_open(timeout=0.2):
    try:
        with socket.create_connection((LISTEN, PORT), timeout):
            return True
    except OSError:
        return False


def read_cmdline(pid):
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return ""
    return raw.replace(b"\0", b" ").decode("utf-8", "replace")


def healthy(pidfile):
    try:
        pid = int(Path(pidfile).read_text().strip())
    except (OSError, ValueError):
        return False
    return ours(read_cmdline(pid)) and port_open()


def start(run_dir, home=None, models_dir=None, loader_text=None):
    """Start the image tree, or the video tree when loader_text is not None ("" when no GGUF is pinned).

    loader_text is the GGUF loader source. None keeps the image-bench start.
    A video start does not schedule the bench.
    """
    run_dir = Path(run_dir)
    home = Path.home() if home is None else Path(home)
    if loader_text is None:
        models_dir = home / IMAGE_TREE if models_dir is None else Path(models_dir)
        problems = image_tree_problems(models_dir)
    else:
        models_dir = home / VIDEO_TREE if models_dir is None else Path(models_dir)
        problems = video_refused(models_dir, loader_text)
    if problems:
        sys.exit("refusing to start ComfyUI: " + "; ".join(problems))
    pidfile = run_dir / "comfy.pid"
    if healthy(pidfile):
        return
    if port_open():
        sys.exit(f"{LISTEN}:{PORT} is already in use; not starting ComfyUI and not stopping the listener")
    comfy, python = install_paths(home)
    if not python.is_file() or not (comfy / "main.py").is_file():
        sys.exit(f"ComfyUI is not installed at {comfy}")
    log = open(run_dir / "comfy.log", "ab")
    try:
        with without_extra_model_paths(comfy):
            extra = VIDEO_FLAGS if loader_text is not None else IMAGE_FLAGS
            proc = subprocess.Popen(argv(python, comfy, models_dir, extra), cwd=comfy, stdout=log, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, start_new_session=True)
            pidfile.write_text(str(proc.pid))
            deadline = time.time() + 150
            while time.time() < deadline:
                if port_open():
                    return
                if proc.poll() is not None:
                    break
                time.sleep(0.5)
    except RuntimeError as error:
        sys.exit(f"refusing to start ComfyUI: {error}")
    stop(run_dir)
    sys.exit(f"ComfyUI did not listen on {LISTEN}:{PORT}; see {run_dir / 'comfy.log'}")


def stop(run_dir):
    pidfile = Path(run_dir) / "comfy.pid"
    try:
        pid = int(pidfile.read_text().strip())
    except (OSError, ValueError):
        return
    if not ours(read_cmdline(pid)):
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except OSError:
            break
        time.sleep(0.1)
    else:
        if ours(read_cmdline(pid)):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    try:
        pidfile.unlink()
    except OSError:
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=("start", "stop"))
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--video", action="store_true")
    ap.add_argument("--loader-file")
    a = ap.parse_args()
    if a.cmd == "start" and a.video:
        loader = Path(a.loader_file) if a.loader_file else Path.home() / GGUF_LOADER
        text = loader.read_text(errors="replace") if loader.is_file() else ""
        start(a.run_dir, loader_text=text)
    elif a.cmd == "start":
        start(a.run_dir)
    else:
        stop(a.run_dir)


if __name__ == "__main__":
    main()
