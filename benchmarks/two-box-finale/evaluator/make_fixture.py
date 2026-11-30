#!/usr/bin/env python3
"""Generate the two-box-finale fixture deterministically (ffmpeg only, no copyrighted material).

Usage: make_fixture.py OUT_DIR            -> captures cap_01..cap_06.mp4, jobs.json (public, seed 1), SHA256SUMS
       make_fixture.py --jobs SEED FILE   -> write a job list only (inputs/jobs_hidden.json was made with seed 2)
Each capture: 1280x720, 30 fps, H.264 + AAC stereo 48 kHz, a moving test pattern on a coloured background and a
64x64 top-left marker whose green channel ramps with source time, so posters and segment starts can be checked
against the source frame.
"""
import hashlib
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys

CAPTURES = [("cap_01.mp4", 12, "0x2F6F9F", 330), ("cap_02.mp4", 16, "0x7A4FA0", 440), ("cap_03.mp4", 20, "0x4F8F3F", 550),
            ("cap_04.mp4", 9, "0x9F6F2F", 660), ("cap_05.mp4", 14, "0x3F4F8F", 770), ("cap_06.mp4", 18, "0x6F2F4F", 880)]
PHRASES = ["Wave three incoming", "Shield at forty percent", "Nice save!", "Reroute power to the lamp",
           "Checkpoint reached", "Two more gears", "Hold the bridge", "That's the last crate", "Tide's turning",
           "Combo x12", "Boss phase two", "Out of ammo", "Doors are sealed", "We made it", "Again? Again."]


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def captures(out):
    for name, dur, bg, hz in CAPTURES:
        ff("-f", "lavfi", "-i", f"color=c={bg}:s=1280x720:r=30:d={dur}",
           "-f", "lavfi", "-i", f"testsrc2=s=800x450:r=30:d={dur}",
           "-f", "lavfi", "-i", f"nullsrc=s=64x64:r=30:d={dur}",
           "-f", "lavfi", "-i", f"sine=f={hz}:sample_rate=48000:d={dur}",
           "-filter_complex",
           "[2]format=rgb24,geq=r='200':g='10+12*T':b='60'[m];"
           f"[0][1]overlay=x='240+200*sin(2*PI*t/{dur})':y=135[v];[v][m]overlay=0:0,format=yuv420p[o];"
           "[3]aformat=channel_layouts=stereo[a]",
           "-map", "[o]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-g", "30",
           "-c:a", "aac", "-b:a", "128k", "-fflags", "+bitexact", "-t", str(dur), str(out / name))


def jobs(seed):
    rng = random.Random(seed)
    lengths = {n: d for n, d, _, _ in CAPTURES}
    out = []
    kinds = ["poster"] * 10 + ["transcode"] * 8 + ["caption"] * 6
    rng.shuffle(kinds)
    for i, kind in enumerate(kinds, 1):
        src = rng.choice(list(lengths))
        L = lengths[src]
        if kind == "poster":
            out.append({"id": f"j{i:02d}", "type": "poster", "input": src, "at_s": round(rng.uniform(0.5, L - 0.5), 1)})
            continue
        seg = round(rng.uniform(3.0, min(10.0, L - 1.0)), 1)
        a = round(rng.uniform(0.0, L - seg - 0.2), 1)
        job = {"id": f"j{i:02d}", "type": kind, "input": src, "in_s": a, "out_s": round(a + seg, 1)}
        if kind == "caption":
            t, cues = 0.3, []
            while t + 1.2 < seg:
                d = round(rng.uniform(0.8, 2.0), 1)
                end = round(min(t + d, seg - 0.1), 1)
                cues.append({"start_s": round(t, 1), "end_s": end, "text": rng.choice(PHRASES)})
                t = end + round(rng.uniform(0.2, 0.8), 1)
            job["cues"] = cues
        out.append(job)
    return {"jobs": out}


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--jobs":
        Path(sys.argv[3]).write_text(json.dumps(jobs(int(sys.argv[2])), indent=1) + "\n")
        return
    if len(sys.argv) != 2 or not shutil.which("ffmpeg"):
        sys.exit("usage: make_fixture.py OUT_DIR | --jobs SEED FILE (needs ffmpeg)")
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    captures(out)
    (out / "jobs.json").write_text(json.dumps(jobs(1), indent=1) + "\n")
    sums = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in sorted(out.iterdir()) if p.name != "SHA256SUMS"]
    (out / "SHA256SUMS").write_text("\n".join(sums) + "\n")
    print("\n".join(sums))


if __name__ == "__main__":
    main()
