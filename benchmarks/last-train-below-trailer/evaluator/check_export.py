#!/usr/bin/env python3
"""Deterministic export checks for last-train-below-trailer (evaluator-only). Reads files; runs no candidate code.

  check_export.py WORKSPACE [--out report.json]

Uses ffprobe (from the evaluator's own ffmpeg) on out/trailer.mp4, and parses out/captions.srt and out/shots.json.
Covers only what can be checked without people: format, frame count, audio, caption and shot-list validity, beat
order and timing windows. Story, pacing, continuity and the comedy beat stay with the blind review.
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools" / "evalkit"))
import sandbox as sb  # noqa: E402  (safe_read only; no candidate code is run)

FPS, FRAMES, W, H = 24, 1080, 1920, 1080
BEATS = {1: (0, 8), 2: (8, 18), 3: (18, 32), 4: (32, 40), 5: (40, 45)}
SRT_TIME = re.compile(r"(\d\d):(\d\d):(\d\d)[,.](\d{3})\s*-->\s*(\d\d):(\d\d):(\d\d)[,.](\d{3})")


def probe(path):
    if not shutil.which("ffprobe"):
        return None, "ffprobe not available"
    p = sb.run_capped(["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", str(path)],
                      timeout=300, text=True)
    if p.returncode != 0:
        return None, p.stderr[-300:]
    return json.loads(p.stdout), None


def check_video(ws):
    r = {}
    f = Path(ws) / "out" / "trailer.mp4"
    try:
        f = sb.check_regular(ws, f)  # no symlink anywhere on the path, regular file: ffprobe here runs on the host
    except (OSError, ValueError):
        return {"error": "out/trailer.mp4 missing, not a regular file, or reached through a symlink"}
    info, err = probe(f)
    if info is None:
        return {"error": err}
    v = [s for s in info["streams"] if s.get("codec_type") == "video"]
    a = [s for s in info["streams"] if s.get("codec_type") == "audio"]
    if not v:
        return {"error": "no video stream"}
    v = v[0]
    num, den = (int(x) for x in v.get("r_frame_rate", "0/1").split("/"))
    frames = int(v.get("nb_read_frames") or v.get("nb_frames") or 0)
    r["video-format"] = v.get("codec_name") == "h264" and (v.get("width"), v.get("height")) == (W, H) and den and num / den == FPS
    r["duration-frames"] = abs(frames - FRAMES) <= 1
    r["audio-present"] = bool(a) and a[0].get("codec_name") == "aac" and int(a[0].get("channels", 0)) == 2
    r["measured"] = {"codec": v.get("codec_name"), "size": [v.get("width"), v.get("height")], "fps": f"{num}/{den}",
                     "frames": frames, "audio": [s.get("codec_name") for s in a]}
    return r


def parse_srt(text):
    cues = []
    for block in re.split(r"\n\s*\n", text.strip().replace("\r\n", "\n")):
        m = SRT_TIME.search(block)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        t0 = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        t1 = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        body = block[m.end():].strip()
        cues.append((t0, t1, body))
    return cues


def check_captions(ws):
    try:
        cues = parse_srt(sb.safe_read(ws, Path(ws) / "out" / "captions.srt"))
    except OSError as e:
        return {"captions-valid": False, "error": str(e)}
    ok = bool(cues) and all(0 <= a < b <= 45.0 and body for a, b, body in cues) and \
        all(cues[i][1] <= cues[i + 1][0] for i in range(len(cues) - 1))
    return {"captions-valid": ok, "cues": len(cues)}


def check_shots(ws):
    try:
        shots = json.loads(sb.safe_read(ws, Path(ws) / "out" / "shots.json"))
        shots = sorted(shots, key=lambda s: s["start_s"])
        assert shots and all(isinstance(s["beat"], int) and s["end_s"] > s["start_s"] for s in shots)
    except (OSError, ValueError, KeyError, TypeError, AssertionError) as e:
        return {"shots-cover-timeline": False, "beats-in-order": False, "error": f"{type(e).__name__} {e}"}
    cover = abs(shots[0]["start_s"]) < 1e-6 and abs(shots[-1]["end_s"] - 45.0) <= 1 / FPS and \
        all(abs(shots[i]["end_s"] - shots[i + 1]["start_s"]) <= 1 / FPS for i in range(len(shots) - 1))
    beats = [s["beat"] for s in shots]
    order = beats == sorted(beats) and set(beats) == set(BEATS) and all(
        BEATS[s["beat"]][0] - 0.5 <= s["start_s"] and s["end_s"] <= BEATS[s["beat"]][1] + 0.5 for s in shots)
    gen_ok = all(s.get("model") and s.get("seed") is not None for s in shots if s.get("kind") == "generated")
    return {"shots-cover-timeline": cover and gen_ok, "beats-in-order": order, "shots": len(shots)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace")
    ap.add_argument("--out")
    a = ap.parse_args()
    rep = {"video": check_video(a.workspace), "captions": check_captions(a.workspace), "shots": check_shots(a.workspace)}
    flat = {k: v for part in rep.values() for k, v in part.items() if isinstance(v, bool)}
    rep["passed"] = sorted(k for k, v in flat.items() if v)
    rep["failed"] = sorted(k for k, v in flat.items() if not v)
    text = json.dumps(rep, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
