#!/usr/bin/env python3
"""Make the comfyui-damage-states fixtures on the GPU host (evaluator-only).

Generates the source images with the pinned text-to-image graph through the host's ComfyUI API (fixed prompts and
seeds) and draws the masks programmatically. Writes the candidate fixture (station + greenhouse) and the hidden
third environment separately.

  make_fixtures.py --comfy http://127.0.0.1:8188 --fixture-out FIXTURE_DIR --hidden-out HIDDEN_DIR [--models-dir D]
  make_fixtures.py --dry-run --fixture-out DIR --hidden-out DIR     (writes the graphs it would queue, no API calls)

Re-running with the same host, models and settings should reproduce the images closely but not necessarily
bit-for-bit (GPU kernels); the hashes of what was generated are written to HIDDEN_DIR/fixture_hashes.json and the
run receipt should cite them.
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

W, H = 1024, 768
# Seeds picked by Ian from bf16 test renders, 28 Nov: station 411017 (blank sign prompt), greenhouse 520023, foundry
# 631029. Renders are close to, not bit-for-bit, what a rerun gives: the frozen files are the ones reviewed.
ENVS = {
    "station": {"seed": 411017, "hidden": False,
                "prompt": "Wide shot of an original underground metro station platform, tiled walls, two arched tunnels, "
                          "a plain amber sign panel with no lettering above the platform edge, bench, ticket gate, sodium lamps, "
                          "worn concrete floor, game environment concept art, clean readable architecture",
                "flood": [(0.0, 0.60, 1.0, 1.0)], "restore": [(0.06, 0.12, 0.30, 0.55), (0.70, 0.12, 0.94, 0.55)]},
    "greenhouse": {"seed": 520023, "hidden": False,
                   "prompt": "Interior of an original underground hydroponics lab, rows of grow racks under violet "
                             "grow lights, a painted green wall sign with a leaf icon, pipes along the ceiling, steel "
                             "grating floor, game environment concept art, clean readable architecture",
                   "flood": [(0.0, 0.55, 1.0, 1.0)], "restore": [(0.35, 0.10, 0.65, 0.45)]},
    "foundry": {"seed": 631029, "hidden": True,
                "prompt": "Interior of an original underground maintenance foundry, a crane gantry, stacked crates, a "
                          "yellow hazard-striped doorway with a stencilled bay number, workbenches, caged wall lamps, "
                          "game environment concept art, clean readable architecture",
                "flood": [(0.0, 0.70, 1.0, 1.0)], "restore": [(0.10, 0.20, 0.40, 0.60), (0.60, 0.30, 0.80, 0.50)]},
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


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
    ap.add_argument("--models-dir", help="ComfyUI models folder, to record model SHA-256 in models.json")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", nargs="+", choices=list(ENVS), help="render just these environments")
    ap.add_argument("--seed-offset", type=int, default=0,
                    help="added to every pinned seed, to try other renders; write the chosen seeds back above")
    a = ap.parse_args()
    fx, hid = Path(a.fixture_out), Path(a.hidden_out)
    for d in (fx / "sources", fx / "masks", hid / "sources", hid / "masks", hid / "graphs"):
        d.mkdir(parents=True, exist_ok=True)
    client = None if a.dry_run else comfy.Client(a.comfy, timeout=60)
    if client:
        info = client.object_info()
        probs = pinned.preflight(info, pinned.t2i_graph("x", 1, W, H, "x"))
        if probs:
            sys.exit("preflight failed: " + "; ".join(probs))
    hashes = {}
    for name, e in ENVS.items():
        if a.only and name not in a.only:
            continue
        root = hid if e["hidden"] else fx
        print(f"{name}: seed {e['seed'] + a.seed_offset}")
        graph = pinned.t2i_graph(e["prompt"], e["seed"] + a.seed_offset, W, H, f"fixture_{name}")
        (hid / "graphs" / f"{name}.api.json").write_text(json.dumps(graph, indent=1))
        for kind in ("flood", "restore"):
            p = root / "masks" / f"{name}_{kind}.png"
            png.write(p, pinned.draw_mask(W, H, e[kind]))
            hashes[str(p.relative_to(root.parent))] = sha256(p)
        if client:
            pid, entry, secs = client.run(graph)
            if entry["status"].get("status_str") != "success":
                sys.exit(f"{name}: generation failed: {entry['status']}")
            data = client.images(entry, "10")[0]
            img = png.decode(data)
            if (img.width, img.height) != (W, H):
                sys.exit(f"{name}: got {img.width}x{img.height}")
            out = root / "sources" / f"{name}.png"
            png.write(out, img.rgb())          # re-encode: drops ComfyUI's embedded prompt from the fixture
            hashes[str(out.relative_to(root.parent))] = sha256(out)
            print(f"{name}: {secs:.1f}s")
    models = {"comfyui_version": "0.46.3", "custom_nodes": {},
              "models": [{"file": m, "sha256": model_sha(a.models_dir, m, subs)}
                         for m, subs in ((pinned.UNET, ("diffusion_models", "unet")),
                                         (pinned.TEXT_ENCODER, ("text_encoders", "clip")),
                                         (pinned.VAE, ("vae",)))]}
    (fx / "models.json").write_text(json.dumps(models, indent=1))
    (hid / "fixture_hashes.json").write_text(json.dumps(hashes, indent=1))
    print("fixture:", fx, "hidden:", hid)


if __name__ == "__main__":
    main()
