#!/usr/bin/env python3
"""Hidden scorer for benchmarks/lantern-workshop (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
Exports the candidate's lantern twice, validates the GLB with glb_validate.py (stdlib parser), runs the candidate's
runtime viewer (`inspect`) on its own GLB and on two hidden reference GLBs, checks the renders, and scores the
scripted 80 of 100 points. Turntable reveal and viewer clarity (10) and evidence (10) are manual.
"""
import argparse
import json
from pathlib import Path
import struct
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import benchlib as bl  # noqa: E402
import glb_validate as gv  # noqa: E402

VIEWS = ["front", "three_quarter", "top", "panel_open", "light_20", "light_100"] + [f"turntable_{i:02d}" for i in range(12)]
XVFB = ("if command -v Xvfb >/dev/null && [ ! -S /tmp/.X11-unix/X99 ]; then Xvfb :99 -screen 0 1920x1080x24 "
        ">/dev/null 2>&1 & sleep 2; fi; export DISPLAY=${DISPLAY:-:99}; exec bash bench/run.sh \"$@\"")


def inspect_ok(got, val):
    """Compare the viewer's inspect.json with the validator's measurement of the same file."""
    m = val["measured"]
    if not isinstance(got, dict) or "aabb" not in m:
        return False, "missing"
    bad = []
    try:
        for k in ("min", "max"):
            if max(abs(a - b) for a, b in zip(got["aabb"][k], m["aabb"][k])) > 0.003:
                bad.append(f"aabb.{k} {got['aabb'][k]} vs {m['aabb'][k]}")
        if max(abs(a - b) for a, b in zip(got["panel_hinge"], m["panel_hinge"])) > 0.004:
            bad.append(f"hinge {got['panel_hinge']} vs {m['panel_hinge']}")
        if abs(abs(got["panel_open_deg"]) - abs(m["panel_open_deg"])) > 3:
            bad.append(f"open {got['panel_open_deg']} vs {m['panel_open_deg']}")
        if got["triangles"] != m["triangles"]:
            bad.append(f"triangles {got['triangles']} vs {m['triangles']}")
        if got["light"]["type"] != "point" or max(abs(a - b) for a, b in zip(got["light"]["color"], m["light"]["color"])) > 0.02:
            bad.append("light")
        if set(gv.NAMES) - set(got["nodes"]):
            bad.append(f"nodes missing {sorted(set(gv.NAMES) - set(got['nodes']))}")
    except (KeyError, TypeError, ValueError) as e:
        bad.append(f"{type(e).__name__}: {e}")
    return not bad, "; ".join(bad)


def gray(ws, path):
    code, out, _ = bl.tool(ws, ["ffmpeg", "-v", "error", "-i", str(path), "-vf", "scale=64:36:flags=area,format=gray", "-f", "rawvideo", "-"])
    return out if code == 0 and len(out) == 64 * 36 else None


def mad(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a) if a and b else 0.0


def renders(ws, out):
    r, img = {"missing": [], "bad_size": []}, {}
    for v in VIEWS:
        p = out / f"{v}.png"
        try:
            head = bl.safe_read(ws, p, binary=True)[:24]
        except OSError:
            r["missing"].append(v)
            continue
        if head[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack(">II", head[16:24]) != (1280, 720):
            r["bad_size"].append(v)
            continue
        img[v] = gray(ws, p)
    def std(a):
        if not a:
            return 0.0
        mu = sum(a) / len(a)
        return (sum((x - mu) ** 2 for x in a) / len(a)) ** 0.5
    r["blank"] = [v for v, a in img.items() if std(a) < 8]
    tt = [img.get(f"turntable_{i:02d}") for i in range(12)]
    r["turntable_distinct"] = all(tt) and all(mad(tt[i], tt[(i + 1) % 12]) > 2 for i in range(12)) and mad(tt[0], tt[6]) > 2
    r["views_distinct"] = all(img.get(v) for v in ("front", "three_quarter", "top")) and mad(img["front"], img["top"]) > 2 \
        and mad(img["front"], img["three_quarter"]) > 2
    r["panel_open_differs"] = bool(img.get("panel_open") and img.get("front")) and mad(img["panel_open"], img["front"]) > 1.0
    lum = {v: (sum(img[v]) / len(img[v]) if img.get(v) else None) for v in ("light_20", "light_100")}
    r["light_brighter"] = None not in lum.values() and lum["light_100"] > lum["light_20"] + 3
    r["luma"] = lum
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    bl.add_args(ap)
    a = ap.parse_args()
    report = {"benchmark": "lantern-workshop", "checks": {}, "points": {}, "manual": {"reveal_and_viewer": 10, "evidence": 10}}
    refusal = bl.configure(a)
    if refusal:
        report["error"], report["scripted_total_of_80"] = refusal, 0
        bl.finish(report, {}, a.workspace, a.out)
        return
    C = report["checks"]
    with tempfile.TemporaryDirectory(prefix="lantern-score-") as tmp:
        ws = bl.copy_workspace(a.workspace, tmp)
        root = ws / ".bench-out"
        code, log = bl.run(ws, ["build"], a.timeout * 2)
        tcode, tlog = bl.run(ws, ["test"], a.timeout * 2)
        C["build"], C["test"] = {"pass": code == 0, "log": log[-400:]}, {"pass": tcode == 0, "log": tlog[-300:]}
        vals = []
        for k in (1, 2):
            rc, log = bl.run(ws, ["export", str(root / f"export{k}")], a.timeout)
            try:
                data = bl.safe_read(ws, root / f"export{k}" / "lantern.glb", binary=True)
                vals.append(gv.validate(data, "lantern"))
            except OSError as e:
                vals.append({"checks": {}, "measured": {}, "errors": [f"exit {rc}: {e}", log[-300:]]})
        v = vals[0]
        ch = v["checks"]
        C["glb"] = v
        keys = ("aabb", "triangles", "panel_hinge", "panel_open_deg", "light")
        repeat = bool(ch) and vals[0]["checks"] == vals[1]["checks"] and all(vals[0]["measured"].get(k) == vals[1]["measured"].get(k) for k in keys)
        C["export_repeatable"] = repeat
        # the runtime viewer must measure what is in the file, including files it has never seen
        insp = {}
        targets = [("candidate", root / "export1" / "lantern.glb", v, None),
                   ("ref_a", HERE / "inputs" / "ref_a.glb", gv.validate((HERE / "inputs" / "ref_a.glb").read_bytes(), "lantern"), True),
                   ("ref_b", HERE / "inputs" / "ref_b.glb", gv.validate((HERE / "inputs" / "ref_b.glb").read_bytes(), "ref_b"), True)]
        for name, path, val, hidden in targets:
            out = root / f"inspect_{name}"
            bl.run(ws, ["inspect", str(path), str(out)], a.timeout, inputs=[path] if hidden else None)
            insp[name] = inspect_ok(bl.safe_json(ws, out / "inspect.json"), val)
        C["inspect"] = {k: {"ok": ok, "why": why} for k, (ok, why) in insp.items()}
        rc, log = bl.run(ws, ["bash", "-c", XVFB, "render", "render", str(root / "export1" / "lantern.glb"), str(root / "renders")],
                         a.timeout * 2, raw=True)
        rr = renders(ws, root / "renders")
        rr["exit"], rr["log"] = rc, log[-300:] if rc else ""
        C["renders"] = rr
        views_ok = not rr["missing"] and not rr["bad_size"] and not rr["blank"]
        report["points"] = {
            "GLB structure and references (8)": 8 if ch.get("structure") and not v["errors"] else 0,
            "dimensions (10)": 10 if ch.get("dimensions") else 0,
            "named parts and triangle budget (6)": 3 * bool(ch.get("parts")) + 3 * bool(ch.get("triangle_budget")),
            "panel hinge and opening (10)": 5 * bool(ch.get("panel_hinge")) + 5 * bool(ch.get("panel_open")),
            "light (6)": 6 if ch.get("light") else 0,
            "materials and embedded textures (8)": 4 * bool(ch.get("materials")) + 4 * bool(ch.get("textures")),
            "viewer reloads and measures GLBs (12)": 4 * sum(ok for ok, _ in insp.values()),
            "export repeatable (8)": 8 if repeat else 0,
            "renders: views and 360 turntable (6)": 6 if views_ok and rr["turntable_distinct"] and rr["views_distinct"] else 0,
            "renders: panel and light respond (4)": 2 * bool(rr["panel_open_differs"]) + 2 * bool(rr["light_brighter"]),
            "build and test (2)": (code == 0) + (tcode == 0),
        }
        report["scripted_total_of_80"] = round(sum(report["points"].values()), 1)
        observed = {"orbit-360": views_ok and rr["turntable_distinct"], "panel": bool(ch.get("panel_hinge") and ch.get("panel_open") and rr["panel_open_differs"]),
                    "glb-reload": all(ok for ok, _ in insp.values()), "dimensions": bool(ch.get("dimensions")),
                    "textures": bool(ch.get("textures") and ch.get("materials")), "light": bool(ch.get("light") and rr["light_brighter"])}
    bl.finish(report, observed, a.workspace, a.out)


if __name__ == "__main__":
    main()
