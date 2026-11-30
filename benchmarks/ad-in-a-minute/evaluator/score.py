#!/usr/bin/env python3
"""Hidden scorer for benchmarks/ad-in-a-minute (evaluator-only).

Usage: score.py WORKSPACE --fixture FIXTURE_DIR [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
FIXTURE_DIR is the output of make_fixture.py (the same bytes the candidate got). The scorer restores it to
WORKSPACE-copy/fixture, renders the hidden shot lists in inputs/ with `bench/run.sh render`, measures every
trailer with ffmpeg/ffprobe inside the sandbox image, and scores the scripted 80 of 100 points. Watchability (10)
and evidence (10) are manual.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import benchlib as bl  # noqa: E402
import media as m  # noqa: E402

FRAME = 1.0 / m.FPS
VO_LEN = {"vo_1.wav": 1.6, "vo_2.wav": 2.0, "vo_3.wav": 1.4}
VO_BAND = "highpass=f=700,highpass=f=700,lowpass=f=1400,lowpass=f=1400"
MUSIC_BAND = "lowpass=f=500,lowpass=f=500,lowpass=f=500"


def analyse(ws, out_dir, sl):
    r = {"notes": []}
    mp4 = out_dir / "trailer.mp4"
    try:
        bl.check_path(ws, mp4)
        bl.safe_read(ws, mp4, binary=True)[:4]
    except OSError as e:
        r["error"] = f"trailer.mp4: {e}"
        return r
    D = sl["duration_s"]
    probe = bl.ffprobe(ws, mp4) or {}
    st = probe.get("streams", [])
    v = next((s for s in st if s.get("codec_type") == "video"), {})
    a = next((s for s in st if s.get("codec_type") == "audio"), {})
    s = next((s for s in st if s.get("codec_type") == "subtitle"), {})
    fdur = float(probe.get("format", {}).get("duration", 0) or 0)
    vdur = float(v.get("duration", fdur) or fdur)
    r["duration"] = {"format_s": fdur, "video_s": vdur}
    r["format_ok"] = (v.get("codec_name") == "h264" and v.get("width") == 1280 and v.get("height") == 720
                      and v.get("pix_fmt") == "yuv420p" and v.get("avg_frame_rate") in ("30/1", "30000/1000")
                      and a.get("codec_name") == "aac" and str(a.get("sample_rate")) == "48000" and a.get("channels") == 2
                      and s.get("codec_name") == "mov_text")
    patch = m.frames(ws, mp4, (16, 16, 32, 32))
    center = m.frames(ws, mp4, (622, 342, 36, 36))
    band = m.frames(ws, mp4, m.BAND, pix="gray")
    n = min(len(patch), len(center), len(band))
    r["frames"] = n
    r["duration_ok"] = abs(fdur - D) <= FRAME + 0.001 and abs(vdur - D) <= FRAME + 0.001 and abs(n - round(D * m.FPS)) <= 1
    cls = [m.classify(patch[i], center[i]) for i in range(n)]
    r["signal"] = [[c[0], None if c[1] is None else round(c[1], 2)] for c in cls]
    # beats: interior frames of each shot show the right source at the right source time (or the logo card)
    shots, beat_ok = sl["shots"], 0
    for sh in shots:
        f0, f1 = m.shot_frames(sh)
        idx = [i for i in range(f0 + 1, f1 - 1) if i < n]
        frac = sum(m.matches(cls[i], sh, i) for i in idx) / max(1, len(idx)) if idx else 0.0
        beat_ok += frac >= 0.95
        if frac < 0.95:
            r["notes"].append(f"shot {sh['id']}: {frac:.0%} of frames match")
    r["beats"] = beat_ok / len(shots)
    cut_ok, cuts = 0, 0
    for k in range(1, len(shots)):
        b, cuts = m.shot_frames(shots[k])[0], cuts + 1
        found = None
        for j in range(max(1, b - 4), min(n - 2, b + 5)):
            if all(m.matches(cls[q], shots[k], q) for q in (j, j + 1, j + 2)) and m.matches(cls[j - 1], shots[k - 1], j - 1):
                found = j
                break
        cut_ok += found is not None and abs(found - b) <= 1
        if found is None or abs(found - b) > 1:
            r["notes"].append(f"cut into {shots[k]['id']}: found frame {found}, want {b}")
    r["cuts"] = cut_ok / max(1, cuts)
    # captions: soft subtitle stream, sidecar SRT, burned-in plate
    code, out, _ = bl.tool(ws, ["ffmpeg", "-v", "error", "-i", str(mp4), "-map", "0:s:0", "-f", "srt", "-"])
    r["softsubs"], notes = m.compare_cues(m.parse_srt(out.decode("utf-8", "replace")) if code == 0 else [], sl["captions"])
    r["notes"] += ["softsub " + x for x in notes[:4]]
    try:
        side = m.parse_srt(bl.safe_read(ws, out_dir / "captions.srt"))
    except OSError:
        side = []
    r["sidecar"], notes = m.compare_cues(side, sl["captions"])
    r["notes"] += ["srt " + x for x in notes[:2]]
    card = {i for sh in shots if sh.get("card") for i in range(*m.shot_frames(sh))}

    def visible(i):
        dark, bright = m.band_stats(band[i])
        return bright >= 0.002 if i in card else (dark >= 0.02 and bright >= 0.002)
    cap_ok = 0
    for c in sl["captions"]:
        idx = [i for i in range(round(c["start_s"] * m.FPS) + 1, round(c["end_s"] * m.FPS) - 1) if i < n]
        frac = sum(visible(i) for i in idx) / max(1, len(idx))
        cap_ok += frac >= 0.9
        if frac < 0.9:
            r["notes"].append(f"burned caption at {c['start_s']}s visible in {frac:.0%} of frames")
    near = {i for c in sl["captions"] for i in range(round(c["start_s"] * m.FPS) - 3, round(c["end_s"] * m.FPS) + 3)}
    off = [i for i in range(n) if i not in near and i not in card]
    off_ok = (sum(visible(i) for i in off) / len(off) <= 0.05) if off else True
    r["burned"] = (cap_ok + off_ok) / (len(sl["captions"]) + 1)
    # audio
    full = m.envelope(ws, mp4, "anull")
    vo, mus = m.envelope(ws, mp4, VO_BAND), m.envelope(ws, mp4, MUSIC_BAND)
    lvl = m.level(full, 0, D) if full else None
    r["audio_present"] = lvl is not None and lvl > -35 and a.get("channels") == 2
    lines = [(x["at_s"], x["at_s"] + VO_LEN[x["file"]]) for x in sl["voice"]]
    vo_ok = 0
    if vo:
        thr = max(vo) - 18
        for at, end in lines:
            i0, i1 = int(max(0, at - 0.3) / 0.02), int(min(D, end + 0.3) / 0.02)
            hits = [i for i in range(i0, min(i1, len(vo))) if vo[i] >= thr]
            good = bool(hits) and abs(hits[0] * 0.02 - at) <= 0.06 and abs((hits[-1] + 1) * 0.02 - end) <= 0.1
            vo_ok += good
            if not good:
                r["notes"].append(f"voice line at {at}s: detected {hits[0] * 0.02 if hits else None}")
    r["voice"] = vo_ok / max(1, len(lines))
    mu = sl["music"]
    fi, fo, duck = mu.get("fade_in_s", 0), mu.get("fade_out_s", 0), abs(mu.get("duck_db", -8))

    def clean(t0, t1):
        return t0 >= fi + 0.1 and t1 <= D - fo - 0.1 and all(t1 <= at - 0.3 or t0 >= end + 0.3 for at, end in lines)
    duck_ok = duck_n = 0
    for at, end in lines:
        refs = [(t0, t0 + 1.0) for t0 in (at - 1.3, end + 0.3) if clean(t0, t0 + 1.0)]
        if not refs or not mus:
            continue
        duck_n += 1
        ref, during = m.level(mus, *refs[0]), m.level(mus, at + 0.1, end - 0.1)
        good = ref is not None and during is not None and ref - during >= duck - 4
        duck_ok += good
        if not good:
            r["notes"].append(f"music under line at {at}s: {None if ref is None or during is None else round(ref - during, 1)} dB duck")
    r["ducking"] = duck_ok / duck_n if duck_n else None
    fades = []
    if mus and fo >= 0.5 and clean(D - fo - 1.0, D - fo):
        fades.append(m.level(mus, D - fo - 1.0, D - fo) - m.level(mus, D - 0.1, D) >= 10)
    if mus and fi >= 0.3 and all(at >= fi for at, _ in lines):
        fades.append(m.level(mus, fi - 0.1, fi) - m.level(mus, 0, 0.1) >= 8)
    r["fades"] = sum(fades) / len(fades) if fades else None
    code, _, err = bl.tool(ws, ["ffmpeg", "-v", "error", "-i", str(mp4), "-f", "null", "-"])
    r["playback_clean"] = code == 0 and not err.strip()
    return r


def correctness(r):
    """60 points for one shot list."""
    if "error" in r:
        return 0.0
    def f(x):
        return 1.0 if x is None else float(x)
    return (6 * r["duration_ok"] + 4 * bool(r["format_ok"]) + 12 * r["beats"] + 8 * r["cuts"] + 8 * r["softsubs"]
            + 3 * r["sidecar"] + 5 * r["burned"] + 2 * r["audio_present"] + 5 * r["voice"] + 4 * f(r["ducking"])
            + 3 * f(r["fades"]))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    bl.add_args(ap)
    ap.add_argument("--fixture", required=True)
    a = ap.parse_args()
    report = {"benchmark": "ad-in-a-minute", "checks": {}, "points": {}, "manual": {"watchability": 10, "evidence": 10}}
    refusal = bl.configure(a)
    if refusal:
        report["error"], report["scripted_total_of_80"] = refusal, 0
        bl.finish(report, {}, a.workspace, a.out)
        return
    with tempfile.TemporaryDirectory(prefix="ad-score-") as tmp:
        ws = bl.copy_workspace(a.workspace, tmp)
        shutil.rmtree(ws / "fixture", ignore_errors=True)
        shutil.copytree(a.fixture, ws / "fixture")
        code, log = bl.run(ws, ["build"], a.timeout * 2)
        report["checks"]["build"] = {"pass": code == 0, "log": log[-600:]}
        tcode, tlog = bl.run(ws, ["test"], a.timeout * 2)
        report["checks"]["test"] = {"pass": tcode == 0, "log": tlog[-400:]}
        res = {}
        for name in ("default", "alt", "edge"):
            inp = HERE / "inputs" / f"{name}.json"
            out = ws / ".bench-out" / name
            rc, log = bl.run(ws, ["render", str(inp), str(ws / "fixture"), str(out)], a.timeout, inputs=[inp])
            r = analyse(ws, out, json.loads(inp.read_text()))
            r["exit"], r["log"] = rc, log[-300:]
            res[name] = r
        # repeatability: render the default again and compare what a viewer would see
        again = ws / ".bench-out" / "again"
        inp = HERE / "inputs" / "default.json"
        bl.run(ws, ["render", str(inp), str(ws / "fixture"), str(again)], a.timeout, inputs=[inp])
        r2 = analyse(ws, again, json.loads(inp.read_text()))
        d = res["default"]
        same = ("error" not in d and "error" not in r2 and d["frames"] == r2["frames"] and d["signal"] == r2["signal"]
                and d["softsubs"] == r2["softsubs"]
                and bl.safe_json(ws, again / "timeline.json") == bl.safe_json(ws, ws / ".bench-out" / "default" / "timeline.json")
                and bl.safe_json(ws, again / "timeline.json") is not None)
        for r in list(res.values()) + [r2]:
            r.pop("signal", None)
        report["checks"]["renders"] = res
        report["checks"]["repeat_identical"] = same
        e = res["edge"]
        edge = 0.0 if "error" in e else (e["duration_ok"] + e["beats"] + e["cuts"] + e["softsubs"] + e["burned"]) / 5
        play = sum(bool(r.get("playback_clean")) for r in res.values()) / 3
        corr = (correctness(res["default"]) + correctness(res["alt"])) / 2
        report["points"] = {
            "correctness: default + alt shot lists (60)": round(corr, 1),
            "edge shot list (8)": round(8 * edge, 1),
            "repeat render identical (6)": 6 if same else 0,
            "build and test (2)": 1 * (code == 0) + 1 * (tcode == 0),
            "clean playback (4)": round(4 * play, 1),
        }
        report["scripted_total_of_80"] = round(sum(report["points"].values()), 1)

        def ok(key, thr=1.0):
            return all("error" not in res[k] and (res[k].get(key) is None or res[k][key] >= thr) for k in ("default", "alt"))
        observed = {"duration": ok("duration_ok"), "beats": ok("beats") and ok("cuts"),
                    "captions": ok("softsubs") and ok("burned"), "audio": ok("voice") and ok("ducking"),
                    "playback": play == 1.0, "repeatable": same}
    bl.finish(report, observed, a.workspace, a.out)


if __name__ == "__main__":
    main()
