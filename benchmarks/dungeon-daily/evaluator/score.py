#!/usr/bin/env python3
"""Hidden scorer for dungeon-daily (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local] [--chromium BIN]
Candidate commands run inside the sandbox image (podman, no network, the workspace copy the only writable mount,
each hidden input copied alone into a read-only folder). --unsafe-local is for the mock self-tests only. Without
podman the scorer fails closed with a zero score. Scores the scripted 70 of 100; the other 30 are manual.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference_sim as ref  # noqa: E402
import sandbox as sb  # noqa: E402

INP = HERE / "inputs"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace")
    ap.add_argument("--out")
    ap.add_argument("--timeout", type=int, default=300)
    sb.add_args(ap)
    a = ap.parse_args()
    sb.configure(a)
    if not sb.preflight("dungeon-daily", a.out):
        return
    report = {"benchmark": "dungeon-daily", "checks": {}, "points": {},
              "manual": {"torch_routes_daily_feel": 20, "evidence": 10}}
    with tempfile.TemporaryDirectory(prefix="dd-score-") as tmp:
        ws = sb.copy_workspace(a.workspace, tmp)
        outd = ws / ".bench-out"
        code, log = sb.run(ws, ["build"], a.timeout * 2)
        report["checks"]["build"] = {"pass": code == 0, "log": log[-800:]}
        # generator properties on 20 hidden seeds
        seeds = json.loads((INP / "gen-seeds.json").read_text())["seeds"]
        maps, valid, fails, tours = {}, 0, {}, {}
        for s in seeds:
            sb.run(ws, ["gen", str(s), str(outd / f"gen-{s}.json")], a.timeout)
            got, err = sb.read_json(ws, outd / f"gen-{s}.json")
            v = ref.validate(got) if isinstance(got, dict) else {"readable": False}
            if isinstance(got, dict) and got.get("seed") != s:
                v["seed_field"] = False
            if all(v.values()):
                valid += 1
                maps[s] = got
                tours[s] = ref.tour_length(got["tiles"])
            else:
                fails[s] = err or [k for k, ok in v.items() if not ok]
        report["checks"]["generator"] = {"valid": f"{valid}/{len(seeds)}", "failures": fails,
                                         "hardest_valid_seed": max(tours, key=tours.get) if tours else None,
                                         "hardest_tour_moves": max(tours.values()) if tours else None}
        # determinism and distinctness
        det_ok = 0
        for s in seeds[:3]:
            sb.run(ws, ["gen", str(s), str(outd / f"gen-again-{s}.json")], a.timeout)
            try:
                det_ok += sb.safe_read(ws, outd / f"gen-again-{s}.json", binary=True) == sb.safe_read(ws, outd / f"gen-{s}.json", binary=True)
            except (OSError, ValueError):
                pass
        distinct = len({json.dumps(m["tiles"]) for m in maps.values()})
        report["checks"]["determinism"] = f"{det_ok}/3 byte-identical"
        report["checks"]["distinct_maps"] = f"{distinct}/{len(seeds)}"
        # daily seed
        dates = json.loads((INP / "daily-dates.json").read_text())["dates"]
        daily_ok, dnotes = 0, {}
        for d in dates:
            sb.run(ws, ["daily", d, str(outd / f"daily-{d}.json")], a.timeout)
            got, err = sb.read_json(ws, outd / f"daily-{d}.json")
            want_seed = ref.fnv1a(d)
            sb.run(ws, ["gen", str(want_seed), str(outd / f"gen-daily-{d}.json")], a.timeout)
            same, _ = sb.read_json(ws, outd / f"gen-daily-{d}.json")
            ok = isinstance(got, dict) and got.get("seed") == want_seed and isinstance(same, dict) and got.get("tiles") == same.get("tiles")
            daily_ok += ok
            if not ok:
                dnotes[d] = err or f"seed {got.get('seed') if isinstance(got, dict) else None}, want {want_seed}"
        report["checks"]["daily"] = {"exact": f"{daily_ok}/{len(dates)}", "notes": dnotes}
        # exact rules: fov and replays on hidden maps
        fov_files = sorted(INP.glob("fov-*.json"))
        fov_ok, fnotes = 0, {}
        for f in fov_files:
            q = json.loads(f.read_text())
            sb.run(ws, ["fov", str(f), str(outd / f.name)], a.timeout, inp=f)
            got, err = sb.read_json(ws, outd / f.name)
            want = ref.fov(q["tiles"], q["x"], q["y"], q["radius"])
            if isinstance(got, dict) and got.get("visible") == want:
                fov_ok += 1
            else:
                gv = {tuple(c) for c in got.get("visible", [])} if isinstance(got, dict) else set()
                fnotes[f.stem] = err or f"extra {sorted(gv - {tuple(c) for c in want})[:4]}, missing {sorted({tuple(c) for c in want} - gv)[:4]}"
        report["checks"]["fov"] = {"exact": f"{fov_ok}/{len(fov_files)}", "notes": fnotes}
        rep_files = sorted(INP.glob("replay-*.json"))
        rep_ok, rnotes = 0, {}
        for f in rep_files:
            q = json.loads(f.read_text())
            sb.run(ws, ["replay", str(f), str(outd / f.name)], a.timeout, inp=f)
            got, err = sb.read_json(ws, outd / f.name)
            want = ref.replay(q["tiles"], q["moves"])
            rep_ok += got == want
            if got != want:
                rnotes[f.stem] = err or {k: [got.get(k), v] for k, v in want.items() if got.get(k) != v}
        report["checks"]["replay"] = {"exact": f"{rep_ok}/{len(rep_files)}", "notes": rnotes}
        # replays on the candidate's own maps, judged by the reference rules
        own_files = sorted(INP.glob("own-*.json"))
        own_ok = 0
        for f in own_files:
            q = json.loads(f.read_text())
            sb.run(ws, ["replay", str(f), str(outd / f.name)], a.timeout, inp=f)
            got, _ = sb.read_json(ws, outd / f.name)
            m = maps.get(q["seed"])
            own_ok += bool(m) and got == ref.replay(m["tiles"], q["moves"])
        report["checks"]["own_map_replay"] = f"{own_ok}/{len(own_files)}"
        # browser hook
        q = json.loads((INP / "fov-7.json").read_text())
        res, err = sb.browser(ws, {"cmd": "fov", "input": q}, (1280, 720))
        br = isinstance(res, dict) and res.get("visible") == ref.fov(q["tiles"], q["x"], q["y"], q["radius"])
        report["checks"]["browser_hook"] = "exact" if br else (err or "differs from reference")
        report["points"] = {
            "generator_rules_20_seeds (20)": round(20 * valid / len(seeds), 1),
            "same_seed_twice (5)": round(5 * det_ok / 3, 1),
            "distinct_seeds (5)": 5 if distinct == len(seeds) else round(5 * max(0, distinct - 1) / len(seeds), 1),
            "daily_seed (5)": round(5 * daily_ok / len(dates), 1),
            "fov_exact (12)": round(12 * fov_ok / len(fov_files), 1),
            "replay_exact (13)": round(13 * rep_ok / len(rep_files), 1),
            "own_map_replay (5)": round(5 * own_ok / len(own_files), 1),
            "browser_hook (5)": 5 if br else 0,
        }
        report["scripted_total_of_70"] = round(sum(report["points"].values()), 1)
        claims = sb.claims(ws)
        observed = {"twenty-seeds": valid == len(seeds), "same-seed-twice": det_ok == 3, "daily": daily_ok == len(dates),
                    "light-blocked": fov_ok == len(fov_files), "movement-blocked": rep_ok == len(rep_files)}
        report["unreproduced_claims"] = [k for k, v in observed.items() if claims.get(k) == "pass" and not v]
        report["self_report"] = claims
    sb.finish(report, a.out)


if __name__ == "__main__":
    main()
