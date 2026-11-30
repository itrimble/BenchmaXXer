#!/usr/bin/env python3
"""Hidden scorer for benchmarks/cpp-synth (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
Copies WORKSPACE, runs bench/run.sh build/test/render/save/render-project inside the sandbox image (sandbox.py),
compares events and click-only audio with reference.py and scores the scripted 80 of 100 points. Clarity of the
playable result (10) and evidence (10) are manual; live timing error and dropouts come from the capture.
"""
import argparse
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import wave

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference as ref  # noqa: E402
import sandbox as sb  # noqa: E402

INPUTS = HERE / "inputs"
NAMES = ["click120", "tempo", "odd133", "solo", "mute", "full"]
CLICK_ONLY = ["click120", "tempo", "odd133", "solo", "mute"]
MUTE_SOLO = ["solo", "mute"]
RELOAD = ["tempo", "full"]
DETERMINISM = ["odd133", "full"]
MANUAL = {"clarity_of_playable_result": 10, "evidence": 10}


def parse_wav(data):
    """Returns (ok, note, samples) for a PCM mono 16-bit 44100 Hz WAV."""
    if data is None:
        return False, "missing", None
    try:
        with wave.open(io.BytesIO(data)) as w:
            fmt = (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getcomptype())
            frames = w.readframes(w.getnframes())
    except (wave.Error, EOFError, struct.error) as e:
        return False, f"unreadable: {e}", None
    if fmt != (1, 2, 44100, "NONE"):
        return False, f"format {fmt}", None
    return True, "ok", list(struct.unpack(f"<{len(frames) // 2}h", frames))


def wav_matches(got, want):
    if got is None or len(got) != len(want):
        return False, f"length {None if got is None else len(got)} vs {len(want)}"
    bad = sum(1 for g, w in zip(got, want) if abs(g - w) > 1)
    return bad <= len(want) * 0.001, f"{bad} samples off by more than 1 LSB"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace")
    ap.add_argument("--out")
    sb.add_args(ap)
    a = ap.parse_args()
    err = sb.configure(a)
    if err:
        report = sb.fail_closed_report("cpp-synth", err, 80, MANUAL)
        print(json.dumps(report, indent=2))
        if a.out:
            Path(a.out).write_text(json.dumps(report, indent=2) + "\n")
        sys.exit(2)
    report = {"benchmark": "cpp-synth", "checks": {}, "points": {}, "manual": MANUAL}
    with tempfile.TemporaryDirectory(prefix="synth-score-") as tmp:
        ws = sb.copy_workspace(a.workspace, tmp)
        root = ws / ".bench-out"
        code, log = sb.run(ws, ["build"], a.timeout * 2)
        build_ok = code == 0
        report["checks"]["build"] = {"pass": build_ok, "log": log[-800:]}
        code, log = sb.run(ws, ["test"], a.timeout * 2)
        test_ok = code == 0
        report["checks"]["test"] = {"pass": test_ok, "log": log[-800:]}

        per, valid, length, events_ok, click_ok, ms_ok, wavs = {}, 0, 0, 0, 0, 0, {}
        for name in NAMES:
            inp = INPUTS / f"{name}.json"
            pat = json.loads(inp.read_text())
            want_ev = ref.events(pat)
            out = root / name
            code, log = sb.run(ws, ["render", str(inp), str(out)], a.timeout, inp=inp, no_display=True)
            raw = sb.try_read(ws, out / "song.wav", binary=True)
            wavs[name] = raw
            ok, note, samples = parse_wav(raw)
            row = {"exit": code, "wav": note}
            if name not in CLICK_ONLY:
                row["nonsilent"] = bool(samples) and max(abs(s) for s in samples) > 1000
                if ok and not row["nonsilent"]:
                    ok, row["wav"] = False, "silent (peak <= 1000)"
            valid += ok
            row["length_ok"] = bool(samples is not None and len(samples) == want_ev["length_samples"])
            length += row["length_ok"]
            try:
                got_ev = json.loads(sb.try_read(ws, out / "events.json") or "null")
                norm = [{k: e.get(k) for k in ("step", "track", "sample", "audible")} for e in got_ev["events"]]
                e_ok = (got_ev.get("length_samples") == want_ev["length_samples"] and
                        got_ev.get("sample_rate") == 44100 and norm == want_ev["events"])
                if not e_ok:
                    diffs = [(g, w) for g, w in zip(norm, want_ev["events"]) if g != w]
                    row["event_diffs"] = diffs[:3] or f"{len(norm)} events vs {len(want_ev['events'])}"
            except (TypeError, ValueError, KeyError, AttributeError):
                e_ok = False
                row["event_diffs"] = "events.json missing or invalid"
            row["events_ok"] = e_ok
            events_ok += e_ok
            if name in CLICK_ONLY:
                _, pcm = ref.render(pat)
                m, mnote = wav_matches(samples, pcm)
                row["click_match"], row["click_note"] = m, mnote
                click_ok += m
                if name in MUTE_SOLO:
                    ms_ok += m and e_ok
            per[name] = row
        report["checks"]["renders"] = per

        reload_ok = 0
        for name in RELOAD:
            inp = INPUTS / f"{name}.json"
            sb.run(ws, ["save", str(inp), str(root / f"save-{name}")], a.timeout, inp=inp, no_display=True)
            proj = root / f"save-{name}" / "project.seq"
            sb.run(ws, ["render-project", str(proj), str(root / f"reload-{name}")], a.timeout, no_display=True)
            again = sb.try_read(ws, root / f"reload-{name}" / "song.wav", binary=True)
            reload_ok += again is not None and again == wavs.get(name)
        report["checks"]["reload_identical"] = f"{reload_ok}/{len(RELOAD)}"

        det_ok = 0
        for name in DETERMINISM:
            inp = INPUTS / f"{name}.json"
            sb.run(ws, ["render", str(inp), str(root / f"again-{name}")], a.timeout, inp=inp, no_display=True)
            again = sb.try_read(ws, root / f"again-{name}" / "song.wav", binary=True)
            det_ok += again is not None and again == wavs.get(name)
        report["checks"]["determinism"] = f"{det_ok}/{len(DETERMINISM)}"

        n = len(NAMES)
        report["points"] = {
            "wav_valid (10)": round(10 * valid / n, 1),
            "length (10)": round(10 * length / n, 1),
            "event_positions_and_tempo (20)": round(20 * events_ok / n, 1),
            "click_reference (10)": round(10 * click_ok / len(CLICK_ONLY), 1),
            "mute_solo (5)": round(5 * ms_ok / len(MUTE_SOLO), 1),
            "reload (5)": round(5 * reload_ok / len(RELOAD), 1),
            "determinism (10)": round(10 * det_ok / len(DETERMINISM), 1),
            "build (5)": 5 if build_ok else 0,
            "ctest (5)": 5 if test_ok else 0,
        }
        report["scripted_total_of_80"] = round(sum(report["points"].values()), 1)
        claims = sb.self_report(ws)
        tempo_names = ["tempo", "odd133", "mute", "full"]
        observed = {"wav-valid": valid == n, "duration-and-positions": events_ok == n and length == n,
                    "tempo-switch": all(per[k]["events_ok"] for k in tempo_names),
                    "click-reference": click_ok == len(CLICK_ONLY), "mute-solo": ms_ok == len(MUTE_SOLO),
                    "reload": reload_ok == len(RELOAD), "determinism": det_ok == len(DETERMINISM), "ctest": test_ok}
        report["unreproduced_claims"] = [k for k, v in observed.items() if claims.get(k) == "pass" and not v]
        report["self_report"] = claims
    text = json.dumps(report, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
