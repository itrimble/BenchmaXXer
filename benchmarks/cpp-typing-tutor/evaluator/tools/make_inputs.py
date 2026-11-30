"""Regenerates evaluator/inputs/*.json for cpp-typing-tutor (seeded; evaluator-only)."""
import json, random
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "inputs"
LAKE = "The lamp by the lake burns low, and the night ferry waits for nobody at all."
CAFE = "Café crème at noon — naïve résumé, 3 × 4 → 12 €, “quoted” and ‘single’ too."
EMOJI = "Größe zählt nicht 🙂 aber Übung schon; señor Ñandú ist 🦆 schnell."
POEM = "red kite\nover the quarry\nsalt wind"
LONG = ("Every evening the old signal tower counted ships that never came, "
        "and every morning it began the count again with patient, rusted gears. ") * 3


def typist(text, rng, ms=180, jitter=40, err=0.0, fix=0.0, t=1000, stop_ms=None, wrong="qzx"):
    """Simulated keystrokes: with probability err a wrong key; then with probability fix it is corrected."""
    ev, i = [], 0
    while i < len(text):
        t += ms + rng.randint(-jitter, jitter)
        ch = text[i]
        key = "ENTER" if ch == "\n" and rng.random() < 0.5 else ch
        if rng.random() < err:
            ev.append({"t_ms": t, "key": rng.choice(wrong)})
            if rng.random() < fix:
                t += ms
                ev.append({"t_ms": t, "key": "BACKSPACE"})
                t += ms
                ev.append({"t_ms": t, "key": key})
        else:
            ev.append({"t_ms": t, "key": key})
        i += 1
        if stop_ms is not None and t - ev[0]["t_ms"] > stop_ms:
            break
    return ev


def write(name, obj):
    (OUT / f"{name}.json").write_text(json.dumps(obj, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    OUT.mkdir(exist_ok=True)
    rng = random.Random(3)
    write("clean", {"mode": "race", "text": LAKE, "events": typist(LAKE, rng, ms=170)})
    write("errors", {"mode": "race", "text": CAFE, "events": typist(CAFE, rng, ms=210, err=0.15, fix=0.6)})
    write("timeout", {"mode": "race", "text": LONG, "events": typist(LONG, rng, ms=300, err=0.05, fix=0.5)})
    write("unfinished", {"mode": "race", "text": LONG, "events": typist(LONG, rng, ms=200, err=0.05, fix=0.0, stop_ms=25000)})
    ev = [{"t_ms": 500, "key": "BACKSPACE"}, {"t_ms": 650, "key": "SHIFT"}] + typist(POEM, rng, ms=230, err=0.2, fix=0.5, t=650)
    ev = ev[:-4] + [{"t_ms": ev[-5]["t_ms"] + 300, "key": "TAB"}, {"t_ms": ev[-5]["t_ms"] + 600, "key": "CTRL_A"}]
    write("practice", {"mode": "practice", "text": POEM, "events": ev})
    write("unicode", {"mode": "race", "text": EMOJI, "events": typist(EMOJI, rng, ms=190, err=0.2, fix=0.3, wrong="u🙃s")})
    # persistence chain: one store, five sessions in order (A, B slower, P practice fast, C faster, D)
    write("chain1_a", {"mode": "race", "text": LAKE, "events": typist(LAKE, rng, ms=220, err=0.05, fix=0.5)})
    write("chain2_b", {"mode": "race", "text": LAKE, "events": typist(LAKE, rng, ms=300, err=0.05, fix=0.5)})
    write("chain3_p", {"mode": "practice", "text": LAKE, "events": typist(LAKE, rng, ms=120)})
    write("chain4_c", {"mode": "race", "text": LAKE, "events": typist(LAKE, rng, ms=160, err=0.03, fix=1.0)})
    write("chain5_d", {"mode": "race", "text": LAKE, "events": typist(LAKE, rng, ms=200, err=0.08, fix=0.5, stop_ms=9000)})


if __name__ == "__main__":
    main()
