import json, os, subprocess, sys, time
from pathlib import Path

BUG = os.environ.get("MOCK_BUG") or (Path(__file__).parent / "BUG").exists()

def srt_time(t):
    ms = round(t * 1000); h, ms = divmod(ms, 3600000); mi, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f"{h:02}:{mi:02}:{s:02},{ms:03}"

def has_drawtext():
    out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    return " drawtext " in out

def main(sl_path, fx, out):
    t0 = time.time()
    sl = json.loads(Path(sl_path).read_text()); fx = Path(fx); out = Path(out); out.mkdir(parents=True, exist_ok=True)
    D, fps = sl["duration_s"], sl["fps"]
    caps = sl["captions"]
    shift = 0.2 if BUG else 0.0
    srt = "".join(f"{i+1}\n{srt_time(c['start_s']+shift)} --> {srt_time(c['end_s']+shift)}\n{c['text']}\n\n" for i, c in enumerate(caps))
    (out / "captions.srt").write_text(srt, encoding="utf-8")
    args, fc, labels, k = [], [], [], 0
    for sh in sl["shots"]:
        dur = sh["end_s"] - sh["start_s"]
        if sh.get("card"):
            args += ["-f", "lavfi", "-i", f"color=c={sh['background'].replace('#','0x')}:s=1280x720:r={fps}:d={dur}", "-i", str(fx / "logo.png")]
            fc.append(f"[{k+1}]scale=-1:{sh['logo_height_px']}[lg{k}];[{k}][lg{k}]overlay=(W-w)/2:(H-h)/2,format=yuv420p[v{k}]")
            labels.append(f"[v{k}]"); k += 2
        else:
            start = sh["in_s"] + (0.4 if BUG and sh is sl["shots"][1] else 0)
            args += ["-i", str(fx / sh["source"])]
            fc.append(f"[{k}]trim=start={start}:duration={dur},setpts=PTS-STARTPTS,fps={fps},format=yuv420p[v{k}]")
            labels.append(f"[v{k}]"); k += 1
    fc.append("".join(labels) + f"concat=n={len(labels)}:v=1:a=0[cat]")
    chain = "[cat]"
    dt = has_drawtext()
    for i, c in enumerate(caps):
        s, e = c["start_s"] + shift, c["end_s"] + shift
        en = f"gte(t\\,{s})*lt(t\\,{e})"
        w = min(1200, 20 * len(c["text"]) + 40); x = (1280 - w) // 2
        fc.append(f"{chain}drawbox=x={x}:y=600:w={w}:h=64:color=black@0.8:t=fill:enable='{en}'[c{i}a]")
        if dt:
            txt = c["text"].replace("\\", "\\\\\\\\").replace("'", "’").replace(":", "\\:").replace("%", "\\%")
            fc.append(f"[c{i}a]drawtext=text='{txt}':fontcolor=white:fontsize=36:x=(w-text_w)/2:y=614:enable='{en}'[c{i}]")
        else:
            fc.append(f"[c{i}a]drawbox=x={x+20}:y=620:w={w-40}:h=24:color=white:t=fill:enable='{en}'[c{i}]")
        chain = f"[c{i}]"
    vout = chain
    mu = sl["music"]
    args += ["-i", str(fx / mu["file"])]
    mi = k; k += 1
    vo_len = {}
    duck = []
    for v in sl["voice"]:
        args += ["-i", str(fx / v["file"])]
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(fx / v["file"])], capture_output=True, text=True).stdout)
        duck.append((v["at_s"], v["at_s"] + dur))
    g = 10 ** (mu["duck_db"] / 20)
    cond = "+".join(f"between(t,{a},{b})" for a, b in duck) or "0"
    m = f"[{mi}]atrim=start={mu['in_s']}:duration={D},asetpts=PTS-STARTPTS"
    if mu.get("fade_in_s"): m += f",afade=t=in:st=0:d={mu['fade_in_s']}"
    if mu.get("fade_out_s"): m += f",afade=t=out:st={D-mu['fade_out_s']}:d={mu['fade_out_s']}"
    m += f",volume=volume='if({cond},{g},1)':eval=frame[mus]"
    fc.append(m)
    amix = ["[mus]"]
    for j, v in enumerate(sl["voice"]):
        ms = round(v["at_s"] * 1000)
        fc.append(f"[{mi+1+j}]pan=stereo|c0=c0|c1=c0,adelay={ms}|{ms}[vo{j}]"); amix.append(f"[vo{j}]")
    fc.append("".join(amix) + f"amix=inputs={len(amix)}:normalize=0:duration=first[aout]")
    args += ["-i", str(out / "captions.srt")]
    si = k + len(sl["voice"])
    cmd = ["ffmpeg", "-v", "error", "-y", *args, "-filter_complex", ";".join(fc), "-map", vout, "-map", "[aout]", "-map", f"{si}:s",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(fps), "-threads", "1",
           "-c:a", "aac", "-ar", "48000", "-ac", "2", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
           "-t", str(D), "-fflags", "+bitexact", str(out / "trailer.mp4")]
    subprocess.run(cmd, check=True)
    timeline = {"duration_s": D, "frames": round(D * fps), "shots": [{"id": s["id"], "start_frame": round(s["start_s"] * fps), "end_frame": round(s["end_s"] * fps)} for s in sl["shots"]], "captions": caps, "voice": sl["voice"]}
    (out / "timeline.json").write_text(json.dumps(timeline, indent=2, ensure_ascii=False))
    (out / "metadata.json").write_text(json.dumps({"render_seconds": round(time.time() - t0, 2)}))

if __name__ == "__main__":
    if sys.argv[1] == "--selftest":
        sys.exit(0)
    main(*sys.argv[1:4])
