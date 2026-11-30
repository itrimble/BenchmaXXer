#!/usr/bin/env python3
"""Make the comfyui-game-trailer fixtures on the GPU host (evaluator-only).

Generates three 1280x720 stills with the pinned text-to-image graph (fixed prompts and seeds), draws the worker
silhouette reference programmatically, and writes style.json and models.json.

  make_fixtures.py --comfy http://127.0.0.1:8188 --fixture-out FIXTURE_DIR --hidden-out HIDDEN_DIR [--models-dir D]
  make_fixtures.py --dry-run --fixture-out DIR --hidden-out DIR
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools" / "evalkit"))
import comfy  # noqa: E402
import pinned  # noqa: E402
import png  # noqa: E402

W, H = 1280, 720
WORKER = ("a hooded maintenance worker in a grey coverall with a boxy backpack air unit marked by one hazard-orange "
          "stripe, tool belt")
# Seeds picked by Ian from bf16 test renders, 28 Nov; the platform also keeps its own guidance (cfg). Renders are
# close to, not bit-for-bit, what a rerun gives: the frozen files are the ones reviewed.
STILLS = {
    # no "third-person game" here: Qwen-Image reads it as an over-the-shoulder camera and puts the worker in front
    "platform": (711031, f"Wide establishing shot of an original underground metro platform in a sealed city, video game "
                         f"environment, teal emergency lights along the ceiling, hazard-orange edge markings, no figure "
                         f"in the foreground, most of the frame is the empty platform, {WORKER} as a tiny distant figure "
                         f"far down the platform, stylised realism", 3.5),   # guidance 3.5: picked from 2.0/3.5/5.0
    "worker": (711047, f"Gameplay screenshot, medium close-up of {WORKER}, standing in a dim service corridor lit by a "
                       f"teal emergency lamp, third-person game, stylised realism"),
    "control_room": (711059, f"Gameplay screenshot of an original underground control room with banks of old consoles, "
                             f"hazard-orange floor markings, teal status screens, the room seen from its open doorway, "
                             f"{WORKER} standing in the doorway at the edge of the frame, small, seen from behind, "
                             f"third-person game, stylised realism"),
}
STYLE = {"accents": {"hazard_orange": [232, 116, 42], "emergency_teal": [47, 182, 168]},
         "silhouette": "a hooded maintenance worker with a boxy backpack air unit and one orange stripe"}


def silhouette(size=512):
    """White hooded figure with a boxy backpack, on black (simple shapes)."""
    px = bytearray(size * size)
    def fill(pred):
        for y in range(size):
            for x in range(size):
                if pred(x / size, y / size):
                    px[y * size + x] = 255
    fill(lambda x, y: ((x - 0.5) / 0.09) ** 2 + ((y - 0.2) / 0.11) ** 2 <= 1)          # hooded head
    fill(lambda x, y: 0.36 <= x <= 0.64 and 0.28 <= y <= 0.62)                      # torso
    fill(lambda x, y: 0.60 <= x <= 0.76 and 0.30 <= y <= 0.55)                      # backpack air unit
    fill(lambda x, y: 0.30 <= x <= 0.36 and 0.30 <= y <= 0.58)                      # arm
    fill(lambda x, y: (0.38 <= x <= 0.48 or 0.52 <= x <= 0.62) and 0.62 <= y <= 0.95)  # legs
    return png.Image(size, size, 1, px)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def model_sha(models_dir, name, subs):
    """Hash the staged file. The bench tree keeps diffusion weights in diffusion_models/, not unet/."""
    if not models_dir:
        return None
    root = Path(models_dir)
    for sub in subs:
        path = root / sub / name
        if path.is_file():
            return sha256(path)
    raise SystemExit(f"{name} is not under {models_dir} in {subs}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--comfy", default="http://127.0.0.1:8188")
    ap.add_argument("--fixture-out", required=True)
    ap.add_argument("--hidden-out", required=True)
    ap.add_argument("--models-dir")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", nargs="+", choices=list(STILLS), help="render just these stills")
    ap.add_argument("--cfg", type=float, help="guidance override for trying renders; write the chosen value to pinned")
    ap.add_argument("--seed-offset", type=int, default=0,
                    help="added to every pinned seed, to try other renders; write the chosen seeds back above")
    a = ap.parse_args()
    fx, hid = Path(a.fixture_out), Path(a.hidden_out)
    (fx / "stills").mkdir(parents=True, exist_ok=True)
    (hid / "graphs").mkdir(parents=True, exist_ok=True)
    client = None if a.dry_run else comfy.Client(a.comfy, timeout=60)
    if client:
        probs = pinned.preflight(client.object_info(), pinned.t2i_graph("x", 1, W, H, "x"))
        if probs:
            sys.exit("preflight failed: " + "; ".join(probs))
    hashes = {}
    for name, (seed, prompt, *still_cfg) in STILLS.items():
        if a.only and name not in a.only:
            continue
        seed += a.seed_offset
        print(f"{name}: seed {seed}")
        g = pinned.t2i_graph(prompt, seed, W, H, f"still_{name}", cfg=a.cfg if a.cfg is not None else (still_cfg[0] if still_cfg else None))
        (hid / "graphs" / f"{name}.api.json").write_text(json.dumps(g, indent=1))
        if client:
            pid, entry, secs = client.run(g)
            if entry["status"].get("status_str") != "success":
                sys.exit(f"{name}: generation failed: {entry['status']}")
            img = png.decode(client.images(entry, "10")[0])
            out = fx / "stills" / f"{name}.png"
            png.write(out, img.rgb())
            hashes[f"stills/{name}.png"] = sha256(out)
            print(f"{name}: {secs:.1f}s")
    png.write(fx / "worker_silhouette.png", silhouette())
    (fx / "style.json").write_text(json.dumps(STYLE, indent=1))
    models = {"comfyui_version": "0.46.3", "custom_nodes": {},
              "models": [{"file": m, "sha256": model_sha(a.models_dir, m, subs)}
                         for m, subs in ((pinned.UNET, ("diffusion_models", "unet")),
                                         (pinned.TEXT_ENCODER, ("text_encoders", "clip")),
                                         (pinned.VAE, ("vae",)))]}
    (fx / "models.json").write_text(json.dumps(models, indent=1))
    (hid / "fixture_hashes.json").write_text(json.dumps(hashes, indent=1))
    print("fixture:", fx)


if __name__ == "__main__":
    main()
