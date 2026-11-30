"""Reference for the Prism Live Mix spec (evaluator-only; never shown to candidates).

`schedule(inp)` is the exact reference schedule. `render(inp, sched)` is ONE valid synthesiser (the candidate writes
their own sounds; the scorer only checks onsets, silence and level), used by the mock candidates.
`analyse` helpers read 16-bit mono WAVs with the standard library.
CLI (mock candidates): reference_sim.py export IN.json OUT_DIR
"""
from array import array
import json
import math
from pathlib import Path
import sys
import wave

RATE = 22050
LAYERS = ("pulse", "groove", "lead")
PRIORITY = {"clear": 4, "combo": 3, "match": 2, "miss": 1}
GAIN = {"match": None, "combo": 2, "clear": 4, "miss": -3}


def schedule(inp):
    dur = float(inp["duration_ms"])
    events = sorted(enumerate(inp.get("events", [])), key=lambda p: (p[1]["t_ms"], p[0]))
    events = [e for _, e in events]
    tempos = [e for e in events if e["type"] == "tempo"]
    # beats: tempo requests take effect at the first bar line at or after the request; the latest request wins
    beats, t, period, i, ti = [], 0.0, 60000.0 / inp["bpm"], 0, 0
    while t < dur:
        if i % 4 == 0:
            latest = None
            while ti < len(tempos) and tempos[ti]["t_ms"] - 0.5 <= t:
                latest, ti = tempos[ti], ti + 1
            if latest:
                period = 60000.0 / latest["bpm"]
        beats.append(t)
        t += period
        i += 1
    nxt = t                                                    # first beat at or after the end (for the last half)
    grid = []
    for k, b in enumerate(beats):
        after = beats[k + 1] if k + 1 < len(beats) else nxt
        grid += [b, (b + after) / 2.0]
    # cues: each board event snaps to the first eighth-note grid point at or after it
    cues = {}
    for e in events:
        if e["type"] not in PRIORITY:
            continue
        g = next((p for p in grid if p >= e["t_ms"] - 0.5), None)
        if g is None or g >= dur:
            continue
        c = cues.setdefault(g, {"t_ms": g, "type": e["type"], "events": 0})
        c["events"] += 1
        if PRIORITY[e["type"]] > PRIORITY[c["type"]]:
            c["type"] = e["type"]
    # energy and layers per bar
    bars, energy, ei = [], 0, 0
    board = [e for e in events if e["type"] in PRIORITY]
    for k in range(0, len(beats), 4):
        start = beats[k]
        if k:
            prev = beats[k - 4]
            active = False
            while ei < len(board) and board[ei]["t_ms"] - 0.5 < start:
                e = board[ei]
                energy += (int(e.get("size", 3)) - 2) if e["type"] == "match" else GAIN[e["type"]]
                energy = max(0, min(8, energy))
                active |= e["type"] != "miss" and e["t_ms"] - 0.5 >= prev
                ei += 1
            if not active:
                energy = max(0, energy - 1)
        layers = ["pulse"] + (["groove"] if energy >= 2 else []) + (["lead"] if energy >= 5 else [])
        bars.append({"bar": k // 4, "t_ms": start, "energy": energy, "layers": layers})
    # mutes
    mutes, open_ = [], {}
    for e in events:
        if e["type"] == "mute" and e["layer"] not in open_:
            open_[e["layer"]] = e["t_ms"]
        elif e["type"] == "unmute" and e["layer"] in open_:
            mutes.append({"layer": e["layer"], "from_ms": open_.pop(e["layer"]), "to_ms": e["t_ms"]})
    mutes += [{"layer": layer, "from_ms": t0, "to_ms": dur} for layer, t0 in open_.items()]
    mutes.sort(key=lambda m: (m["from_ms"], m["layer"]))
    # taps against the quarter-note grid, shifted by the calibration offset
    cal, taps, score = float(inp.get("calibration_ms", 0)), [], 0
    for tap in inp.get("taps", []):
        x = tap - cal
        bi = min(range(len(beats)), key=lambda j: (abs(x - beats[j]), j))
        off = x - beats[bi]
        grade = "perfect" if abs(off) <= 50 else "good" if abs(off) <= 100 else "miss"
        score += {"perfect": 300, "good": 100, "miss": 0}[grade]
        taps.append({"t_ms": tap, "beat": bi, "offset_ms": round(off, 3), "grade": grade})
    r3 = lambda v: round(v, 3)  # noqa: E731
    return {"samples": round(dur * RATE / 1000), "beats": [r3(b) for b in beats],
            "cues": [dict(c, t_ms=r3(c["t_ms"])) for c in sorted(cues.values(), key=lambda c: c["t_ms"])],
            "bars": [dict(b, t_ms=r3(b["t_ms"])) for b in bars], "mutes": mutes, "taps": taps, "tap_score": score}


# ---------------------------------------------------------------- one valid synthesiser
def _tone(freq, ms, amp, noise=False):
    n = int(ms * RATE / 1000)
    out, seed = [], 12345
    for i in range(n):
        env = (1 - i / n) ** 2
        if noise:
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            v = (seed / 0x3FFFFFFF - 1.0)
        else:
            v = math.sin(2 * math.pi * freq * i / RATE)
        out.append(amp * env * v)
    return out


def render(inp, s):
    n = s["samples"]
    stems = {k: [0.0] * n for k in (*LAYERS, "cues")}
    beats = s["beats"]
    sounds = {"pulse": _tone(82.4, 180, 0.5), "groove": _tone(0, 60, 0.25, noise=True),
              "lead": [_tone(440 * 2 ** (st / 12), 220, 0.3) for st in (0, 3, 7, 10)],
              "cue": {"match": _tone(880, 90, 0.6), "combo": _tone(1175, 110, 0.6), "clear": _tone(1568, 130, 0.6),
                      "miss": _tone(220, 120, 0.6)}}

    def put(stem, at_ms, snd):
        a = round(at_ms * RATE / 1000)
        buf = stems[stem]
        for j, v in enumerate(snd[: max(0, n - a)]):
            buf[a + j] += v

    for bar in s["bars"]:
        k = bar["bar"] * 4
        for j in range(k, min(k + 4, len(beats))):
            put("pulse", beats[j], sounds["pulse"])
            nxt = beats[j + 1] if j + 1 < len(beats) else beats[j] + (beats[j] - beats[j - 1] if j else 500)
            if "groove" in bar["layers"]:
                put("groove", beats[j], sounds["groove"])
                put("groove", (beats[j] + nxt) / 2, sounds["groove"])
            if "lead" in bar["layers"]:
                put("lead", beats[j], sounds["lead"][j % 4])
    for c in s["cues"]:
        put("cues", c["t_ms"], sounds["cue"][c["type"]])
    for m in s["mutes"]:
        a, b = round(m["from_ms"] * RATE / 1000), min(n, round(m["to_ms"] * RATE / 1000))
        buf = stems[m["layer"]]
        for i in range(a, b):
            buf[i] = 0.0
    mix = [0.0] * n
    for buf in stems.values():
        for i, v in enumerate(buf):
            mix[i] += v * 0.5
    return stems, mix


def write_wav(path, samples):
    data = array("h", (max(-32767, min(32767, int(round(v * 32767)))) for v in samples))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.tobytes())


def export(inp, out):
    out = Path(out)
    (out / "stems").mkdir(parents=True, exist_ok=True)
    s = schedule(inp)
    stems, mix = render(inp, s)
    for k, buf in stems.items():
        write_wav(out / "stems" / f"{k}.wav", buf)
    write_wav(out / "mix.wav", mix)
    (out / "schedule.json").write_text(json.dumps(s, separators=(",", ":")) + "\n")


# ---------------------------------------------------------------- analysis helpers (scorer)
def read_wav(data):
    """data: bytes of a WAV file. Returns (rate, channels, width, samples as array('h')) or raises ValueError."""
    import io
    with wave.open(io.BytesIO(data), "rb") as w:
        rate, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError(f"sample width {width}, want 2")
    a = array("h")
    a.frombytes(raw[: len(raw) // 2 * 2])
    if sys.byteorder == "big":
        a.byteswap()
    return rate, ch, width, a


def onsets(samples, silence_ms=20, level=0.01, window_ms=20):
    """Onset = first non-zero sample after at least `silence_ms` of exact digital silence, counted only if the level
    reaches `level` (fraction of full scale) within `window_ms` after it."""
    need, thr, win = int(silence_ms * RATE / 1000), int(level * 32767), int(window_ms * RATE / 1000)
    out, last_nz, n = [], -10 ** 9, len(samples)
    for i in range(n):
        if samples[i] != 0:
            if i - last_nz - 1 >= need and max(abs(v) for v in samples[i:i + win]) >= thr:
                out.append(i)
            last_nz = i
    return out


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "export":
        export(json.loads(Path(sys.argv[2]).read_text()), sys.argv[3])
    else:
        sys.exit("usage: reference_sim.py export IN.json OUT_DIR")
