"""Reference implementation of the cpp-synth sequencer timing and click track (evaluator-only).

Timing and the click instrument follow task.md exactly (exact rational arithmetic). The other instruments are the
candidate's own design; the simple ones here exist only so the mock candidates can render every pattern.
CLI (mock candidates): reference.py render IN.json OUT_DIR | save IN.json OUT_DIR | render-project FILE OUT_DIR
"""
from fractions import Fraction
import json
import math
import os
import struct
import sys

SR = 44100
SAMPLES_PER_BEAT_MIN = 661500  # 44100 * 60 / 4: samples per sixteenth note at 1 BPM
CLICK_LEN, CLICK_AMP = 64, 0.5


def steps_for(track, bars):
    s = track["steps"]
    if len(s) == 16:
        s = s * bars
    if len(s) != 16 * bars:
        raise ValueError("steps must have 16 or 16*bars characters")
    return s


def bpm_per_bar(pat):
    bpms, cur = [], int(pat["bpm"])
    changes = {int(c["bar"]) + 1: int(c["bpm"]) for c in pat.get("tempo_changes", [])}
    for b in range(int(pat["bars"])):
        cur = changes.get(b, cur)
        bpms.append(cur)
    return bpms


def positions(pat):
    """Start sample of every step 0..16*bars (the last entry is the song length)."""
    acc, pos = Fraction(0), [0]
    for bpm in bpm_per_bar(pat):
        for _ in range(16):
            acc += Fraction(SAMPLES_PER_BEAT_MIN, bpm)
            pos.append(math.floor(acc))
    return pos


def audible_tracks(pat):
    tr = pat["tracks"]
    if any(t.get("solo") for t in tr):
        return [bool(t.get("solo")) for t in tr]
    return [not t.get("mute") for t in tr]


def events(pat):
    bars, pos, aud = int(pat["bars"]), positions(pat), audible_tracks(pat)
    ev = []
    for n in range(16 * bars):
        for ti, t in enumerate(pat["tracks"]):
            if steps_for(t, bars)[n] == "x":
                ev.append({"step": n, "track": ti, "sample": pos[n], "audible": aud[ti]})
    return {"sample_rate": SR, "length_samples": pos[-1], "events": ev}


def voice(instrument, length):
    """Unit-volume waveform of one hit, at most `length` samples."""
    if instrument == "click":
        return [CLICK_AMP] * min(CLICK_LEN, length)
    n = min(length, SR // 2)
    out = []
    for i in range(n):
        t = i / SR
        if instrument == "kick":
            out.append(0.9 * math.sin(2 * math.pi * (50 * t + 60 * (1 - math.exp(-30 * t)) / 30)) * math.exp(-8 * t))
        elif instrument == "snare":
            out.append(0.5 * math.sin(2 * math.pi * 190 * t) * math.exp(-20 * t) +
                       0.4 * (((i * 1103515245 + 12345) >> 8) % 2001 / 1000.0 - 1.0) * math.exp(-15 * t))
        elif instrument == "hat":
            out.append(0.3 * (((i * 22695477 + 1) >> 9) % 2001 / 1000.0 - 1.0) * math.exp(-60 * t))
        else:  # bass
            out.append(0.6 * (2 * ((55 * t) % 1.0) - 1) * math.exp(-4 * t))
    return out


def render(pat):
    info = events(pat)
    n = info["length_samples"]
    mix = [0.0] * n
    for ti, t in enumerate(pat["tracks"]):
        hits = [e for e in info["events"] if e["track"] == ti and e["audible"]]
        for k, e in enumerate(hits):
            end = hits[k + 1]["sample"] if k + 1 < len(hits) else n   # a new hit cuts the previous one (choke)
            w = voice(t["instrument"], end - e["sample"])
            vol = float(t["volume"])
            for i, v in enumerate(w):
                mix[e["sample"] + i] += vol * v
    pcm = []
    for x in mix:
        x = max(-1.0, min(1.0, x))
        y = x * 32767
        pcm.append(int(math.floor(abs(y) + 0.5)) * (1 if y >= 0 else -1))
    return info, pcm


def wav_bytes(pcm):
    data = struct.pack(f"<{len(pcm)}h", *pcm)
    return (b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE" + b"fmt " +
            struct.pack("<IHHIIHH", 16, 1, 1, SR, SR * 2, 2, 16) + b"data" + struct.pack("<I", len(data)) + data)


def write_render(pat, out):
    os.makedirs(out, exist_ok=True)
    info, pcm = render(pat)
    with open(os.path.join(out, "song.wav"), "wb") as f:
        f.write(wav_bytes(pcm))
    with open(os.path.join(out, "events.json"), "w") as f:
        json.dump(info, f)


def main(argv):
    cmd, src, out = argv[1], argv[2], argv[3]
    if cmd == "render":
        write_render(json.load(open(src)), out)
    elif cmd == "save":
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "project.seq"), "w") as f:
            f.write("SEQ1\n" + json.dumps(json.load(open(src)), sort_keys=True))
    elif cmd == "render-project":
        text = open(src).read()
        assert text.startswith("SEQ1\n")
        write_render(json.loads(text[5:]), out)
    else:
        sys.exit("usage: reference.py render|save|render-project SRC OUT_DIR")


if __name__ == "__main__":
    main(sys.argv)
