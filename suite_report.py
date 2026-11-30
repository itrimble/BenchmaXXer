"""Suite summaries from receipts, recomputed on every lab-map build, so a suite's report is there as soon as its
last cell lands. Models are compared only on the benchmarks they all scored, at the same prompt version, because a
model that skipped the hard ones would otherwise look better.

A suite is the run-id prefix before the benchmark id (v3-glm-cpp-voxel-opencode-... -> v3-glm). Single runs with
timestamped ids are left out.
"""
import json
from pathlib import Path

RUNS = Path.home() / "bench-data" / "runs"


def _num(value):
    """A receipt or score-file number, or None when it is missing or not a number (score files are not trusted)."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def cells(runs=RUNS):
    out = []
    for path in runs.glob("*/receipt.json"):
        try:
            r = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        bench, rid = r.get("benchmark") or "", r.get("run_id") or path.parent.name
        cut = rid.find(f"-{bench}-") if bench else -1
        if cut <= 0 or rid[:1].isdigit():
            continue
        summary = r.get("score_summary") or {}
        model = (r.get("model") or {}).get("id") if isinstance(r.get("model"), dict) else r.get("model")
        out.append({"suite": rid[:cut], "bench": bench, "model": model, "error": r.get("error"),
                    "score": _num(summary.get("scripted")), "of": _num(summary.get("of")), "timed_out": bool(r.get("timed_out")),
                    "wall_s": _num(r.get("wall_s")) or 0, "version": (r.get("prompt") or {}).get("version"),
                    "ended": _num(r.get("ended")) or _num(r.get("started")) or 0})
    return out


def report(runs=RUNS):
    rows = cells(runs)
    suites = {}
    for c in rows:
        s = suites.setdefault(c["suite"], {"suite": c["suite"], "models": set(), "version": c["version"], "scored": 0,
                                           "failed": 0, "timeouts": 0, "ended": 0, "reasons": {}})
        s["models"].add(c["model"])
        s["version"] = s["version"] or c["version"]
        s["ended"] = max(s["ended"], c["ended"])
        if c["error"] or c["score"] is None:
            s["failed"] += 1
            # "RuntimeError: comfyui-game-trailer: fixture blocked: ..." -> "fixture blocked"
            key = (c["error"] or "no score").split(": ")[-1 if ": " not in (c["error"] or "") else min(2, (c["error"] or "").count(": "))][:40]
            s["reasons"][key] = s["reasons"].get(key, 0) + 1
        else:
            s["scored"] += 1
            s["timeouts"] += c["timed_out"]
    summaries = sorted(({**s, "models": sorted(m for m in s["models"] if m)} for s in suites.values()),
                       key=lambda s: -s["ended"])
    # same-set comparison per prompt version: benchmarks every compared model scored
    compare = []
    for version in sorted({c["version"] for c in rows if c["version"]}, reverse=True):
        scored = [c for c in rows if c["version"] == version and not c["error"] and c["score"] is not None and c["of"]]
        by_model = {}
        for c in sorted(scored, key=lambda c: c["ended"]):
            by_model.setdefault(c["model"], {})[c["bench"]] = c   # newest cell per benchmark wins
        if len(by_model) < 2:
            continue
        shared = set.intersection(*(set(v) for v in by_model.values()))
        if not shared:
            continue
        table = []
        for model, benches in by_model.items():
            got = sum(benches[b]["score"] for b in shared)
            total = sum(benches[b]["of"] for b in shared)
            table.append({"model": model, "pct": round(100 * got / total, 1), "got": round(got, 1), "of": total,
                          "timeouts": sum(benches[b]["timed_out"] for b in shared),
                          "avg_min": round(sum(benches[b]["wall_s"] for b in shared) / len(shared) / 60)})
        compare.append({"version": version, "benchmarks": sorted(shared), "rows": sorted(table, key=lambda r: -r["pct"])})
    return {"suites": summaries, "compare": compare}
