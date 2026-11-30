import json, os, subprocess, sys
from pathlib import Path
name, cpu, fx, out = sys.argv[1], int(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
BUG = (Path(__file__).parent / "BUG").exists()
if hasattr(os, "sched_setaffinity"):
    try: os.sched_setaffinity(0, {cpu % os.cpu_count()})
    except OSError: pass
(out / "workers" / f"{name}.pid").write_text(str(os.getpid()))
def srt(t):
    ms = round(t * 1000); return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"
for line in sys.stdin:
    r = json.loads(line); j = r["job"]; dest = Path(r["dest"])
    tmp = out / "tmp" / f"{r['aid']}.{r['attempt']}.{name}.part{dest.suffix}"
    if BUG: tmp = dest
    src = str(fx / j["input"])
    if j["type"] == "poster":
        cmd = ["ffmpeg", "-v", "error", "-y", "-ss", str(j["at_s"]), "-i", src, "-frames:v", "1", "-vf", "scale=640:360", "-threads", "1", str(tmp)]
    else:
        seg = j["out_s"] - j["in_s"]
        cmd = ["ffmpeg", "-v", "error", "-y", "-ss", str(j["in_s"]), "-i", src]
        if j["type"] == "caption":
            sp = out / "tmp" / f"{r['aid']}.{r['attempt']}.{name}.srt"
            sp.write_text("".join(f"{i+1}\n{srt(c['start_s'])} --> {srt(c['end_s'])}\n{c['text']}\n\n" for i, c in enumerate(j["cues"])))
            cmd += ["-i", str(sp), "-map", "0:v", "-map", "0:a", "-map", "1:s", "-c:s", "mov_text"]
        cmd += ["-t", str(seg), "-vf", "scale=854:480", "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-threads", "1", "-filter_threads", "1",
                "-c:a", "aac", "-ar", "48000", "-ac", "2", str(tmp)]
    p = subprocess.Popen(cmd, stderr=subprocess.PIPE, text=True)
    (out / "workers" / f"{name}.child").write_text(str(p.pid))
    err = p.communicate()[1]
    if j["type"] == "caption":
        try: sp.unlink()
        except OSError: pass
    if p.returncode == 0:
        if not BUG: os.replace(tmp, dest)
        print(json.dumps({"ok": True}), flush=True)
    else:
        try: tmp.unlink()
        except OSError: pass
        print(json.dumps({"ok": False, "error": err}), flush=True)
