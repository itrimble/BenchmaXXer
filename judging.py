"""Blind judging of the rubric items no script can score (e.g. godot-golf: swing feedback & readability, evidence).

The README's rule: "Score the artifact blind before revealing model or host." A finished run whose score.json lists
`manual` items becomes an entry with a random code ("Entry K7QF"). Judges see only the code, the benchmark, the rubric
text from the benchmark's evaluator README, the saved workspace files and the game (extracted under the code, so no
path names the model). Model, host, harness, engine, tokens, transcript and the scripted score stay hidden until the
judge submits; the response then reveals them. Judgments are appended to ~/bench-data/judging/judgments.jsonl and never
edited; Rankings shows the mean per item across judges, labelled as blind-judged, next to the scripted points.

A score.json may also list `look` items ({key: top of scale}, e.g. godot-golf's course_look 0-10): blind ratings that
are never points. Judges see them as extra items marked "unscored"; they are stored under the judgment's "look" key,
never in "items", so they stay out of every total and are reported beside it. Only `manual` items make a run an entry.
"""
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import random
import re
import secrets

import artifact_preview
import runs_view

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("BENCH_DATA_DIR") or (Path.home() / "bench-data")).expanduser() / "judging"
ENTRIES = DATA / "entries.json"
JUDGMENTS = DATA / "judgments.jsonl"
CODE = re.compile(r"^[A-Z2-9]{4}$")
JUDGE = re.compile(r"^[\w .'-]{1,40}$")
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _locked(fn):
    DATA.mkdir(parents=True, exist_ok=True)
    with open(DATA / ".lock", "a") as lockf:
        fcntl.flock(lockf, fcntl.LOCK_EX)
        return fn()


def _entries():
    try:
        data = json.loads(ENTRIES.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _judgments():
    out = []
    try:
        lines = JUDGMENTS.read_text().splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and isinstance(item.get("items"), dict):
            out.append(item)
    return out


def rubric_descriptions(benchmark):
    """{normalised part name: description} from benchmarks/<id>/evaluator/README.md's scoring table."""
    if not isinstance(benchmark, str) or not re.fullmatch(r"[a-z0-9-]{1,60}", benchmark):
        return {}
    try:
        text = (ROOT / "benchmarks" / benchmark / "evaluator" / "README.md").read_text()
    except OSError:
        return {}
    out = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and cells[1].isdigit():
            out[cells[0].lower()] = cells[2].replace("`", "")
    return out


def _describe(key, descs):
    words = [w for w in key.lower().split("_") if w not in ("and", "of", "the", "a")]
    if not words:
        return key.replace("_", " "), ""
    for name, desc in descs.items():
        if all(w in name for w in words):
            return name, desc
    # Fallback: match best overlap (e.g. scene_clarity_companion_rescue_resize -> "scene, companion, rescue, resize",
    # evidence_quality -> "evidence", tombstones_retry_ghost_readability -> "tombstones, retry, ghost").
    best = (0.0, None, None)
    for name, desc in descs.items():
        hay = f"{name} {desc}".lower()
        name_hits = sum(1 for w in words if w in name)
        desc_hits = sum(1 for w in words if w in hay)
        score = (name_hits * 2 + desc_hits) / (len(words) * 3)
        if (name_hits >= 1 or desc_hits == len(words)) and score > best[0]:
            best = (score, name, desc)
    if best[0] >= 0.33 and best[1] is not None:
        return best[1], best[2]
    return key.replace("_", " "), ""


def _score_items(path, benchmark, field):
    data = runs_view.read_json(path / "score.json") or {}
    listed = data.get(field) if isinstance(data.get(field), dict) else {}
    descs = rubric_descriptions(benchmark)
    items = []
    for key, mx in listed.items():
        if isinstance(mx, (int, float)) and mx > 0 and re.fullmatch(r"[a-z0-9_]{1,60}", str(key)):
            name, desc = _describe(key, descs)
            items.append({"key": key, "name": name[:60], "max": mx, "how": desc[:400]})
    return items


def _manual_items(path, benchmark):
    return _score_items(path, benchmark, "manual")


def _look_items(path, benchmark):
    """Unscored blind ratings from score.json's `look` dict: shown beside the score, never added to any total."""
    manual = {it["key"] for it in _manual_items(path, benchmark)}
    return [it | {"unscored": True} for it in _score_items(path, benchmark, "look") if it["key"] not in manual]


def _judged_items(path, benchmark):
    """Everything a judge is asked about: the manual rubric items, then any unscored look ratings."""
    return _manual_items(path, benchmark) + _look_items(path, benchmark)


def _eligible():
    """Finished runs with manual rubric items and a saved workspace, as {run_id: (path, state)}."""
    out = {}
    for _, path in runs_view._candidates():
        state = runs_view.read_json(path / "state.json") or {}
        rid = state.get("run_id")
        if not rid or state.get("phase") not in ("done", "failed") or rid in out:
            continue
        if not (path / "workspace.tar.gz").is_file() or not _manual_items(path, state.get("benchmark")):
            continue
        out[rid] = (path, state)
    return out


def _code_for(rid, entries):
    for code, r in entries.items():
        if r == rid:
            return code
    while True:
        code = "".join(secrets.choice(ALPHABET) for _ in range(4))
        if code not in entries:
            entries[code] = rid
            return code


def queue(judge):
    """Entries this judge has not scored yet, shuffled, with nothing that identifies the model."""
    judge = (judge or "").strip()
    eligible = _eligible()

    def assign():
        entries = _entries()
        codes = {rid: _code_for(rid, entries) for rid in eligible}
        ENTRIES.write_text(json.dumps(entries, indent=1) + "\n")
        return codes

    codes = _locked(assign)
    done = {j["code"] for j in _judgments() if j.get("judge") == judge}
    try:
        titles = {b["id"]: b["title"] for b in json.loads((ROOT / "suite.json").read_text())["benchmarks"]}
    except (OSError, ValueError, KeyError):
        titles = {}
    import judging_ai
    ai_by_run = {}
    for rec in judging_ai.ai_records():
        ai_by_run.setdefault(rec.get("run_id"), []).append(rec)
    out = []
    for rid, (path, state) in eligible.items():
        code = codes[rid]
        bench = state.get("benchmark")
        items = _manual_items(path, bench)
        looks = _look_items(path, bench)
        recs = ai_by_run.get(rid) or []
        scored_keys = {r.get("item") for r in recs}
        ai_summary = {
            "scored_items": sum(1 for it in items if it["key"] in scored_keys),
            "total_items": len(items),
            "judges": len({r.get("judge") for r in recs}),
        }
        out.append({"code": code, "label": f"Entry {code}", "benchmark": bench,
                    "title": (titles or {}).get(bench) or bench, "judged_by_you": code in done,
                    "items": items + looks, "ai_summary": ai_summary,
                    "launch": [k for k in (artifact_preview.inspect_workspace(path).get("launch_kinds") or [])
                               if k in ("godot", "web")]})
    random.SystemRandom().shuffle(out)
    out.sort(key=lambda e: e["judged_by_you"])
    return {"entries": out, "judge": judge}


def _run_for(code):
    if not CODE.fullmatch(str(code or "")):
        raise ValueError("Invalid entry code.")
    rid = _entries().get(code)
    if not rid:
        raise ValueError("Unknown entry.")
    return rid


def files(code):
    rid = _run_for(code)
    path = runs_view.find_run(rid)
    tar = runs_view._tar_path(path, runs_view.read_json(path / "receipt.json"))
    if not tar:
        raise ValueError("No saved workspace for this entry.")
    return runs_view._tar_list(tar)


def file_text(code, rel):
    rid = _run_for(code)
    path = runs_view.find_run(rid)
    tar = runs_view._tar_path(path, runs_view.read_json(path / "receipt.json"))
    if not tar:
        raise ValueError("No saved workspace for this entry.")
    return runs_view._tar_read(tar, runs_view.check_path(rel))


def media(code, rel):
    return artifact_preview.read_media(_run_for(code), rel)


def play(code):
    rid = _run_for(code)
    kinds = artifact_preview.inspect_workspace(runs_view.find_run(rid)).get("launch_kinds") or []
    mode = "godot" if "godot" in kinds else "web" if "web" in kinds else None
    if not mode:
        raise ValueError("This entry has no playable Godot or web build.")
    res = artifact_preview.launch_on_mbp(rid, mode, dest=artifact_preview.PLAY_ROOT / "blind" / code)
    return {"ok": res.get("ok"), "mode": mode, "url": res.get("url"),
            "message": f"Opened Entry {code} ({'Godot game' if mode == 'godot' else 'web preview'}, sandboxed)."}


def submit(code, judge, scores, notes=""):
    rid = _run_for(code)
    judge = str(judge or "").strip()
    if not JUDGE.fullmatch(judge):
        raise ValueError("Enter a judge name (letters, numbers, spaces; up to 40).")
    path = runs_view.find_run(rid)
    state = runs_view.read_json(path / "state.json") or {}
    items = _manual_items(path, state.get("benchmark"))
    if not isinstance(scores, dict):
        raise ValueError("Scores must be an object.")
    clean = {}
    for item in items:
        val = scores.get(item["key"])
        if not isinstance(val, (int, float)) or isinstance(val, bool) or not 0 <= val <= item["max"]:
            raise ValueError(f"Score for {item['name']} must be a number from 0 to {item['max']}.")
        clean[item["key"]] = round(float(val), 2)
    look = {}
    for item in _look_items(path, state.get("benchmark")):  # optional: a judge may leave a rating out
        val = scores.get(item["key"])
        if val is None:
            continue
        if not isinstance(val, (int, float)) or isinstance(val, bool) or not 0 <= val <= item["max"]:
            raise ValueError(f"Rating for {item['name']} must be a number from 0 to {item['max']}.")
        look[item["key"]] = round(float(val), 2)
    record = {"code": code, "run_id": rid, "benchmark": state.get("benchmark"), "judge": judge, "items": clean,
              "notes": str(notes or "")[:2000], "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if look:
        record["look"] = look

    def append():
        if any(j.get("code") == code and j.get("judge") == judge for j in _judgments()):
            raise ValueError("You already judged this entry; judgments are not edited.")
        with open(JUDGMENTS, "a") as out:
            out.write(json.dumps(record) + "\n")

    _locked(append)
    score = state.get("score") or {}
    return {"ok": True, "reveal": {"model": state.get("model"), "host": state.get("host"),
                                   "harness": state.get("harness"), "run_id": rid,
                                   "scripted": score.get("scripted") if isinstance(score, dict) else None},
            "recorded": clean} | ({"recorded_look": look} if look else {})


def run_result(run_id):
    """Mean blind score per manual item across judges for one run, or None if nobody judged it. Unscored look ratings
    come back separately under "look" (mean over the judges who gave one) and are never part of "total"."""
    rows = [j for j in _judgments() if j.get("run_id") == run_id]
    if not rows:
        return None
    keys = sorted({k for j in rows for k in j["items"]})
    means = {k: round(sum(j["items"].get(k, 0) for j in rows) / len(rows), 2) for k in keys}
    out = {"items": means, "total": round(sum(means.values()), 2), "judges": len({j["judge"] for j in rows})}
    looks = {}
    for j in rows:
        for k, v in (j.get("look") if isinstance(j.get("look"), dict) else {}).items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                looks.setdefault(k, []).append(v)
    if looks:
        out["look"] = {k: round(sum(v) / len(v), 2) for k, v in sorted(looks.items())}
    return out
