#!/usr/bin/env python3
"""Stage 1 of the noisy-subtitles fixture: synthesise every script line to its own WAV.

Usage: make_speech.py LINES_DIR [--model-dir DIR]   real speech with Kokoro on CPU (a host with the fleet-ai venv)
       make_speech.py LINES_DIR --stub                 speech-like stand-ins (ffmpeg only) for scorer self-tests

Writes LINES_DIR/<clip>_<nn>.wav (48 kHz mono s16) for clip in {public, hidden} and nn = 01.. and
LINES_DIR/speech.json recording the engine, voices and versions. Kokoro mode expects the `kokoro` Python package
(KPipeline, 24 kHz output) and ffmpeg for resampling; it runs offline once the model is cached. Record the model
file hash in speech.json and in the run receipt. Stage 2 (make_fixture.py) is identical for both modes.
"""
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SCRIPT = json.loads((HERE / "script.json").read_text())


def stub(text, f0, path):
    words = len(text.split())
    dur = round(0.32 * words + 0.3, 2)
    # harmonic buzz with a 4 Hz syllable envelope and a slow pitch wobble; not intelligible, only speech-shaped
    expr = (f"(0.30*sin(2*PI*{f0}*t+0.8*sin(2*PI*3*t))+0.18*sin(4*PI*{f0}*t)+0.10*sin(6*PI*{f0}*t)+0.06*sin(10*PI*{f0}*t))"
            f"*(0.55-0.45*cos(2*PI*4.2*t))*min(1,t/0.05)*min(1,({dur}-t)/0.05)")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=48000:d={dur}",
                    "-c:a", "pcm_s16le", "-ac", "1", str(path)], check=True)


def sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def kokoro_all(out, model_dir):
    """Every line on CPU from the local weights (the same loading as scripts/gen-vo.py), nothing fetched.

    Each voice uses its own language's G2P: the first letter of the voice name (a = American, b = British).
    Returns the speech.json record: package versions and the SHA-256 of the model and of each voice file."""
    import os
    os.environ["CUDA_VISIBLE_DEVICES"] = ""   # before torch: ROCm reports itself as CUDA, and the GPU is the bench's
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    import array
    import wave
    import torch
    import kokoro
    from kokoro import KPipeline
    from kokoro.model import KModel
    root = Path(model_dir).expanduser()
    torch.set_default_device("cpu")
    model = KModel(repo_id="hexgrad/Kokoro-82M", config=str(root / "config.json"),
                   model=str(root / "kokoro-v1_0.pth")).to("cpu").eval()
    pipes = {}
    for clip, spec in SCRIPT["clips"].items():
        for n, (spk, text) in enumerate(spec["lines"], 1):
            voice = root / "voices" / f"{SCRIPT['voices'][spk]}.pt"
            lang = voice.name[0]
            if lang not in pipes:
                pipes[lang] = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M", model=model, device="cpu")
            chunks = [r.audio.detach().cpu().numpy() for r in pipes[lang](text, voice=str(voice), speed=1.0)
                      if r.audio is not None]
            if not chunks:
                raise RuntimeError(f"no audio for {clip} line {n}")
            samples = array.array("h", (max(-32767, min(32767, int(float(x) * 32767))) for c in chunks for x in c))
            raw = out / f"{clip}_{n:02d}.24k.wav"
            with wave.open(str(raw), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(24000)
                w.writeframes(samples.tobytes())
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le",
                            str(out / f"{clip}_{n:02d}.wav")], check=True)
            raw.unlink()
            print(f"{clip}_{n:02d} {spk} ok", flush=True)
    return {"engine": "kokoro", "kokoro": kokoro.__version__, "torch": torch.__version__, "device": "cpu",
            "repo": "hexgrad/Kokoro-82M", "voices": SCRIPT["voices"],
            "model_sha256": sha256(root / "kokoro-v1_0.pth"), "config_sha256": sha256(root / "config.json"),
            "voice_sha256": {v: sha256(root / "voices" / f"{v}.pt") for v in sorted(set(SCRIPT["voices"].values()))}}


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    if "--stub" in sys.argv:
        for clip, spec in SCRIPT["clips"].items():
            for n, (spk, text) in enumerate(spec["lines"], 1):
                stub(text, SCRIPT["stub_f0"][spk], out / f"{clip}_{n:02d}.wav")
        meta = {"engine": "stub", "note": "speech-shaped tones; not intelligible; for scorer self-tests only"}
    else:
        model_dir = sys.argv[sys.argv.index("--model-dir") + 1] if "--model-dir" in sys.argv else "~/models/extras/kokoro-82m"
        meta = kokoro_all(out, model_dir)
    (out / "speech.json").write_text(json.dumps(meta, indent=1) + "\n")


if __name__ == "__main__":
    main()
