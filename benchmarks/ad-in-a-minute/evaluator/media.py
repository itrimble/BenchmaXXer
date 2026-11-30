"""Media measurements for the ad-in-a-minute scorer (stdlib + ffmpeg run through benchlib.tool)."""
import array
import math
import re

import benchlib as bl

FPS = 30
CODES = {"capture_a.mp4": 60, "capture_b.mp4": 140, "capture_c.mp4": 220}
DARK, BRIGHT = 40, 215
BAND = (0, 560, 1280, 140)          # x, y, w, h of the caption band


def frames(ws, mp4, crop, pix="rgb24"):
    """Decode every frame on a 30 fps grid, cropped; returns list of bytes per frame."""
    x, y, w, h = crop
    bpp = 3 if pix == "rgb24" else 1
    code, out, err = bl.tool(ws, ["ffmpeg", "-v", "error", "-i", str(mp4), "-an", "-sn", "-vf",
                                  f"fps={FPS},crop={w}:{h}:{x}:{y}", "-f", "rawvideo", "-pix_fmt", pix, "-"], timeout=600)
    size = w * h * bpp
    if code != 0 or not out:
        return []
    return [out[i:i + size] for i in range(0, len(out) - size + 1, size)]


def mean_rgb(fr):
    n = len(fr) // 3
    return (sum(fr[0::3]) / n, sum(fr[1::3]) / n, sum(fr[2::3]) / n)


def luma(rgb):
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


_KEEP_DARK = bytes(range(DARK, 256))
_KEEP_BRIGHT = bytes(range(0, BRIGHT + 1))


def band_stats(fr):
    n = len(fr)
    return len(fr.translate(None, _KEEP_DARK)) / n, len(fr.translate(None, _KEEP_BRIGHT)) / n


def classify(patch, center):
    """('card', None) | (source name, source seconds) | (None, None)."""
    p, c = mean_rgb(patch), mean_rgb(center)
    if max(p) < 50 and max(p) - min(p) < 20 and c[0] > 180:
        return "card", None
    if abs(p[2] - 128) <= 30:
        src = min(CODES, key=lambda k: abs(CODES[k] - p[0]))
        if abs(CODES[src] - p[0]) <= 30:
            return src, (p[1] - 20.0) / 20.0
    return None, None


def matches(cls, shot, frame_idx):
    src, t = cls
    if shot.get("card"):
        return src == "card"
    if src != shot["source"]:
        return False
    want = shot["in_s"] + frame_idx / FPS - shot["start_s"]
    return abs(t - want) <= 0.25


def shot_frames(shot):
    return round(shot["start_s"] * FPS), round(shot["end_s"] * FPS)


def parse_srt(text):
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        lines = block.strip().split("\n")
        for i, line in enumerate(lines):
            m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", line.strip())
            if m:
                g = [int(v) for v in m.groups()]
                s = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
                e = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
                body = " ".join(x.strip() for x in lines[i + 1:] if x.strip())
                cues.append({"start_s": s, "end_s": e, "text": re.sub(r"<[^>]+>", "", body)})
                break
    return cues


def norm(text):
    return " ".join(text.replace("\\N", " ").split())


def compare_cues(got, want, tol=0.035):
    ok = 0
    notes = []
    for i, w in enumerate(want):
        if i >= len(got):
            notes.append(f"caption {i + 1} missing")
            continue
        g = got[i]
        good = norm(g["text"]) == norm(w["text"]) and abs(g["start_s"] - w["start_s"]) <= tol and abs(g["end_s"] - w["end_s"]) <= tol
        ok += good
        if not good:
            notes.append(f"caption {i + 1}: got {g['start_s']:.3f}-{g['end_s']:.3f} {g['text']!r}")
    if len(got) != len(want):
        notes.append(f"{len(got)} cues, want {len(want)}")
        ok = min(ok, len(want) - 1) if len(got) > len(want) else ok
    return ok / max(1, len(want)), notes


def envelope(ws, mp4, afilter, win=0.02):
    """RMS level in dBFS per window of the mono mix after afilter."""
    code, out, _ = bl.tool(ws, ["ffmpeg", "-v", "error", "-i", str(mp4), "-vn", "-sn", "-af",
                                f"aresample=48000,pan=mono|c0=0.5*c0+0.5*c1,{afilter}", "-f", "s16le", "-ac", "1", "-"])
    if code != 0:
        return []
    a = array.array("h")
    a.frombytes(out[: len(out) // 2 * 2])
    n = int(48000 * win)
    env = []
    for i in range(0, len(a) - n + 1, n):
        seg = a[i:i + n]
        p = sum(v * v for v in seg) / n
        env.append(10 * math.log10(p / (32768.0 ** 2)) if p > 0 else -120.0)
    return env


def level(env, t0, t1, win=0.02):
    i0, i1 = max(0, int(t0 / win)), min(len(env), int(t1 / win))
    if i1 <= i0:
        return None
    p = sum(10 ** (v / 10) for v in env[i0:i1]) / (i1 - i0)
    return 10 * math.log10(p) if p > 0 else -120.0
