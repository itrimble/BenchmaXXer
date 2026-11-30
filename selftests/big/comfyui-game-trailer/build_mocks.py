#!/usr/bin/env python3
"""Self-test driver for comfyui-game-trailer: fake ComfyUI -> fixtures -> good and mutated mock workspaces."""
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BIG = HERE.parents[2]  # repo root: selftests/big/<bench>/ -> ../../..
sys.path.insert(0, str(BIG / "tools" / "evalkit"))
sys.dont_write_bytecode = True
import fake_comfy, pinned  # noqa: E402

PORT = 8241
URL = f"http://127.0.0.1:{PORT}"
BRIEF = {"platform": "wide establishing shot, small worker figure, teal emergency light",
         "worker": "close-up of the hooded worker, orange stripe on the backpack air unit",
         "control_room": "control room reveal, orange hazard markings, worker at the doorway"}


def graph(scale):
    g = {"1": {"class_type": pinned.UNET_LOADER, "inputs": {"unet_name": pinned.UNET, "weight_dtype": "default"}},
         "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": pinned.TEXT_ENCODER, "type": pinned.CLIP_TYPE}},
         "3": {"class_type": "VAELoader", "inputs": {"vae_name": pinned.VAE}},
         "4": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 3.1}},
         "5": {"class_type": "CLIPTextEncode", "inputs": {"text": "blurry, text, watermark", "clip": ["2", 0]}}}
    params = {"images": {}, "seed": [], "outputs": {}}
    for k, (name, brief) in enumerate(BRIEF.items(), start=1):
        b = 10 * k
        g[f"{b}"] = {"class_type": "LoadImage", "inputs": {"image": f"{name}.png"}}
        src = [f"{b}", 0]
        if scale:
            g[f"{b}9"] = {"class_type": "ImageScale", "inputs": {"image": src, "upscale_method": "nearest-exact",
                          "width": 1024, "height": 576, "crop": "disabled"}}
            src = [f"{b}9", 0]
        g[f"{b + 1}"] = {"class_type": "CLIPTextEncode", "inputs": {"text": f"teaser frame, The Last Shift style, {brief}", "clip": ["2", 0]}}
        g[f"{b + 2}"] = {"class_type": "VAEEncode", "inputs": {"pixels": src, "vae": ["3", 0]}}
        g[f"{b + 3}"] = {"class_type": "KSampler", "inputs": {"model": ["4", 0], "seed": 101, "steps": 20, "cfg": 2.5,
                         "sampler_name": "euler", "scheduler": "simple", "positive": [f"{b + 1}", 0], "negative": ["5", 0],
                         "latent_image": [f"{b + 2}", 0], "denoise": 0.1}}
        g[f"{b + 4}"] = {"class_type": "VAEDecode", "inputs": {"samples": [f"{b + 3}", 0], "vae": ["3", 0]}}
        g[f"{b + 5}"] = {"class_type": "SaveImage", "inputs": {"images": [f"{b + 4}", 0], "filename_prefix": f"shot_{k}"}}
        params["images"][name] = [f"{b}", "image"]
        params["seed"].append([f"{b + 3}", "seed"])
        params["outputs"][f"shot_{k}"] = f"{b + 5}"
    ui = {"nodes": [{"id": int(k), "type": v["class_type"]} for k, v in g.items()], "links": [], "version": 0.4}
    return g, params, ui


def make(name, scale, check_first, fixture):
    ws = HERE / name
    shutil.rmtree(ws, ignore_errors=True)
    shutil.copytree(HERE / "template", ws)
    shutil.copytree(fixture, ws / "fixture")
    (ws / "workflow").mkdir(parents=True, exist_ok=True)   # git keeps no empty template/workflow/
    g, params, ui = graph(scale)
    for fn, obj in (("teaser.api.json", g), ("params.json", params), ("teaser.ui.json", ui)):
        (ws / "workflow" / fn).write_text(json.dumps(obj, indent=1))
    if not check_first:
        p = ws / "bench" / "render.py"
        p.write_text(p.read_text().replace("CHECK_FIRST = True", "CHECK_FIRST = False"))
    env = {**os.environ, "COMFY_URL": URL}
    for s in (101, 202, 303):
        subprocess.run(["bash", "bench/run.sh", "render", str(s), f"outputs/seed_{s}", "fixture/stills"], cwd=ws, env=env, check=True)
    subprocess.run(["bash", "bench/run.sh", "render", "101", "outputs/repeat_101", "fixture/stills"], cwd=ws, env=env, check=True)
    (ws / "manifest.json").write_text(json.dumps({"comfyui_version": "fake", "nodes": sorted({n["class_type"] for n in g.values()}),
        "models": pinned.MODELS, "seeds": [101, 202, 303], "timings_s": {"model_load": 0, "per_shot": [1, 1, 1]},
        "peak_vram_mb": 0, "repeat_mad": 0.0, "note": "mock: nothing real measured"}, indent=1))
    ids = ["api-graph-valid", "three-seeds", "seed-repeat", "accents-kept", "derived-from-stills", "missing-reference", "measurements"]
    (ws / "bench" / "results.json").write_text(json.dumps({"checks": [{"id": i, "status": "pass", "evidence": "", "note": ""} for i in ids]}))
    (ws / "bench" / "REPORT.md").write_text(f"# Mock {name}\nSelf-test candidate against a fake ComfyUI.\n")


if __name__ == "__main__":
    tmp = Path(tempfile.mkdtemp(prefix="fakecomfy-"))
    srv = fake_comfy.serve(PORT, tmp / "in", tmp / "out", pinned.MODELS)
    fx, hid = HERE / "fixture", HERE / "hidden"
    shutil.rmtree(fx, ignore_errors=True); shutil.rmtree(hid, ignore_errors=True)
    subprocess.run([sys.executable, "-B", str(BIG / "benchmarks" / "comfyui-game-trailer" / "evaluator" / "make_fixtures.py"),
                    "--comfy", URL, "--fixture-out", str(fx), "--hidden-out", str(hid)], check=True)
    make("good", scale=False, check_first=True, fixture=fx)
    make("mutated", scale=True, check_first=False, fixture=fx)
    srv.shutdown()
    shutil.rmtree(tmp)
    print("built good/ and mutated/")
