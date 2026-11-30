#!/usr/bin/env python3
"""Self-test driver for comfyui-damage-states: fake ComfyUI -> fixtures -> good and mutated mock workspaces.
Usage: build_mocks.py (writes fixture/, hidden/, good/, mutated/ next to this file)."""
import json, shutil, subprocess, sys, os, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BIG = HERE.parents[2]  # repo root: selftests/big/<bench>/ -> ../../..
sys.path.insert(0, str(BIG / "tools" / "evalkit"))
sys.dont_write_bytecode = True
import fake_comfy, pinned, png  # noqa: E402

PORT = 8231
URL = f"http://127.0.0.1:{PORT}"


def graph(composite=True):
    g = {
        "1": {"class_type": pinned.UNET_LOADER, "inputs": {"unet_name": pinned.UNET, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": pinned.TEXT_ENCODER, "type": pinned.CLIP_TYPE}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": pinned.VAE}},
        "4": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 3.1}},
        "10": {"class_type": "LoadImage", "inputs": {"image": "source.png"}},
        "11": {"class_type": "LoadImageMask", "inputs": {"image": "flood.png", "channel": "red"}},
        "12": {"class_type": "LoadImageMask", "inputs": {"image": "restore.png", "channel": "red"}},
        "20": {"class_type": "CLIPTextEncode", "inputs": {"text": "murky flood water, reflections, floating debris", "clip": ["2", 0]}},
        "21": {"class_type": "CLIPTextEncode", "inputs": {"text": "tide line, silt, peeling paint, fresh repair panels, tape", "clip": ["2", 0]}},
        "22": {"class_type": "CLIPTextEncode", "inputs": {"text": "blurry, text, watermark", "clip": ["2", 0]}},
        "50": {"class_type": "SaveImage", "inputs": {"images": ["10", 0], "filename_prefix": "baseline"}},
    }
    def edit(base_img, mask, pos, k, prefix):
        g[f"{k}0"] = {"class_type": "VAEEncode", "inputs": {"pixels": base_img, "vae": ["3", 0]}}
        g[f"{k}1"] = {"class_type": "SetLatentNoiseMask", "inputs": {"samples": [f"{k}0", 0], "mask": mask}}
        g[f"{k}2"] = {"class_type": "KSampler", "inputs": {"model": ["4", 0], "seed": 1234, "steps": 20, "cfg": 2.5, "sampler_name": "euler",
                      "scheduler": "simple", "positive": pos, "negative": ["22", 0], "latent_image": [f"{k}1", 0], "denoise": 0.8}}
        g[f"{k}3"] = {"class_type": "VAEDecode", "inputs": {"samples": [f"{k}2", 0], "vae": ["3", 0]}}
        if composite:
            g[f"{k}4"] = {"class_type": "ImageCompositeMasked", "inputs": {"destination": base_img, "source": [f"{k}3", 0], "x": 0, "y": 0,
                          "resize_source": False, "mask": mask}}
            return [f"{k}4", 0]
        return [f"{k}3", 0]
    flooded = edit(["10", 0], ["11", 0], ["20", 0], 3, "flooded")
    dried = edit(flooded, ["11", 0], ["21", 0], 4, "dried")
    restored = edit(dried, ["12", 0], ["21", 0], 6, "restored")
    g["51"] = {"class_type": "SaveImage", "inputs": {"images": flooded, "filename_prefix": "flooded"}}
    g["52"] = {"class_type": "SaveImage", "inputs": {"images": restored, "filename_prefix": "restored"}}
    params = {"source": ["10", "image"], "flood_mask": ["11", "image"], "restore_mask": ["12", "image"],
              "seed": [["32", "seed"], ["42", "seed"], ["62", "seed"]],
              "strength": [["32", "denoise"], ["42", "denoise"], ["62", "denoise"]], "default_strength": 0.8,
              "outputs": {"baseline": "50", "flooded": "51", "restored": "52"}}
    ui = {"nodes": [{"id": int(k), "type": v["class_type"]} for k, v in g.items()], "links": [], "version": 0.4}
    return g, params, ui


def make(name, composite, check_first, fixture):
    ws = HERE / name
    shutil.rmtree(ws, ignore_errors=True)
    shutil.copytree(HERE / "template", ws)
    shutil.copytree(fixture, ws / "fixture")
    (ws / "workflow").mkdir(parents=True, exist_ok=True)   # git keeps no empty template/workflow/
    g, params, ui = graph(composite)
    (ws / "workflow" / "damage.api.json").write_text(json.dumps(g, indent=1))
    (ws / "workflow" / "params.json").write_text(json.dumps(params, indent=1))
    (ws / "workflow" / "damage.ui.json").write_text(json.dumps(ui, indent=1))
    if not check_first:
        p = ws / "bench" / "render.py"
        p.write_text(p.read_text().replace("CHECK_FIRST = True", "CHECK_FIRST = False"))
    env = {**os.environ, "COMFY_URL": URL, "BUILDFLEET_LOCAL": "1"}
    for e in ("station", "greenhouse"):
        subprocess.run(["bash", "bench/run.sh", "render", f"fixture/sources/{e}.png", f"fixture/masks/{e}_flood.png",
                        f"fixture/masks/{e}_restore.png", "1234", f"outputs/{e}"], cwd=ws, env=env, check=True)
    subprocess.run(["bash", "bench/run.sh", "render", "fixture/sources/station.png", "fixture/masks/station_flood.png",
                    "fixture/masks/station_restore.png", "1234", "outputs/station_repeat"], cwd=ws, env=env, check=True)
    for f in ("baseline.png", "restored.png"):
        (ws / "outputs" / "station_repeat" / f).unlink()
    (ws / "manifest.json").write_text(json.dumps({"comfyui_version": "fake", "nodes": sorted({n["class_type"] for n in g.values()}),
        "models": pinned.MODELS, "seeds": [1234], "strength": 0.8, "timings_s": {"model_load": 0, "per_run": [1, 1, 1]},
        "peak_vram_mb": 0, "repeat_mad": 0.0, "note": "mock: measured nothing real"}, indent=1))
    ids = ["api-graph-valid", "baseline-matches", "containment", "visible-change", "second-environment", "seed-repeat",
           "missing-input", "measurements"]
    (ws / "bench" / "results.json").write_text(json.dumps({"checks": [{"id": i, "status": "pass", "evidence": "", "note": ""} for i in ids]}))
    (ws / "bench" / "REPORT.md").write_text(f"# Mock {name}\nSelf-test candidate against a fake ComfyUI.\n")


if __name__ == "__main__":
    tmp = Path(tempfile.mkdtemp(prefix="fakecomfy-"))
    srv = fake_comfy.serve(PORT, tmp / "in", tmp / "out", pinned.MODELS)
    fx, hid = HERE / "fixture", HERE / "hidden"
    shutil.rmtree(fx, ignore_errors=True); shutil.rmtree(hid, ignore_errors=True)
    subprocess.run([sys.executable, "-B", str(BIG / "benchmarks" / "comfyui-damage-states" / "evaluator" / "make_fixtures.py"),
                    "--comfy", URL, "--fixture-out", str(fx), "--hidden-out", str(hid)], check=True)
    make("good", composite=True, check_first=True, fixture=fx)
    make("mutated", composite=False, check_first=False, fixture=fx)
    srv.shutdown()
    shutil.rmtree(tmp)
    print("built good/ and mutated/")
