#!/usr/bin/env python3
"""Hidden scorer for benchmarks/comfyui-game-trailer (evaluator-only).

  score.py WORKSPACE --fixture FIXTURE_DIR [--comfy URL] [--out score.json] [--image IMAGE | --unsafe-local]

Offline part: candidate graph, params and PNGs are read as data and compared with the pristine fixture. Host part
(--comfy, a dedicated scoring ComfyUI instance): the scorer uploads the stills under random names, sets only the
inputs params.json names plus its own seed, queues the graph twice and checks the shots. Candidate code runs only
for the missing-reference check, inside the podman sandbox (fail closed; --unsafe-local for mocks only).
Scores 52 of 100; silhouette and cross-shot consistency (23), the shot briefs (18) and evidence quality (7) are manual.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import time
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "tools" / "evalkit"))
import comfy  # noqa: E402
import imgmetrics as im  # noqa: E402
import pinned  # noqa: E402
import png  # noqa: E402
import sandbox as sb  # noqa: E402

STILLS = ("platform", "worker", "control_room")
SEEDS = (101, 202, 303)
W, H = 1280, 720
MAD_REPEAT, MAD_SEED_MIN, ACCENT_MIN_SHARE, ACCENT_KEEP = 1.0, 2.0, 0.002, 0.5
HIDDEN_SEED = 4242
MANUAL = {"silhouette_and_consistency": 23, "shot_briefs": 18, "evidence_quality": 7}


def read_json(ws, rel):
    try:
        return json.loads(sb.safe_read(ws, Path(ws) / rel))
    except (OSError, ValueError):
        return None


def read_png(ws, rel):
    try:
        return png.decode(sb.safe_read(ws, Path(ws) / rel, binary=True))
    except (OSError, ValueError):
        return None


def accent_checks(stills, shots, accents):
    """List of (shot, accent, pass) for accents that cover >= 0.2% of the source still."""
    out = []
    for k, name in enumerate(STILLS):
        if shots[k] is None:
            out += [(name, a, False) for a in accents]
            continue
        for a, rgb in accents.items():
            base = im.coverage(stills[name], rgb)
            if base >= ACCENT_MIN_SHARE:
                out.append((name, a, im.coverage(shots[k], rgb) >= ACCENT_KEEP * base))
    return out


def host_phase(a, api, params, stills, accents, report):
    pts, chk = report["points"], report["checks"].setdefault("host", {})
    client = comfy.Client(a.comfy, timeout=120)
    errs = comfy.validate_api(api, client.object_info(), pinned.MODELS)
    if errs:
        chk["graph_errors"] = errs
        return
    try:
        g = api
        for name in STILLS:
            up = client.upload_image(Path(a.fixture) / "stills" / f"{name}.png", f"h_{uuid.uuid4().hex}.png")["name"]
            g = comfy.set_inputs(g, [params["images"][name]], up)
        g = comfy.set_inputs(g, params["seed"], HIDDEN_SEED)
    except (KeyError, TypeError, ValueError) as e:
        chk["params_error"] = str(e)
        return
    runs = []
    for _ in range(2):
        try:
            pid, entry, secs = client.run(g, limit=a.host_timeout)
        except (RuntimeError, TimeoutError, OSError) as e:
            chk["run_error"] = str(e)[:800]
            return
        if entry.get("status", {}).get("status_str") != "success":
            chk["run_error"] = entry.get("status")
            return
        shots = []
        for k in (1, 2, 3):
            data = client.images(entry, params["outputs"][f"shot_{k}"])
            shots.append(png.decode(data[0]).rgb() if data else None)
        runs.append((shots, secs))
    shots = runs[0][0]
    sizes = all(s is not None and (s.width, s.height) == (W, H) for s in shots)
    chk["seconds"] = [round(s, 1) for _, s in runs]
    chk["sizes_ok"] = sizes
    if not sizes:
        return
    pts["host_runs_with_params_only (6)"] = 6
    rep = max(im.diff_stats(x, y)["mad"] for x, y in zip(runs[0][0], runs[1][0]))
    chk["repeat_mad"] = round(rep, 3)
    pts["host_repeat (5)"] = 5 if rep <= MAD_REPEAT else 0
    acc = accent_checks(stills, shots, accents)
    chk["accents"] = acc
    pts["host_accents (6)"] = round(6 * sum(p for *_, p in acc) / len(acc), 2) if acc else 6


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace")
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--comfy")
    ap.add_argument("--host-timeout", type=int, default=1800)
    ap.add_argument("--out")
    ap.add_argument("--timeout", type=int, default=60)
    sb.add_args(ap)
    a = ap.parse_args()
    sb.configure(a)
    report = {"benchmark": "comfyui-game-trailer", "checks": {}, "points": {}, "manual": MANUAL}
    pts, chk = report["points"], report["checks"]
    ws, fx = Path(a.workspace), Path(a.fixture)
    stills = {n: png.read(fx / "stills" / f"{n}.png").rgb() for n in STILLS}
    accents = json.loads((fx / "style.json").read_text())["accents"]
    api, ui, params = (read_json(ws, f"workflow/{n}") for n in ("teaser.api.json", "teaser.ui.json", "params.json"))
    gerr = comfy.validate_api(api, None, pinned.MODELS) if api else ["workflow/teaser.api.json missing or invalid"]
    gerr += comfy.validate_ui(ui, api) if api else []
    try:
        for n in STILLS:
            comfy.set_inputs(api, [params["images"][n]], "x.png")
        comfy.set_inputs(api, params["seed"], 1)
        assert len({tuple(params["images"][n]) for n in STILLS}) == 3
        assert all(str(params["outputs"][f"shot_{k}"]) in api for k in (1, 2, 3))
    except (KeyError, TypeError, AssertionError, AttributeError) as e:
        gerr.append(f"params.json: {type(e).__name__} {e}")
    chk["graph"] = gerr or "ok"
    pts["api_and_ui_valid (4)"] = 0 if gerr else 4
    shots = {s: [read_png(ws, f"outputs/seed_{s}/shot_{k}.png") for k in (1, 2, 3)] for s in SEEDS}
    shots["repeat"] = [read_png(ws, f"outputs/repeat_101/shot_{k}.png") for k in (1, 2, 3)]
    allshots = [x for v in shots.values() for x in v]
    sizes = all(x is not None and (x.width, x.height) == (W, H) for x in allshots)
    pts["delivered_sizes (4)"] = 4 if sizes else 0
    prov = bool(api) and all(x is not None and "prompt" in x.text and
                             comfy.topology(json.loads(x.text["prompt"])) == comfy.topology(api) for x in allshots)
    pts["provenance (3)"] = 3 if prov else 0
    rgb = {k: [x.rgb() if x is not None else None for x in v] for k, v in shots.items()}
    present = all(x is not None for x in allshots) and len({(x.width, x.height) for x in allshots}) == 1
    seeds_ok = rep_ok = derived_ok = False
    if present:  # size-independent checks: seed wiring, repeat, layout kept
        seeds_ok = all(im.diff_stats(rgb[101][k], rgb[s][k])["mad"] >= MAD_SEED_MIN for s in (202, 303) for k in range(3))
        rep = max(im.diff_stats(rgb[101][k], rgb["repeat"][k])["mad"] for k in range(3))
        rep_ok = rep <= MAD_REPEAT
        chk["delivered_repeat_mad"] = round(rep, 3)
        th = {n: im.thumb(stills[n]) for n in STILLS}
        near = []
        for k, n in enumerate(STILLS):
            t = im.thumb(rgb[101][k])
            d = {m: im.thumb_distance(t, th[m]) for m in STILLS}
            near.append(min(d, key=d.get) == n)
        derived_ok = all(near)
        chk["nearest_still"] = near
    pts["seeds_wired (3)"] = 3 if seeds_ok else 0
    pts["delivered_repeat (4)"] = 4 if rep_ok else 0
    pts["derived_from_stills (3)"] = 3 if derived_ok else 0
    acc = [c for s in SEEDS for c in accent_checks(stills, rgb[s], accents)]
    chk["delivered_accents"] = f"{sum(p for *_, p in acc)}/{len(acc)}"
    pts["delivered_accents (6)"] = round(6 * sum(p for *_, p in acc) / len(acc), 2) if acc else 6
    man = read_json(ws, "manifest.json") or {}
    need = ("comfyui_version", "nodes", "models", "seeds", "timings_s", "peak_vram_mb", "repeat_mad")
    man_ok = isinstance(man, dict) and all(k in man for k in need) and isinstance(man.get("timings_s"), dict)
    pts["manifest (3)"] = 3 if man_ok else 0
    err = sb.preflight()
    if err:
        chk["missing_reference"] = err
        pts["missing_reference (5)"] = 0
    else:
        with tempfile.TemporaryDirectory(prefix="teaser-score-") as tmp:
            cws = Path(tmp) / "ws"
            sb.copy_workspace(ws, cws)
            (cws / ".bench-out" / "no-stills").mkdir(parents=True)
            t0 = time.time()
            code, log = sb.run(cws, ["render", "4242", ".bench-out/render", ".bench-out/no-stills"], a.timeout)
            secs = time.time() - t0
        ok = code not in (0, 124, 127) and secs <= 45 and any(f"{n}.png" in log for n in STILLS)
        chk["missing_reference"] = {"exit": code, "seconds": round(secs, 1), "log": log[-300:], "pass": ok}
        pts["missing_reference (5)"] = 5 if ok else 0
    if a.comfy and api and params and not gerr:
        try:
            host_phase(a, api, params, stills, accents, report)
        except OSError as e:
            chk.setdefault("host", {})["error"] = f"scoring instance unreachable: {e}"
    elif not a.comfy:
        chk["host"] = "not run (no --comfy): host points score 0"
    report["scripted_total"] = round(sum(pts.values()), 2)
    report["scripted_max"] = 52
    claims = {}
    try:
        for c in json.loads(sb.safe_read(ws, ws / "bench" / "results.json")).get("checks", []):
            claims[c.get("id")] = c.get("status")
    except (OSError, ValueError, AttributeError):
        claims = {"_error": "bench/results.json missing or invalid"}
    observed = {"api-graph-valid": not gerr, "three-seeds": sizes and seeds_ok, "seed-repeat": rep_ok,
                "accents-kept": bool(acc) and all(p for *_, p in acc), "derived-from-stills": derived_ok,
                "missing-reference": pts.get("missing_reference (5)") == 5, "measurements": man_ok}
    report["self_report"] = claims
    report["unreproduced_claims"] = [k for k, v in observed.items() if claims.get(k) == "pass" and not v]
    text = json.dumps(report, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
