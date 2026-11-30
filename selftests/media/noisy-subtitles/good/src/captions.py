import array, difflib, json, os, statistics, subprocess, sys
from pathlib import Path
BUG = (Path(__file__).parent / "BUG").exists()

def envelope(mp4):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp4), "-vn", "-af", "highpass=f=150,lowpass=f=1000,lowpass=f=1000", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    a = array.array("h"); a.frombytes(raw[: len(raw) // 2 * 2])
    return [sum(v * v for v in a[i:i + 160]) / 160 + 1 for i in range(0, len(a) - 160, 160)]

def segments(env):
    import math
    db = [10 * math.log10(e) for e in env]
    floor = sorted(db)[len(db) // 5]
    on = [d > floor + 6 for d in db]
    segs, i = [], 0
    while i < len(on):
        if on[i]:
            j = i
            while j < len(on) and on[j]: j += 1
            segs.append([i / 100, j / 100]); i = j
        else: i += 1
    merged = []
    for s in segs:
        if merged and s[0] - merged[-1][1] < 0.25: merged[-1][1] = s[1]
        else: merged.append(s)
    return [s for s in merged if s[1] - s[0] >= 0.3]

def fix_names(words, glossary):
    names = {}
    for n in glossary["names"]:
        for part in n.split(): names[part.lower()] = part
    out, i = [], 0
    while i < len(words):
        w = words[i]
        if w["w"] == "uh": i += 1; continue
        if w["conf"] < 0.65 and not BUG:
            best = None
            for span in (2, 1):
                cand = "".join(x["w"] for x in words[i:i + span])
                for key, proper in names.items():
                    r = difflib.SequenceMatcher(None, cand, key).ratio()
                    if r >= 0.5 and (best is None or r > best[0] + 0.05): best = (r, span, proper)
            if best:
                out.append(dict(w, w=best[2], end=words[i + best[1] - 1]["end"])); i += best[1]; continue
        out.append(w); i += 1
    return out

def srt_time(t):
    ms = round(t * 1000); return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"

def write(proj, cues):
    proj.mkdir(parents=True, exist_ok=True)
    tmp = proj / "captions.json.tmp"; tmp.write_text(json.dumps({"source": "clip.mp4", "cues": cues}, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, proj / "captions.json")
    export(proj, proj / "captions.srt")

def export(proj, path):
    cues = json.loads((Path(proj) / "captions.json").read_text(encoding="utf-8"))["cues"]
    out, prev = [], None
    for i, c in enumerate(cues, 1):
        text = (f"{c['speaker']}: " if c["speaker"] != prev else "") + c["text"]; prev = c["speaker"]
        out.append(f"{i}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{text}\n")
    Path(path).write_text("\n".join(out), encoding="utf-8")

def process(fx, proj):
    fx = Path(fx)
    draft = json.loads((fx / "draft.json").read_text())["words"]
    spk = json.loads((fx / "speakers.json").read_text())
    words = fix_names(draft, json.loads((fx / "glossary.json").read_text()))
    groups = []
    for w in words:
        if groups and w["start"] - groups[-1][-1]["end"] < 0.35 and w["spk"] == groups[-1][-1]["spk"]: groups[-1].append(w)
        else: groups.append([w])
    segs = segments(envelope(fx / "clip.mp4"))
    starts = [s[0] for s in segs]
    off = statistics.median(min(starts, key=lambda s: abs(s - g[0]["start"])) - g[0]["start"] for g in groups) if segs and not BUG else 0.0
    cues = []
    for g in groups:
        s0, e0 = g[0]["start"] + off, g[-1]["end"] + off
        seg = min(segs, key=lambda s: abs(s[0] - s0)) if segs else None
        if seg and abs(seg[0] - s0) < 0.3: s0 = seg[0]
        seg = min(segs, key=lambda s: abs(s[1] - e0)) if segs else None
        if seg and abs(seg[1] - e0) < 0.4: e0 = seg[1]
        text = " ".join(w["w"] for w in g)
        text = text[0].upper() + text[1:]
        parts, cur = [], ""
        for tok in text.split():
            if len(cur) + len(tok) + 1 > 40: parts.append(cur); cur = tok
            else: cur = (cur + " " + tok).strip()
        parts.append(cur)
        chunks = ["\n".join(parts[i:i + 2]) for i in range(0, len(parts), 2)]
        total = sum(len(c) for c in chunks); t = s0
        for c in chunks:
            d = (e0 - s0) * len(c) / total
            cues.append({"start": round(t, 3), "end": round(t + d - (0.08 if c is not chunks[-1] else 0), 3), "speaker": spk[g[0]["spk"]], "text": c}); t += d
    for a, b in zip(cues, cues[1:]):
        if b["start"] < a["end"] + 0.08: a["end"] = round(b["start"] - 0.08, 3)
    for i, c in enumerate(cues, 1): c["id"] = i
    write(Path(proj), cues)

def edit(proj, ops_path):
    proj = Path(proj); cues = json.loads((proj / "captions.json").read_text(encoding="utf-8"))["cues"]
    for op in json.loads(Path(ops_path).read_text(encoding="utf-8"))["ops"]:
        c = next(c for c in cues if c["start"] <= op["at_s"] < c["end"])
        if op["op"] == "set_text": c["text"] = op["text"]
        elif op["op"] == "set_speaker": c["speaker"] = op["speaker"]
        elif op["op"] == "set_times": c["start"], c["end"] = op["start"], op["end"]
    if not BUG: write(proj, cues)

cmd = sys.argv[1]
{"process": process, "edit": edit, "export": export}[cmd](*sys.argv[2:4])
