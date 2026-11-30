#!/usr/bin/env python3
"""Stage 2 of the noisy-subtitles fixture: place the synthesised lines, add arcade noise, write the clip, the
simulated draft transcript and the evaluator truth. Deterministic given the line WAVs (stdlib + ffmpeg).

Usage: make_fixture.py LINES_DIR OUT_DIR
Writes, for clip in {public, hidden}:
  OUT_DIR/<clip>/candidate/{clip.mp4, draft.json, glossary.json, speakers.json}   (public/candidate -> fixture/)
  OUT_DIR/<clip>/truth.json                                                       (evaluator only)
"""
import array
import hashlib
import json
import math
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import wave

HERE = Path(__file__).resolve().parent
SCRIPT = json.loads((HERE / "script.json").read_text())
SR = 48000
SNR_DB = 3.0
SPK = {"MIRA": "spk0", "OTTO": "spk1", "ANNOUNCER": "spk2"}
SUBS = {"to": "two", "for": "four", "the": "a", "is": "his", "on": "in", "this": "the", "it": "at", "you": "ya"}


def tokens(text):
    return [t for t in re.sub(r"[^a-z' ]", " ", text.lower().replace("-", " ")).split() if t.strip("'")]


def read_wav(path):
    with wave.open(str(path)) as w:
        assert w.getframerate() == SR and w.getnchannels() == 1 and w.getsampwidth() == 2, path
        a = array.array("h")
        a.frombytes(w.readframes(w.getnframes()))
    return a


def trim(a, thr=300, pad=480):
    idx = [i for i in range(0, len(a), 48) if abs(a[i]) > thr]
    if not idx:
        return a
    return a[max(0, idx[0] - pad): min(len(a), idx[-1] + pad)]


def rms(a, spans=None):
    spans = spans or [(0, len(a))]
    tot = n = 0
    for s, e in spans:
        for v in a[s:e]:
            tot += v * v
        n += e - s
    return math.sqrt(tot / max(1, n))


def noise(seconds, seed, path):
    expr = ("0.25*sin(2*PI*2400*t)*lt(mod(t\\,0.73)\\,0.06)+0.2*sin(2*PI*3100*t)*lt(mod(t+0.3\\,1.37)\\,0.05)"
            "+0.12*sin(2*PI*880*t)*lt(mod(t+0.5\\,2.9)\\,0.12)+0.05*sin(2*PI*60*t)")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"anoisesrc=color=pink:amplitude=0.4:seed={seed}:sample_rate={SR}:d={seconds}",
                    "-f", "lavfi", "-i", f"aevalsrc='{expr}':s={SR}:d={seconds}", "-filter_complex",
                    "[0][1]amix=inputs=2:normalize=0", "-ac", "1", "-c:a", "pcm_s16le", str(path)], check=True)
    return read_wav(path)


def draft(lines, spec, rng):
    conf_map = SCRIPT["draft_confusions"]
    words = []
    for n, ln in enumerate(lines, 1):
        spk = ln["speaker"]
        if n in spec["flip_lines"]:
            spk = {"MIRA": "OTTO", "OTTO": "MIRA"}.get(spk, spk)
        out = []
        for i, t in enumerate(tokens(ln["text"])):
            if t in conf_map:
                out += [(w, round(rng.uniform(0.3, 0.6), 2)) for w in conf_map[t].split()]
            elif i > 0 and len(t) <= 4 and rng.random() < 0.04:
                continue
            elif t in SUBS and rng.random() < 0.15:
                out.append((SUBS[t], round(rng.uniform(0.4, 0.7), 2)))
            else:
                if rng.random() < 0.02:
                    out.append(("uh", round(rng.uniform(0.3, 0.5), 2)))
                out.append((t, round(rng.uniform(0.82, 0.99), 2)))
        weights = [len(w) + 1 for w, _ in out]
        span, t0 = ln["end"] - ln["start"], ln["start"]
        acc = 0
        for (w, c), wt in zip(out, weights):
            s = t0 + span * acc / sum(weights)
            acc += wt
            e = t0 + span * acc / sum(weights)
            j = rng.uniform(-0.04, 0.04)
            words.append({"w": w, "start": round(s + spec["offset_s"] + j, 2), "end": round(e + spec["offset_s"] + j - 0.03, 2),
                          "conf": c, "spk": SPK[spk]})
    for a, b in zip(words, words[1:]):           # keep the draft monotonic and non-negative
        b["start"] = max(b["start"], a["start"] + 0.01)
        b["end"] = max(b["end"], b["start"] + 0.05)
    for w in words:
        w["start"], w["end"] = max(0.0, w["start"]), max(0.05, w["end"])
    return words


def wer(ref, hyp):
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
    return d[len(hyp)] / max(1, len(ref))


def build(clip, spec, lines_dir, out):
    rng = random.Random(spec["seed"])
    t, placed, chunks = 1.5, [], []
    for n, (spk, text) in enumerate(spec["lines"], 1):
        a = trim(read_wav(lines_dir / f"{clip}_{n:02d}.wav"))
        start = round(t, 3)
        placed.append({"n": n, "speaker": spk, "text": text, "start": start, "end": round(start + len(a) / SR, 3)})
        chunks.append((int(start * SR), a))
        t = start + len(a) / SR + rng.uniform(0.5, 1.4)
    total = placed[-1]["end"] + 1.5
    speech = array.array("h", bytes(2 * int(total * SR)))
    for s, a in chunks:
        speech[s:s + len(a)] = a
    with tempfile.TemporaryDirectory() as tmp:
        nz = noise(round(total, 3), spec["seed"], Path(tmp) / "noise.wav")[: len(speech)]
        spans = [(s, s + len(a)) for s, a in chunks]
        gain = rms(speech, spans) / (rms(nz) * 10 ** (SNR_DB / 20))
        mix = array.array("h", (max(-32767, min(32767, int(s + gain * v))) for s, v in zip(speech, nz)))
        peak = max(1, max(abs(v) for v in mix))
        if peak > 30000:
            mix = array.array("h", (int(v * 30000 / peak) for v in mix))
        wav = Path(tmp) / "mix.wav"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(mix.tobytes())
        cand = out / clip / "candidate"
        cand.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x203048:s=1280x720:r=30:d={total}",
                        "-f", "lavfi", "-i", f"testsrc2=s=640x360:r=30:d={total}", "-i", str(wav), "-filter_complex",
                        "[0][1]overlay=x='320+240*sin(2*PI*t/7)':y=180,format=yuv420p[v]", "-map", "[v]", "-map", "2:a",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
                        "-ac", "2", "-t", str(total), str(cand / "clip.mp4")], check=True)
    words = draft(placed, spec, rng)
    (cand / "draft.json").write_text(json.dumps({"engine": "draft ASR (simulated)", "words": words}, indent=1) + "\n")
    (cand / "glossary.json").write_text(json.dumps(SCRIPT["glossary"], indent=1) + "\n")
    (cand / "speakers.json").write_text(json.dumps({v: k for k, v in SPK.items()}, indent=1) + "\n")
    ref = [t for ln in placed for t in tokens(ln["text"])]
    hyp = [w["w"] for w in words]
    flips = set(spec["flip_lines"])
    inv = {v: k for k, v in SCRIPT["draft_confusions"].items()}
    fixed = " ".join(hyp)
    for bad, good in sorted(inv.items(), key=lambda kv: -len(kv[0])):
        fixed = re.sub(rf"\b{bad}\b", good, fixed)
    truth = {"clip": clip, "duration_s": round(total, 3), "lines": placed, "draft_wer": round(wer(ref, hyp), 4),
             "names_fixed_wer": round(wer(ref, fixed.split()), 4),
             "draft_speaker_acc": round(1 - len(flips) / len(placed), 4), "offset_s": spec["offset_s"],
             "clip_sha256": hashlib.sha256((cand / "clip.mp4").read_bytes()).hexdigest()}
    (out / clip / "truth.json").write_text(json.dumps(truth, indent=1) + "\n")
    print(clip, "duration", truth["duration_s"], "draft WER", truth["draft_wer"], "after name fixes", truth["names_fixed_wer"])


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    lines_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
    for clip, spec in SCRIPT["clips"].items():
        build(clip, spec, lines_dir, out)


if __name__ == "__main__":
    main()
