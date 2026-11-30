#!/usr/bin/env python3
"""Generate the ad-in-a-minute fixture deterministically with ffmpeg only (no fonts, no copyrighted material).

Usage: make_fixture.py OUT_DIR
Writes capture_a.mp4, capture_b.mp4, capture_c.mp4, logo.png, vo_1.wav, vo_2.wav, vo_3.wav, music.wav,
shotlist.json (the default plan from task.md) and SHA256SUMS. The runner copies OUT_DIR into the candidate
workspace as fixture/. Signals the scorer relies on (keep them in sync with score.py):
  * each capture: solid background (A #2F6F9F, B #7A4FA0, C #4F8F3F), a moving test pattern in y 60..420, and a
    64x64 marker at the top-left whose red channel is the clip code (A 60, B 140, C 220), green = 20 + 20 x source
    seconds, blue 128. Nothing else touches y >= 540, so the caption band is a flat mid-tone.
  * voice lines: a 1 kHz tone with a 4 Hz syllable envelope (voice stand-in), music: sines at 110/165/220 Hz with a
    2 Hz pulse, so the scorer can separate them by band.
"""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

CLIPS = {"a": ("0x2F6F9F", 60), "b": ("0x7A4FA0", 140), "c": ("0x4F8F3F", 220)}
CLIP_S = 10
VO = {"vo_1.wav": 1.6, "vo_2.wav": 2.0, "vo_3.wav": 1.4}

DEFAULT_SHOTLIST = {
    "title": "Lamplight Harbor", "fps": 30, "width": 1280, "height": 720, "duration_s": 15.0,
    "shots": [
        {"id": "s1", "start_s": 0.0, "end_s": 3.0, "source": "capture_a.mp4", "in_s": 2.0},
        {"id": "s2", "start_s": 3.0, "end_s": 6.5, "source": "capture_b.mp4", "in_s": 4.0},
        {"id": "s3", "start_s": 6.5, "end_s": 9.0, "source": "capture_c.mp4", "in_s": 1.5},
        {"id": "s4", "start_s": 9.0, "end_s": 11.5, "source": "capture_a.mp4", "in_s": 6.0},
        {"id": "s5", "start_s": 11.5, "end_s": 15.0, "card": "logo", "background": "#141414", "logo_height_px": 360},
    ],
    "captions": [
        {"start_s": 0.5, "end_s": 2.8, "text": "A lighthouse keeper. One last storm."},
        {"start_s": 3.2, "end_s": 6.2, "text": "Rewire the lamp before the tide turns."},
        {"start_s": 6.7, "end_s": 8.8, "text": "Every gear you fix changes the coast."},
        {"start_s": 9.2, "end_s": 11.3, "text": "Coming to Mac and PC"},
        {"start_s": 12.0, "end_s": 14.5, "text": "Wishlist Lamplight Harbor"},
    ],
    "voice": [{"file": "vo_1.wav", "at_s": 0.6}, {"file": "vo_2.wav", "at_s": 3.4}, {"file": "vo_3.wav", "at_s": 9.3}],
    "music": {"file": "music.wav", "in_s": 0.0, "fade_in_s": 0.5, "fade_out_s": 1.0, "duck_db": -8},
}


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def main():
    if len(sys.argv) != 2 or not shutil.which("ffmpeg"):
        sys.exit("usage: make_fixture.py OUT_DIR (needs ffmpeg)")
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for key, (bg, code) in CLIPS.items():
        ff("-f", "lavfi", "-i", f"color=c={bg}:s=1280x720:r=30:d={CLIP_S}",
           "-f", "lavfi", "-i", f"testsrc2=s=640x360:r=30:d={CLIP_S}",
           "-f", "lavfi", "-i", f"nullsrc=s=64x64:r=30:d={CLIP_S}",
           "-filter_complex",
           f"[2]format=rgb24,geq=r='{code}':g='20+20*T':b='128'[m];"
           "[0][1]overlay=x='320+200*sin(2*PI*t/5)':y=60[v];[v][m]overlay=0:0,format=yuv420p[o]",
           "-map", "[o]", "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-g", "30", "-bf", "0",
           "-fflags", "+bitexact", "-flags:v", "+bitexact", "-t", str(CLIP_S), str(out / f"capture_{key}.mp4"))
    ff("-f", "lavfi", "-i", "nullsrc=s=512x512:d=1", "-frames:v", "1", "-vf",
       "format=rgba,geq="
       "r='if(lt(hypot(X-256,Y-256),90),250,if(lt(hypot(X-256,Y-256),200),240,40))':"
       "g='if(lt(hypot(X-256,Y-256),90),240,if(lt(hypot(X-256,Y-256),200),160,40))':"
       "b='if(lt(hypot(X-256,Y-256),90),210,if(lt(hypot(X-256,Y-256),200),40,40))':"
       "a='if(lt(hypot(X-256,Y-256),230),255,0)'", str(out / "logo.png"))
    for name, dur in VO.items():
        ff("-f", "lavfi", "-i",
           f"aevalsrc='0.5*sin(2*PI*1000*t)*(0.6-0.4*cos(2*PI*4*t))':s=48000:d={dur}",
           "-af", f"afade=t=out:st={dur - 0.02}:d=0.02", "-c:a", "pcm_s16le", "-fflags", "+bitexact", str(out / name))
    ff("-f", "lavfi", "-i",
       "aevalsrc='0.15*(sin(2*PI*110*t)+sin(2*PI*164.81*t)+sin(2*PI*220*t))*(0.75+0.25*cos(4*PI*t))|"
       "0.15*(sin(2*PI*110*t)+sin(2*PI*164.81*t)+sin(2*PI*220*t))*(0.75+0.25*cos(4*PI*t))':s=48000:d=20",
       "-c:a", "pcm_s16le", "-fflags", "+bitexact", str(out / "music.wav"))
    (out / "shotlist.json").write_text(json.dumps(DEFAULT_SHOTLIST, indent=2) + "\n")
    sums = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in sorted(out.iterdir()) if p.name != "SHA256SUMS"]
    (out / "SHA256SUMS").write_text("\n".join(sums) + "\n")
    print("\n".join(sums))


if __name__ == "__main__":
    main()
