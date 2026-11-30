#!/usr/bin/env python3
"""Build a two-model app showcase for the dashboard's Showcase view (and the phone gallery page) from a finished
head-to-head run.

  python3 scripts/build_showcase.py [--src DIR] [--out DIR] [--fragment]

--src   the run's data folder (default ~/bench-data/ink100-20261129), holding:
          apps-inkling/, apps-halogen/   NN-slug/index.html, summary.json, smoke.json, _shots/NN-slug.png
                                         (art16.py / halogen16.py and smoke.mjs, 29 Nov 2026)
          pinball/                       both-inkling-*/, both-halogen-*/ (both.py), both-play/ (playtest.mjs),
                                         run3-two-phase/ (the morning game) and verdicts.json (what the play test saw);
                                         the later rounds: sections-*, styled-* (sections.py) and fix-* (fix.py) with
                                         their {round}-smoke.json, {round}-play/ and verdicts.json "rounds"
--out   default runs/showcase/apps16-2026-11-29 (gitignored lab data, read by showcase.py)
--fragment  write index.html without <!doctype>/<head>, for publishing as a claude.ai page (which adds its own)

The apps are copied unchanged. The builder only adds the gallery page, a manifest, thumbnails and cover.jpg.
Needs Pillow for the thumbnails.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "showcase" / "two-model-gallery.html"
MODELS = ("inkling", "halogen")

# On-screen keys the phone gallery offers for apps that only read the keyboard (the apps are unchanged).
PADS = {
    "rocket-lander": [("◀", "ArrowLeft", "ArrowLeft"), ("▲", "ArrowUp", "ArrowUp"), ("▼", "ArrowDown", "ArrowDown"),
                      ("▶", "ArrowRight", "ArrowRight"), ("Space", " ", "Space"), ("R", "r", "KeyR")],
    "ore-drone": [("A", "a", "KeyA"), ("W", "w", "KeyW"), ("S", "s", "KeyS"), ("D", "d", "KeyD"),
                  ("Space", " ", "Space"), ("Enter", "Enter", "Enter")],
    "pinball": [("Left flipper", "z", "KeyZ"), ("Launch (hold)", " ", "Space"), ("Right flipper", "/", "Slash"),
                ("Enter", "Enter", "Enter")],
}
# Apps that read typing from an input nobody can tap (Halogen's trainer focuses a hidden, off-screen input from code;
# iOS opens the keyboard only for a tap), so the gallery offers a Keyboard button that forwards keystrokes.
HIDDEN_INPUT_TYPING = {("halogen", "typing-trainer")}
PINBALL_DESC = ("The same single-file pinball prompt as this morning (an original space table with flippers, plunger, "
                "bumpers, drop targets, a spinner, missions, Web Audio and a saved high score), sent to each box alone "
                "with planning capped at 4,096 tokens.")
# Later pinball rounds (29 Nov night, 30 Nov morning): (round, title, kicker, description). Verdicts come from
# verdicts.json "rounds"; none of these tables can be played.
ROUNDS = [
    ("sections", "Pinball, four-section prompt", "Four-section prompt · 29 Nov, 9:32 pm",
     "A longer prompt asking for four sections: the table's layout as data, a game design, the game as one HTML file, "
     "and assets and next steps. An original neon table, planning capped at 4,096 tokens."),
    ("styled", "Pinball, styled from a picture", "Style brief from a picture · 29 Nov, 10:38 pm",
     "The same four-section prompt with a visual style brief added. Each model first wrote its own brief from a picture "
     "of a pinball table's art (colours, glow, materials and mood only: no names, characters or layout)."),
    ("fix", "Pinball, after one fix turn", "One fix turn · 30 Nov, 8:19 am",
     "One follow-up turn on the styled tables: each model got its own earlier reply plus a play-tester's description of "
     "what went wrong at launch, and was asked for the complete corrected file (planning capped at 3,072 tokens). "
     "Neither fix made the table playable."),
]


def pad(slug):
    return [{"l": l, "key": k, "code": c} for l, k, c in PADS.get(slug, [])]


def flags(html, slug, model):
    canvas = "<canvas" in html.lower()
    touch = any(t in html for t in ("touchstart", "pointerdown", "pointermove"))
    typing = (model, slug) in HIDDEN_INPUT_TYPING
    return {"canvas": canvas, "bridge": canvas and not touch, "pad": pad(slug), "typing": typing}


def thumb(png, dest, size, crop=False):
    im = Image.open(png).convert("RGB")
    if crop:   # the table only: the bounding box of everything that is not the page background
        bg = im.getpixel((2, 2))
        mask = Image.eval(im.convert("L"), lambda v, b=sum(bg) // 3: 255 if abs(v - b) > 18 else 0)
        box = mask.getbbox()
        if box:
            im = im.crop(box)
    w, h = size
    s = max(w / im.width, h / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    left, top = (im.width - w) // 2, (im.height - h) // 2 if not crop else 0
    im = im.crop((left, top, left + w, top + h))
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "JPEG", quality=82, optimize=True)


def latest(folder, prefix):
    found = sorted(p for p in folder.glob(prefix + "*") if p.is_dir())
    if not found:
        sys.exit(f"missing {folder}/{prefix}*")
    return found[-1]


def build(src, out, fragment):
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    apps, meta = {}, {}
    for m in MODELS:
        d = src / f"apps-{m}"
        summary = json.loads((d / "summary.json").read_text())
        smoke = {r["name"]: r for r in json.loads((d / "smoke.json").read_text())}
        res = summary["results"]
        meta[m] = {"wall": summary["wall_s"], "tok_s": summary["total_tok_s"], "tokens": summary["total_tokens"],
                   "first": min(r["done_s"] for r in res)}
        for r in res:
            name = f"{r['i']:02d}-{r['slug']}"
            html = (d / name / "index.html").read_text()
            (out / "apps" / m).mkdir(parents=True, exist_ok=True)
            (out / "apps" / m / f"{name}.html").write_text(html)
            thumb(d / "_shots" / f"{name}.png", out / "thumbs" / m / f"{name}.jpg", (640, 400))
            plan = r["plan"]["tokens"] if "plan" in r else r["plan_tokens"]
            code = r["code"]["tokens"] if "code" in r else r["code_tokens"]
            a = apps.setdefault(r["i"], {"i": r["i"], "slug": r["slug"], "models": {}})
            a["models"][m] = {"file": f"apps/{m}/{name}.html", "thumb": f"thumbs/{m}/{name}.jpg", "done": r["done_s"],
                              "plan": plan, "code": code, "lines": r["html_lines"],
                              "errors": smoke[name]["errors"], **flags(html, r["slug"], m)}
    rows = [apps[i] for i in sorted(apps)]
    for a in rows:
        a["desc"] = DESCS[a["slug"]]

    pb = src / "pinball"
    verdicts = json.loads((pb / "verdicts.json").read_text())
    smoke = {r["name"]: r for r in json.loads((pb / "both-smoke.json").read_text())}
    item = {"i": len(rows), "slug": "pinball", "title": "Pinball", "extra": True, "desc": PINBALL_DESC,
            "kicker": "One bigger prompt, each box alone · 29 Nov, 8:40 pm", "models": {}}
    for m in MODELS:
        d = latest(pb, f"both-{m}-")
        st = json.loads((d / "stats.json").read_text())
        html = (d / "index.html").read_text()
        (out / "apps" / m / "16-pinball.html").write_text(html)
        thumb(pb / "both-play" / f"{d.name}-2-after-flips.png", out / "thumbs" / m / "16-pinball.jpg", (480, 640), crop=True)
        v = verdicts[m]
        item["models"][m] = {"file": f"apps/{m}/16-pinball.html", "thumb": f"thumbs/{m}/16-pinball.jpg",
                             "done": st["wall_s"], "plan": st["plan"]["tokens"], "code": st["code"]["tokens"],
                             "tok_s": st["code"]["tok_s"], "lines": st["html_lines"],
                             "errors": smoke[d.name]["errors"], "note": v["note"], "note_ok": v["plays"],
                             **flags(html, "pinball", m)}
    rows.append(item)
    for rnd, title, kicker, desc in ROUNDS:
        smoke = {r["name"]: r for r in json.loads((pb / f"{rnd}-smoke.json").read_text())}
        row = {"i": len(rows), "slug": f"pinball-{rnd}", "title": title, "extra": True, "desc": desc, "kicker": kicker,
               "models": {}}
        for m in MODELS:
            v = verdicts["rounds"][rnd][m]
            d = pb / v["run"]
            st = json.loads((d / "stats.json").read_text())
            html = (d / "index.html").read_text()
            name = f"{row['i']:02d}-pinball-{rnd}"
            (out / "apps" / m / f"{name}.html").write_text(html)
            thumb(pb / f"{rnd}-play" / f"{d.name}-2-after-flips.png", out / "thumbs" / m / f"{name}.jpg", (480, 640),
                  crop=True)
            row["models"][m] = {"file": f"apps/{m}/{name}.html", "thumb": f"thumbs/{m}/{name}.jpg",
                                "done": st["wall_s"], "plan": st["plan"]["tokens"], "code": st["reply"]["tokens"],
                                "unit": "reply tokens", "tok_s": st["reply"]["tok_s"], "lines": st["html_lines"],
                                "errors": smoke[d.name]["errors"], "note": v["note"], "note_ok": v["plays"],
                                **flags(html, "pinball", m)}
        rows.append(row)
    later = [verdicts["rounds"][r][m]["plays"] for r, *_ in ROUNDS for m in MODELS]

    (out / "apps" / "bonus").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(pb / "run3-two-phase" / "index.html", out / "apps" / "bonus" / "pinball.html")
    thumb(pb / "both-shots" / "run3-two-phase.png", out / "thumbs" / "bonus" / "pinball.jpg", (480, 640), crop=True)
    bonus = {"slug": "pinball", "file": "apps/bonus/pinball.html", "thumb": "thumbs/bonus/pinball.jpg",
             "canvas": True, "bridge": True, "pad": pad("pinball")}

    inkling, halogen = meta["inkling"], meta["halogen"]
    card = {"title": "Sixteen Apps, Two Models", "date": "29 Nov 2026", "cover": True,
            "summary": ("The same sixteen app prompts sent at once to tuned Inkling 2 Mini (strix1) and Halogen "
                        "Qwen3.8 Flash-Next (strix2), plus four pinball rounds on each box. Every app is the file the "
                        "model wrote, unedited; open one to run it."),
            "facts": [f"Inkling: all 16 in {inkling['wall'] / 60:.1f} min, {inkling['tok_s']:.0f} tok/s total",
                      f"Halogen: all 16 in {halogen['wall'] / 60:.1f} min, {halogen['tok_s']:.0f} tok/s total",
                      f"Pinball: {verdicts['inkling']['short']}; {verdicts['halogen']['short']}",
                      f"Three later pinball rounds: {sum(later)} of {len(later)} tables playable"]}
    shutil.copyfile(out / "thumbs" / "inkling" / "08-rocket-lander.jpg", out / "cover.jpg")
    manifest = {"card": card, "apps": rows, "bonus": bonus, "meta": meta}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))

    page = TEMPLATE.read_text().replace("/*MANIFEST*/", json.dumps(manifest, separators=(",", ":")))
    if not fragment:
        page = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
                '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
                + page.replace("</style>", "</style>\n</head>\n<body>", 1) + "\n</body>\n</html>\n")
    (out / "index.html").write_text(page)
    n = sum(1 for _ in out.rglob("*") if _.is_file())
    print(f"{out}: {len(rows)} prompts, {n} files")


def descs(src):
    """The app prompts, read as literals from art16.py (the file that sent them)."""
    import ast
    s = (src / "art16.py").read_text()
    apps = ast.literal_eval(s[s.index("APPS = [") + len("APPS = "): s.index("][:N]") + 1])
    return dict(apps)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", type=Path, default=Path.home() / "bench-data" / "ink100-20261129")
    ap.add_argument("--out", type=Path, default=ROOT / "runs" / "showcase" / "apps16-2026-11-29")
    ap.add_argument("--fragment", action="store_true")
    args = ap.parse_args()
    DESCS = descs(args.src)
    build(args.src, args.out, args.fragment)
