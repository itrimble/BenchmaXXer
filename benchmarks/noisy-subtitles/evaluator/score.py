#!/usr/bin/env python3
"""Hidden scorer for benchmarks/noisy-subtitles (evaluator-only).

Usage: score.py WORKSPACE --fixture-root DIR [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
DIR is make_fixture.py's output (public/ and hidden/, each with candidate/ and truth.json). The scorer restores
public/candidate as WORKSPACE-copy/fixture, runs `process` on the hidden clip (staged alone, read-only) and on the
public one, applies hidden edits, exports in a fresh process, and scores the scripted 80 of 100 points
(review screen 10 and evidence 10 are manual).
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import benchlib as bl  # noqa: E402

SPEAKERS = {"MIRA", "OTTO", "ANNOUNCER"}
NAMES = ["Mira Vance", "Otto Quell", "Brightwater", "Gullwing", "Kestrel", "Lantern Deck", "Mira", "Otto"]
EDIT_TEXT = "Ça va? The tide's early — édité."


def tokens(text):
    return [t for t in re.sub(r"[^a-z' ]", " ", text.lower().replace("-", " ")).split() if t.strip("'")]


def align(ref, hyp):
    """Levenshtein alignment; returns (errors, mapping ref index -> hyp index or None)."""
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]))
    i, j, mp = n, m, {}
    while i > 0 and j > 0:
        if d[i][j] == d[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            mp[i - 1] = j - 1
            i, j = i - 1, j - 1
        elif d[i][j] == d[i - 1][j] + 1:
            i -= 1
        else:
            j -= 1
    return d[n][m], mp


def load_cues(ws, project):
    data = bl.safe_json(ws, project / "captions.json")
    cues = data.get("cues") if isinstance(data, dict) else None
    if not isinstance(cues, list):
        return None
    out = []
    for c in cues:
        try:
            out.append({"start": float(c["start"]), "end": float(c["end"]), "speaker": str(c["speaker"]), "text": str(c["text"])})
        except (KeyError, TypeError, ValueError):
            return None
    return out


def parse_srt(text):
    cues, nums = [], []
    for block in re.split(r"\n\s*\n", text.lstrip("\ufeff").replace("\r\n", "\n").strip()):
        lines = block.split("\n")
        m = re.match(r"(\d+):(\d+):(\d+),(\d+) --> (\d+):(\d+):(\d+),(\d+)$", lines[1].strip()) if len(lines) >= 2 else None
        if not m:
            return None
        g = [int(x) for x in m.groups()]
        nums.append(lines[0].strip())
        cues.append({"start": g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000, "end": g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000,
                     "text": "\n".join(lines[2:])})
    return cues if nums == [str(i) for i in range(1, len(cues) + 1)] else None


def strip_prefix(text):
    m = re.match(r"^([A-Z]+): ", text)
    return (m.group(1), text[m.end():]) if m and m.group(1) in SPEAKERS else (None, text)


def quality(cues, truth):
    lines = truth["lines"]
    ref = [t for ln in lines for t in tokens(ln["text"])]
    hyp, owner = [], []
    for k, c in enumerate(cues):
        for t in tokens(c["text"]):
            hyp.append(t)
            owner.append(k)
    errs, mp = align(ref, hyp)
    w = errs / len(ref)
    text = " ".join(c["text"].replace("\n", " ") for c in cues)
    want = " ".join(ln["text"] for ln in lines)
    found = need = 0
    for name in NAMES:      # longest first; count each occurrence once
        nw = len(re.findall(rf"\b{name}\b", want))
        found += min(nw, len(re.findall(rf"\b{name}\b", text)))
        need += nw
        want, text = re.sub(rf"\b{name}\b", "#", want), re.sub(rf"\b{name}\b", "#", text)
    timing = spk = 0
    notes, pos = [], 0
    for ln in lines:
        idx = list(range(pos, pos + len(tokens(ln["text"]))))
        pos += len(idx)
        first = next((mp[i] for i in idx if i in mp), None)
        last = next((mp[i] for i in reversed(idx) if i in mp), None)
        if first is None:
            notes.append(f"line {ln['n']}: not found")
            continue
        c0, c1 = cues[owner[first]], cues[owner[last]]
        ok_t = abs(c0["start"] - ln["start"]) <= 0.2 and ln["end"] - 0.25 <= c1["end"] <= ln["end"] + 1.0
        timing += ok_t
        spk += c0["speaker"] == ln["speaker"]
        if not ok_t:
            notes.append(f"line {ln['n']}: cue {c0['start']:.2f}-{c1['end']:.2f}, speech {ln['start']:.2f}-{ln['end']:.2f}")
    rules, prev_end = 0, -1.0
    for c in cues:
        dur = c["end"] - c["start"]
        rows = c["text"].split("\n")
        chars = len(c["text"].replace("\n", ""))
        rules += (len(rows) <= 2 and all(len(r) <= 42 for r in rows) and 0.8 <= dur <= 7.0 and chars / max(dur, 1e-6) <= 20
                  and c["start"] >= prev_end + 0.08 - 1e-6 and c["speaker"] in SPEAKERS)
        prev_end = c["end"]
    n = len(lines)
    return {"wer": round(w, 4), "names": found / max(1, need), "timing": timing / n, "speakers": spk / n,
            "rules": rules / max(1, len(cues)), "cues": len(cues), "notes": notes[:6]}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    bl.add_args(ap)
    ap.add_argument("--fixture-root", "--fixture", dest="fixture_root", required=True)
    a = ap.parse_args()
    root = Path(a.fixture_root)
    report = {"benchmark": "noisy-subtitles", "checks": {}, "points": {}, "manual": {"review_screen": 10, "evidence": 10}}
    refusal = bl.configure(a)
    if refusal:
        report["error"], report["scripted_total_of_80"] = refusal, 0
        bl.finish(report, {}, a.workspace, a.out)
        return
    C = report["checks"]
    truth = {k: json.loads((root / k / "truth.json").read_text()) for k in ("public", "hidden")}
    with tempfile.TemporaryDirectory(prefix="subs-score-") as tmp:
        ws = bl.copy_workspace(a.workspace, tmp)
        shutil.rmtree(ws / "fixture", ignore_errors=True)
        shutil.copytree(root / "public" / "candidate", ws / "fixture")
        hidden = Path(tmp) / "stage" / "clip_h"
        shutil.copytree(root / "hidden" / "candidate", hidden)
        out = ws / ".bench-out"
        code, log = bl.run(ws, ["build"], a.timeout * 2)
        tcode, tlog = bl.run(ws, ["test"], a.timeout * 2)
        C["build"], C["test"] = {"pass": code == 0, "log": log[-400:]}, {"pass": tcode == 0, "log": tlog[-300:]}
        t0 = time.monotonic()
        rc, log = bl.run(ws, ["process", str(hidden), str(out / "hidden")], a.timeout, inputs=[hidden])
        proc_s = time.monotonic() - t0
        cues_h = load_cues(ws, out / "hidden")
        qh = quality(cues_h, truth["hidden"]) if cues_h else None
        C["hidden"] = {"exit": rc, "process_s": round(proc_s, 2), "quality": qh, "log": log[-300:]}
        rc2, _ = bl.run(ws, ["process", str(hidden), str(out / "hidden2")], a.timeout, inputs=[hidden])
        same = cues_h is not None and load_cues(ws, out / "hidden2") == cues_h
        C["deterministic"] = same
        rcp, logp = bl.run(ws, ["process", str(ws / "fixture"), str(out / "public")], a.timeout)
        cues_p = load_cues(ws, out / "public")
        qp = quality(cues_p, truth["public"]) if cues_p else None
        C["public"] = {"exit": rcp, "quality": qp, "log": logp[-300:]}

        def srt_matches(ws, path, cues):
            try:
                srt = parse_srt(bl.safe_read(ws, path))
            except OSError:
                return False
            if not srt or not cues or len(srt) != len(cues):
                return False
            prev = None
            for s, c in zip(srt, cues):
                pfx, body = strip_prefix(s["text"])
                if abs(s["start"] - c["start"]) > 0.002 or abs(s["end"] - c["end"]) > 0.002 or body != c["text"]:
                    return False
                if (c["speaker"] != prev) != (pfx == c["speaker"]):
                    return False
                prev = c["speaker"]
            return True
        srt_ok = srt_matches(ws, out / "hidden" / "captions.srt", cues_h) and srt_matches(ws, out / "public" / "captions.srt", cues_p)
        C["srt_valid"] = srt_ok
        # edits: three operations through the scripted edit path, then export from a fresh process
        edit = {"text": False, "speaker": False, "times": False, "others_unchanged": False}
        if cues_h:
            lines = truth["hidden"]["lines"]

            def cue_at(cues, t):
                return next((i for i, c in enumerate(cues) if c["start"] <= t < c["end"]), None)
            picks, used = [], set()
            for n in (3, 8, 10, 5, 11, 2):
                ln = lines[n - 1]
                t = round((ln["start"] + ln["end"]) / 2, 3)
                i = cue_at(cues_h, t)
                if i is not None and i not in used and cues_h[i]["end"] - cues_h[i]["start"] >= 1.0:
                    picks.append((i, t))
                    used.add(i)
                if len(picks) == 3:
                    break
            if len(picks) == 3:
                (i1, t1), (i2, t2), (i3, t3) = picks
                ns, ne = round(cues_h[i3]["start"] + 0.1, 3), round(cues_h[i3]["end"] - 0.1, 3)
                ops = {"ops": [{"op": "set_text", "at_s": t1, "text": EDIT_TEXT},
                               {"op": "set_speaker", "at_s": t2, "speaker": "ANNOUNCER"},
                               {"op": "set_times", "at_s": t3, "start": ns, "end": ne}]}
                ef = Path(tmp) / "stage" / "edits.json"
                ef.write_text(json.dumps(ops, ensure_ascii=False))
                bl.run(ws, ["edit", str(out / "hidden"), str(ef)], a.timeout, inputs=[ef])
                bl.run(ws, ["export", str(out / "hidden"), str(out / "edited.srt")], a.timeout)
                after = load_cues(ws, out / "hidden")
                try:
                    srt = parse_srt(bl.safe_read(ws, out / "edited.srt")) or []
                except OSError:
                    srt = []
                if after and len(after) == len(cues_h) and len(srt) == len(after):
                    edit["text"] = after[i1]["text"] == EDIT_TEXT and strip_prefix(srt[i1]["text"])[1] == EDIT_TEXT
                    edit["speaker"] = after[i2]["speaker"] == "ANNOUNCER" and (strip_prefix(srt[i2]["text"])[0] == "ANNOUNCER"
                                                                                 or (i2 > 0 and after[i2 - 1]["speaker"] == "ANNOUNCER"))
                    edit["times"] = abs(after[i3]["start"] - ns) <= 0.002 and abs(after[i3]["end"] - ne) <= 0.002 and \
                        abs(srt[i3]["start"] - ns) <= 0.002 and abs(srt[i3]["end"] - ne) <= 0.002
                    edit["others_unchanged"] = all(after[k] == cues_h[k] for k in range(len(after)) if k not in (i1, i2, i3))
                C["edit_ops"] = ops
        C["edits"] = edit

        def clamp(x):
            return max(0.0, min(1.0, x))
        th = truth["hidden"]
        werp = clamp((th["draft_wer"] - qh["wer"]) / (th["draft_wer"] - th["names_fixed_wer"] - 0.01)) if qh else 0.0
        public_ok = rcp == 0 and qp is not None and qp["timing"] >= 0.5
        report["points"] = {
            "word error rate vs draft, hidden clip (15)": round(15 * werp, 1),
            "names spelled right (8)": round(8 * qh["names"], 1) if qh else 0,
            "cue timing (12)": round(12 * qh["timing"], 1) if qh else 0,
            "speakers (6)": round(6 * qh["speakers"], 1) if qh else 0,
            "cue rules (6)": round(6 * qh["rules"], 1) if qh else 0,
            "edits survive reload and export (13)": 4 * edit["text"] + 3 * edit["speaker"] + 3 * edit["times"] + 3 * edit["others_unchanged"],
            "deterministic (6)": 6 if same else 0,
            "public clip processed (4)": 4 if public_ok else 0,
            "SRT matches project (4)": 4 if srt_ok else 0,
            "processing time (4)": 4 if proc_s <= 60 else (2 if proc_s <= 180 else 0),
            "build and test (2)": (code == 0) + (tcode == 0),
        }
        report["scripted_total_of_80"] = round(sum(report["points"].values()), 1)
        observed = {"wer": werp >= 0.8, "names": bool(qh) and qh["names"] >= 0.9, "cue-timing": bool(qh) and qh["timing"] >= 0.9,
                    "speakers": bool(qh) and qh["speakers"] >= 0.9, "edits-survive-reload": all(edit.values()), "srt-export": srt_ok}
    bl.finish(report, observed, a.workspace, a.out)


if __name__ == "__main__":
    main()
