#!/usr/bin/env python3
"""Hidden scorer for prism-live-mix (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local] [--chromium BIN]
Candidate commands run inside the sandbox image (podman, no network, the workspace copy the only writable mount,
each hidden input copied alone into a read-only folder). --unsafe-local is for the mock self-tests only. Without
podman the scorer fails closed with a zero score. Scores the scripted 70 of 100; the other 30 are manual.
"""
import argparse
import json
import math
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference_sim as ref  # noqa: E402
import sandbox as sb  # noqa: E402

INPUTS = sorted((HERE / "inputs").glob("*.json"))
TOL_MS, ONSET_MS, RATE = 1.0, 50.0, ref.RATE
TAIL_MS, MUTE_RAMP_MS, MIN_RMS = 260, 20, 0.02


def near(a, b):
    return isinstance(a, (int, float)) and abs(a - b) <= TOL_MS


def compare_schedule(got, want):
    """Fractions (0..1) for beats, cues, bars, taps; plus first problems."""
    notes, parts = [], {}
    g = got if isinstance(got, dict) else {}
    gb = g.get("beats") or []
    parts["beats"] = float(len(gb) == len(want["beats"]) and all(near(x, y) for x, y in zip(gb, want["beats"])))
    gc = g.get("cues") or []
    ok = sum(1 for x, y in zip(gc, want["cues"]) if isinstance(x, dict) and near(x.get("t_ms"), y["t_ms"])
             and x.get("type") == y["type"] and x.get("events") == y["events"])
    parts["cues"] = ok / max(len(gc), len(want["cues"]), 1)
    gbar = g.get("bars") or []
    ok = sum(1 for x, y in zip(gbar, want["bars"]) if isinstance(x, dict) and near(x.get("t_ms"), y["t_ms"])
             and x.get("layers") == y["layers"] and x.get("energy") == y["energy"] and x.get("bar") == y["bar"])
    parts["bars"] = ok / max(len(gbar), len(want["bars"]), 1)
    gm = g.get("mutes") or []
    mutes_ok = len(gm) == len(want["mutes"]) and all(isinstance(x, dict) and x.get("layer") == y["layer"] and near(x.get("from_ms"), y["from_ms"])
                                                    and near(x.get("to_ms"), y["to_ms"]) for x, y in zip(gm, want["mutes"]))
    parts["bars"] = parts["bars"] * (1.0 if mutes_ok else 0.5)
    gt = g.get("taps") or []
    ok = sum(1 for x, y in zip(gt, want["taps"]) if isinstance(x, dict) and x.get("beat") == y["beat"] and x.get("grade") == y["grade"]
             and near(x.get("offset_ms"), y["offset_ms"]))
    parts["taps"] = (ok / max(len(gt), len(want["taps"]), 1)) * (1.0 if g.get("tap_score") == want["tap_score"] else 0.5)
    for k, v in parts.items():
        if v < 1:
            notes.append(f"{k}: {v:.2f}")
    if not mutes_ok:
        notes.append("mutes differ")
    return parts, notes


def muted(want, layer, a_ms, b_ms):
    """Parts of [a, b) that are muted for this layer, as (from, to) pairs."""
    return [(max(a_ms, m["from_ms"]), min(b_ms, m["to_ms"])) for m in want["mutes"]
            if m["layer"] == layer and m["from_ms"] < b_ms and m["to_ms"] > a_ms]


def idx(ms):
    return max(0, round(ms * RATE / 1000))


def audio_checks(ws, out, want):
    """Returns (cue_frac, layer_frac, mix_ok, notes)."""
    notes, wav = [], {}
    for name in ("pulse", "groove", "lead", "cues"):
        p = out / "stems" / f"{name}.wav"
        try:
            rate, ch, _, data = ref.read_wav(sb.safe_read(ws, p, binary=True))
            if rate != RATE or ch != 1 or abs(len(data) - want["samples"]) > 1:
                notes.append(f"{name}.wav: {rate} Hz, {ch} ch, {len(data)} samples (want {RATE}, 1, {want['samples']})")
                continue
            wav[name] = data
        except (OSError, ValueError, EOFError) as e:
            notes.append(f"{name}.wav: {str(e)[:80]}")
    # cue onsets
    cue_frac = 0.0
    if "cues" in wav:
        ref_on = [c["t_ms"] for c in want["cues"] if not muted(want, "cues", c["t_ms"], c["t_ms"] + 0.001)]
        det = [i * 1000 / RATE for i in ref.onsets(wav["cues"])]
        used, hit, worst = set(), 0, 0.0
        for t in ref_on:
            j = min((k for k in range(len(det)) if k not in used), key=lambda k: abs(det[k] - t), default=None)
            if j is not None and abs(det[j] - t) <= ONSET_MS:
                used.add(j)
                hit += 1
                worst = max(worst, abs(det[j] - t))
        cue_frac = hit / max(len(ref_on), len(det), 1)
        notes.append(f"cues: {hit}/{len(ref_on)} reference onsets matched, {len(det)} detected, worst error {worst:.1f} ms")
    # layer activity, silence and mutes per bar
    checks = passed = 0
    beats = want["beats"]
    for k, bar in enumerate(want["bars"]):
        start = bar["t_ms"]
        end = want["bars"][k + 1]["t_ms"] if k + 1 < len(want["bars"]) else want["samples"] * 1000 / RATE
        for layer in ref.LAYERS:
            if layer not in wav:
                checks += 1
                continue
            data = wav[layer]
            ms = muted(want, layer, start, end)
            silent_spans = [(a + MUTE_RAMP_MS, b) for a, b in ms]
            if layer not in bar["layers"]:
                silent_spans.append((start + TAIL_MS, end))
            ok = all(not any(data[idx(a):idx(b)]) for a, b in silent_spans if b > a)
            if layer in bar["layers"]:
                live, cur = [], start
                for a, b in sorted(ms):
                    live.append((cur, a))
                    cur = b + MUTE_RAMP_MS
                live.append((cur, end))
                for a, b in live:
                    if b - a >= 200:
                        seg = data[idx(a):idx(b)]
                        rms = math.sqrt(sum(v * v for v in seg) / max(1, len(seg))) / 32767
                        ok &= rms >= MIN_RMS
            checks += 1
            passed += ok
            if not ok and len(notes) < 12:
                notes.append(f"bar {k} {layer}: {'active' if layer in bar['layers'] else 'inactive'} check failed")
    layer_frac = passed / max(1, checks)
    # the mix follows the stems
    mix_ok = False
    try:
        rate, ch, _, mix = ref.read_wav(sb.safe_read(ws, out / "mix.wav", binary=True))
        if len(wav) == 4 and len(mix) == len(wav["cues"]):
            step = 3
            xs = [mix[i] for i in range(0, len(mix), step)]
            ys = [sum(wav[n][i] for n in wav) for i in range(0, len(mix), step)]
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
            vx, vy = sum((x - mx) ** 2 for x in xs), sum((y - my) ** 2 for y in ys)
            corr = cov / math.sqrt(vx * vy) if vx and vy else 0.0
            mix_ok = corr >= 0.9
            notes.append(f"mix vs sum of stems: r = {corr:.3f}")
    except (OSError, ValueError, EOFError) as e:
        notes.append(f"mix.wav: {str(e)[:80]}")
    return cue_frac, layer_frac, mix_ok, notes


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace")
    ap.add_argument("--out")
    ap.add_argument("--timeout", type=int, default=300)
    sb.add_args(ap)
    a = ap.parse_args()
    sb.configure(a)
    if not sb.preflight("prism-live-mix", a.out):
        return
    report = {"benchmark": "prism-live-mix", "checks": {}, "points": {},
              "manual": {"board_mix_calibration_readability": 20, "evidence": 10}}
    with tempfile.TemporaryDirectory(prefix="pm-score-") as tmp:
        ws = sb.copy_workspace(a.workspace, tmp)
        outd = ws / ".bench-out"
        code, log = sb.run(ws, ["build"], a.timeout * 2)
        report["checks"]["build"] = {"pass": code == 0, "log": log[-800:]}
        per, sched, aud = {}, {"beats": [], "cues": [], "bars": [], "taps": []}, {"cue": [], "layer": [], "mix": []}
        for inp in INPUTS:
            want = ref.schedule(json.loads(inp.read_text()))
            out = outd / inp.stem
            code, log = sb.run(ws, ["export", str(inp), str(out)], a.timeout, inp=inp)
            got, err = sb.read_json(ws, out / "schedule.json")
            parts, notes = compare_schedule(got, want)
            for k, v in parts.items():
                sched[k].append(v)
            cue, layer, mix_ok, anotes = audio_checks(ws, out, want)
            aud["cue"].append(cue)
            aud["layer"].append(layer)
            aud["mix"].append(mix_ok)
            per[inp.stem] = {"exit": code, "schedule": parts, "schedule_notes": notes + ([err] if err else []),
                             "cue_onsets": round(cue, 3), "layers": round(layer, 3), "mix_ok": mix_ok, "audio_notes": anotes,
                             **({"log": log[-300:]} if code else {})}
        report["checks"]["inputs"] = per
        # determinism: export again, same schedule and same mix bytes
        det = False
        steady = HERE / "inputs" / "steady.json"
        sb.run(ws, ["export", str(steady), str(outd / "steady-again")], a.timeout, inp=steady)
        try:
            det = all(sb.safe_read(ws, outd / "steady-again" / f, binary=True) == sb.safe_read(ws, outd / "steady" / f, binary=True)
                      for f in ("schedule.json", "mix.wav"))
        except (OSError, ValueError):
            pass
        report["checks"]["determinism"] = det
        # browser hook: the schedule for the tempo replay
        tq = json.loads((HERE / "inputs" / "tempo.json").read_text())
        res, err = sb.browser(ws, {"cmd": "schedule", "input": tq}, (1280, 720))
        bparts, _ = compare_schedule(res, ref.schedule(tq))
        br = res is not None and all(v == 1 for v in bparts.values())
        report["checks"]["browser_hook"] = "exact" if br else (err or f"differs: {bparts}")
        n = len(INPUTS)
        avg = lambda xs: sum(xs) / max(1, n)  # noqa: E731
        report["points"] = {
            "schedule_beats (5)": round(5 * avg(sched["beats"]), 1),
            "schedule_cues (10)": round(10 * avg(sched["cues"]), 1),
            "schedule_bars_layers_mutes (10)": round(10 * avg(sched["bars"]), 1),
            "taps_calibration (5)": round(5 * avg(sched["taps"]), 1),
            "wav_cue_onsets_within_50ms (15)": round(15 * avg(aud["cue"]), 1),
            "wav_layers_silence_mutes (10)": round(10 * avg(aud["layer"]), 1),
            "wav_mix_follows_stems (5)": round(5 * sum(aud["mix"]) / n, 1),
            "determinism (5)": 5 if det else 0,
            "browser_hook (5)": 5 if br else 0,
        }
        report["scripted_total_of_70"] = round(sum(report["points"].values()), 1)
        claims = sb.claims(ws)
        observed = {"cue-onsets": all(c == 1 for c in aud["cue"]) and all(c == 1 for c in sched["cues"]),
                    "tempo-transition": per.get("tempo", {}).get("schedule", {}).get("beats") == 1 and per.get("tempo", {}).get("cue_onsets") == 1,
                    "mute": per.get("mutes", {}).get("layers") == 1, "calibration": all(t == 1 for t in sched["taps"]),
                    "determinism": det}
        report["unreproduced_claims"] = [k for k, v in observed.items() if claims.get(k) == "pass" and not v]
        report["self_report"] = claims
    sb.finish(report, a.out)


if __name__ == "__main__":
    main()
