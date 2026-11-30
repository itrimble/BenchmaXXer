#!/usr/bin/env python3
"""Hidden scorer for benchmarks/comfyui-damage-states (evaluator-only).

  score.py WORKSPACE --fixture FIXTURE_DIR --hidden HIDDEN_DIR [--comfy URL] [--out score.json]
           [--image IMAGE | --unsafe-local]

Offline part: reads the candidate's graph, params and PNGs as data (no candidate code) and compares them with the
pristine fixture the evaluator generated (not the workspace copy). Host part (--comfy, the dedicated scoring
ComfyUI instance): the scorer itself uploads the hidden third environment under random names, sets only the
inputs params.json names, queues the candidate's API graph twice and checks the outputs. Candidate code runs only
for the missing-input check, inside the podman sandbox (fail closed without podman; --unsafe-local for mocks).
Scores 71 of 100; readability of the state changes (22) and evidence quality (7) are manual.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import time
import uuid

HERE = Path(__file__).resolve().parent
KIT = HERE.parents[2] / "tools" / "evalkit"
sys.path.insert(0, str(KIT))
import comfy  # noqa: E402
import imgmetrics as im  # noqa: E402
import pinned  # noqa: E402
import png  # noqa: E402
import sandbox as sb  # noqa: E402

ENVS = ("station", "greenhouse")
BAND, MAD_OUT, BIG_FRAC, BIG_T = 4, 1.5, 0.005, 24
MAD_BASE, MAD_REPEAT, FLOOD_MIN, RESTORE_MIN = 0.5, 1.0, 10.0, 6.0
MANUAL = {"readable_state_changes": 22, "evidence_quality": 7}
HIDDEN_SEED = 9001


def read_json(ws, rel):
    try:
        return json.loads(sb.safe_read(ws, Path(ws) / rel))
    except (OSError, ValueError):
        return None


def read_png(ws, rel):
    try:
        return png.decode(sb.safe_read(ws, Path(ws) / rel, binary=True, limit=64 << 20))
    except (OSError, ValueError):
        return None


def contained(src, out, *masks):
    sel = im.outside(masks[0], BAND) if len(masks) == 1 else \
        bytearray(a & b for a, b in zip(*[im.outside(m, BAND) for m in masks]))
    st = im.diff_stats(src, out, sel, BIG_T)
    return st["mad"] <= MAD_OUT and st["big_frac"] <= BIG_FRAC, st


def check_states(src, fm, rm, outs):
    """outs: {"baseline", "flooded", "restored"} -> png.Image or None. Returns per-check booleans and numbers."""
    r = {}
    if any(outs.get(k) is None or (outs[k].width, outs[k].height) != (src.width, src.height) for k in outs):
        return {"error": "missing output or wrong size"}
    b = im.diff_stats(src, outs["baseline"])
    r["baseline"] = (b["mad"] <= MAD_BASE, round(b["mad"], 3))
    ok, st = contained(src, outs["flooded"], fm)
    r["flooded_contained"] = (ok, round(st["mad"], 3), round(st["big_frac"], 5))
    ok, st = contained(src, outs["restored"], fm, rm)
    r["restored_contained"] = (ok, round(st["mad"], 3), round(st["big_frac"], 5))
    f = im.diff_stats(src, outs["flooded"], im.inside(fm))["mad"]
    g = im.diff_stats(outs["flooded"], outs["restored"], im.inside(rm))["mad"]
    r["flood_visible"] = (f >= FLOOD_MIN, round(f, 2))
    r["restore_visible"] = (g >= RESTORE_MIN, round(g, 2))
    return r


def provenance(img, api):
    """The PNG must carry the API prompt ComfyUI embeds, with the same topology as the delivered graph."""
    try:
        return comfy.topology(json.loads(img.text["prompt"])) == comfy.topology(api)
    except (KeyError, ValueError, TypeError, AttributeError):
        return False


def host_phase(a, api, params, report):
    pts, chk = report["points"], report["checks"].setdefault("host", {})
    client = comfy.Client(a.comfy, timeout=120)
    info = client.object_info()
    errs = comfy.validate_api(api, info, pinned.MODELS)
    if errs:
        chk["graph_errors"] = errs
        return
    hid = Path(a.hidden)
    src = png.read(hid / "sources" / "foundry.png").rgb()
    fm, rm = png.read(hid / "masks" / "foundry_flood.png").gray(), png.read(hid / "masks" / "foundry_restore.png").gray()
    names = {}
    for key, path in (("source", hid / "sources" / "foundry.png"), ("flood_mask", hid / "masks" / "foundry_flood.png"),
                      ("restore_mask", hid / "masks" / "foundry_restore.png")):
        names[key] = client.upload_image(path, f"h_{uuid.uuid4().hex}.png")["name"]
    try:
        g = api
        for key in ("source", "flood_mask", "restore_mask"):
            g = comfy.set_inputs(g, [params[key]], names[key])
        g = comfy.set_inputs(g, params["seed"], HIDDEN_SEED)
        g = comfy.set_inputs(g, params["strength"], float(params["default_strength"]))
    except (KeyError, TypeError, ValueError) as e:
        chk["params_error"] = str(e)
        return
    assert comfy.topology(g) == comfy.topology(api)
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
        outs = {}
        for k in ("baseline", "flooded", "restored"):
            data = client.images(entry, params["outputs"][k])
            outs[k] = png.decode(data[0]).rgb() if data else None
        runs.append((outs, secs))
    r = check_states(src, fm, rm, runs[0][0])
    chk["third_env"] = r
    chk["seconds"] = [round(s, 1) for _, s in runs]
    if "error" in r:
        return
    pts["host_runs_with_params_only (8)"] = 8
    pts["host_containment (15)"] = 3 * r["baseline"][0] + 6 * r["flooded_contained"][0] + 6 * r["restored_contained"][0]
    rep = im.diff_stats(runs[0][0]["flooded"], runs[1][0]["flooded"])["mad"]
    chk["repeat_mad"] = round(rep, 3)
    pts["host_repeat (5)"] = 5 if rep <= MAD_REPEAT else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace")
    ap.add_argument("--fixture", required=True, help="pristine candidate fixture as generated by make_fixtures.py")
    ap.add_argument("--hidden", required=True)
    ap.add_argument("--comfy", help="scoring ComfyUI instance; omit to skip the host part (its 28 points score 0)")
    ap.add_argument("--host-timeout", type=int, default=1800)
    ap.add_argument("--out")
    ap.add_argument("--timeout", type=int, default=60)
    sb.add_args(ap)
    a = ap.parse_args()
    sb.configure(a)
    report = {"benchmark": "comfyui-damage-states", "checks": {}, "points": {}, "manual": MANUAL}
    pts, chk = report["points"], report["checks"]
    ws = Path(a.workspace)
    api, ui, params = (read_json(ws, f"workflow/{n}") for n in ("damage.api.json", "damage.ui.json", "params.json"))
    gerr = comfy.validate_api(api, None, pinned.MODELS) if api else ["workflow/damage.api.json missing or invalid"]
    gerr += comfy.validate_ui(ui, api) if api else []
    try:
        for key in ("source", "flood_mask", "restore_mask"):
            comfy.set_inputs(api, [params[key]], "x.png")
        comfy.set_inputs(api, params["seed"], 1)
        comfy.set_inputs(api, params["strength"], 0.5)
        assert all(str(params["outputs"][k]) in api for k in ("baseline", "flooded", "restored"))
    except (KeyError, TypeError, AssertionError, AttributeError) as e:
        gerr.append(f"params.json: {type(e).__name__} {e}")
    chk["graph"] = gerr or "ok"
    pts["api_and_ui_valid (4)"] = 0 if gerr else 4
    fx = Path(a.fixture)
    deliv, prov_all = {}, True
    for env in ENVS:
        src = png.read(fx / "sources" / f"{env}.png").rgb()
        fm, rm = png.read(fx / "masks" / f"{env}_flood.png").gray(), png.read(fx / "masks" / f"{env}_restore.png").gray()
        outs = {k: read_png(ws, f"outputs/{env}/{k}.png") for k in ("baseline", "flooded", "restored")}
        prov = bool(api) and all(o is not None and provenance(o, api) for k, o in outs.items() if k != "baseline")
        prov_all &= prov
        outs = {k: (o.rgb() if o else None) for k, o in outs.items()}
        deliv[env] = {**check_states(src, fm, rm, outs), "provenance": prov}
    chk["delivered"] = deliv
    gate = 1.0 if prov_all else 0.5
    base = cont = vis = 0.0
    for env, r in deliv.items():
        if "error" in r:
            continue
        base += 2.5 * r["baseline"][0]
        cont += 3.75 * r["flooded_contained"][0] + 3.75 * r["restored_contained"][0]
        vis += 2 * r["flood_visible"][0] + 2 * r["restore_visible"][0]
    pts["baseline_matches (5)"] = base
    pts["delivered_containment (15)"] = round(cont * gate, 2)
    pts["visible_change (8)"] = round(vis * gate, 2)
    rep_ok = False
    a1, a2 = read_png(ws, "outputs/station/flooded.png"), read_png(ws, "outputs/station_repeat/flooded.png")
    if a1 and a2 and (a1.width, a1.height) == (a2.width, a2.height):
        mad = im.diff_stats(a1.rgb(), a2.rgb())["mad"]
        rep_ok = mad <= MAD_REPEAT and (a2.text.get("prompt") is not None)
        chk["delivered_repeat_mad"] = round(mad, 3)
    pts["delivered_repeat (4)"] = 4 if rep_ok else 0
    man = read_json(ws, "manifest.json") or {}
    need = ("comfyui_version", "nodes", "models", "seeds", "strength", "timings_s", "peak_vram_mb", "repeat_mad")
    man_ok = isinstance(man, dict) and all(k in man for k in need) and isinstance(man.get("timings_s"), dict)
    pts["manifest (3)"] = 3 if man_ok else 0
    # missing-input check: the only candidate code we run, in the sandbox
    err = sb.preflight()
    if err:
        chk["missing_input"] = err
        pts["missing_input (4)"] = 0
    else:
        with tempfile.TemporaryDirectory(prefix="damage-score-") as tmp:
            cws = Path(tmp) / "ws"
            sb.copy_workspace(ws, cws)
            t0 = time.time()
            code, log = sb.run(cws, ["render", ".bench-out/nope/source.png", ".bench-out/nope/flood.png",
                                     ".bench-out/nope/restore.png", "1234", ".bench-out/render"], a.timeout)
            secs = time.time() - t0
        ok = code not in (0, 124, 127) and secs <= 45 and ("source.png" in log or "nope" in log)
        chk["missing_input"] = {"exit": code, "seconds": round(secs, 1), "log": log[-300:], "pass": ok}
        pts["missing_input (4)"] = 4 if ok else 0
    if a.comfy and api and params and not gerr:
        try:
            host_phase(a, api, params, report)
        except OSError as e:
            chk.setdefault("host", {})["error"] = f"scoring instance unreachable: {e}"
    elif not a.comfy:
        chk["host"] = "not run (no --comfy): host points score 0"
    report["scripted_total"] = round(sum(pts.values()), 2)
    report["scripted_max"] = 71
    claims = {}
    try:
        for c in json.loads(sb.safe_read(ws, ws / "bench" / "results.json")).get("checks", []):
            claims[c.get("id")] = c.get("status")
    except (OSError, ValueError, AttributeError):
        claims = {"_error": "bench/results.json missing or invalid"}
    host = chk.get("host") if isinstance(chk.get("host"), dict) else {}
    observed = {"api-graph-valid": not gerr,
                "baseline-matches": all(r.get("baseline", (False,))[0] for r in deliv.values()),
                "containment": all(r.get("flooded_contained", (False,))[0] and r.get("restored_contained", (False,))[0] for r in deliv.values()),
                "visible-change": all(r.get("flood_visible", (False,))[0] and r.get("restore_visible", (False,))[0] for r in deliv.values()),
                "seed-repeat": rep_ok, "missing-input": pts.get("missing_input (4)") == 4, "measurements": man_ok}
    if a.comfy:
        observed["second-environment"] = "third_env" in host and "error" not in host.get("third_env", {})
    report["self_report"] = claims
    report["unreproduced_claims"] = [k for k, v in observed.items() if claims.get(k) == "pass" and not v]
    text = json.dumps(report, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
