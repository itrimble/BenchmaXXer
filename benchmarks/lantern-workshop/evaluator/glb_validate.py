#!/usr/bin/env python3
"""Stdlib GLB parser and validator for the lantern spec in task.md (evaluator-only).

Usage: glb_validate.py FILE.glb [--spec ref_b]   prints the report as JSON
validate(data, spec) -> {"checks": {...: bool}, "measured": {...}, "errors": [...]}
Reads the binary chunk itself (positions, indices, animation keyframes, embedded images); trusts nothing in the JSON
that it can measure from the bytes.
"""
import json
import math
import struct
import sys

SPECS = {
    # half width, height, hinge (x, y, z), open angle, light position; ref_b is the hidden scaled variant
    "lantern": {"half": 0.09, "height": 0.40, "hinge": (-0.075, 0.04, 0.084), "panel_w": 0.15, "panel_h": 0.22,
                "open_deg": 100.0, "light": (0.0, 0.16, 0.0)},
}
SPECS["ref_b"] = {"half": 0.09 * 1.25, "height": 0.40 * 1.25, "hinge": (-0.075 * 1.25, 0.04 * 1.25, 0.084 * 1.25),
                  "panel_w": 0.15 * 1.25, "panel_h": 0.22 * 1.25, "open_deg": 80.0, "light": (0.0, 0.16 * 1.25, 0.0)}
NAMES = ["Lantern", "Base", "Frame", "Glass", "Panel", "Cap", "Handle", "Flame", "LanternLight"]
TOL = 0.003
COMP = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


# ---------- small linear algebra (column-major 4x4 as in glTF) ----------
def mat_mul(a, b):
    return [sum(a[k * 4 + r] * b[c * 4 + k] for k in range(4)) for c in range(4) for r in range(4)]


def trs(t=(0, 0, 0), q=(0, 0, 0, 1), s=(1, 1, 1)):
    x, y, z, w = q
    r = [1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w), 0,
         2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w), 0,
         2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y), 0, 0, 0, 0, 1]
    for c in range(3):
        for rr in range(3):
            r[c * 4 + rr] *= s[c]
    r[12], r[13], r[14] = t
    return r


def apply(m, p):
    x, y, z = p
    return (m[0] * x + m[4] * y + m[8] * z + m[12], m[1] * x + m[5] * y + m[9] * z + m[13], m[2] * x + m[6] * y + m[10] * z + m[14])


def local(node, rot=None):
    if "matrix" in node:
        return list(node["matrix"])
    return trs(node.get("translation", (0, 0, 0)), rot or node.get("rotation", (0, 0, 0, 1)), node.get("scale", (1, 1, 1)))


# ---------- parsing ----------
def parse(data):
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError("not a GLB (magic)")
    version, length = struct.unpack_from("<II", data, 4)
    if version != 2 or length != len(data):
        raise ValueError(f"GLB version {version}, header length {length}, file {len(data)}")
    off, chunks = 12, []
    while off + 8 <= len(data):
        clen, ctype = struct.unpack_from("<II", data, off)
        chunks.append((ctype, data[off + 8: off + 8 + clen]))
        off += 8 + clen
    if not chunks or chunks[0][0] != 0x4E4F534A:
        raise ValueError("first chunk is not JSON")
    gltf = json.loads(chunks[0][1].decode("utf-8"))
    binc = next((c for t, c in chunks[1:] if t == 0x004E4942), b"")
    return gltf, binc


def read_accessor(g, binc, idx):
    acc = g["accessors"][idx]
    bv = g["bufferViews"][acc["bufferView"]]
    fmt, size = COMP[acc["componentType"]]
    n = NCOMP[acc["type"]]
    stride = bv.get("byteStride") or size * n
    base = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    if base + stride * (acc["count"] - 1) + size * n > bv.get("byteOffset", 0) + bv["byteLength"] or \
            bv.get("byteOffset", 0) + bv["byteLength"] > len(binc):
        raise ValueError(f"accessor {idx} out of bounds")
    out = [struct.unpack_from("<" + fmt * n, binc, base + i * stride) for i in range(acc["count"])]
    if acc.get("normalized") and fmt != "f":
        scale = float((1 << (8 * size - (1 if fmt.islower() else 0))) - 1)
        out = [tuple(v / scale for v in o) for o in out]
    return out


def world_mats(g, override=None):
    """World matrix per node index for the default scene; override = {node: rotation quaternion}."""
    override = override or {}
    nodes, mats = g.get("nodes", []), {}
    scene = g.get("scenes", [{}])[g.get("scene", 0)] if g.get("scenes") else {"nodes": list(range(len(nodes)))}

    def walk(i, parent, depth=0):
        if depth > 64 or i in mats or not (isinstance(i, int) and 0 <= i < len(nodes)):
            return
        mats[i] = mat_mul(parent, local(nodes[i], override.get(i)))
        for c in _children(nodes, i):
            walk(c, mats[i], depth + 1)
    for r in scene.get("nodes", []):
        walk(r, trs())
    return mats


def _children(nodes, i):
    """Valid child indices of node i (a candidate file may hold anything here)."""
    kids = nodes[i].get("children", []) if isinstance(nodes[i], dict) else []
    return [c for c in kids if isinstance(c, int) and not isinstance(c, bool) and 0 <= c < len(nodes)] if isinstance(kids, list) else []


def subtree(g, i):
    """Node i and everything below it. Visits each node once, so a cyclic or shared "tree" cannot loop forever."""
    nodes = g.get("nodes", [])
    out, seen, stack = [], set(), [i]
    while stack:
        n = stack.pop()
        if n in seen or not (isinstance(n, int) and 0 <= n < len(nodes)):
            continue
        seen.add(n)
        out.append(n)
        stack += _children(nodes, n)
    return out


def aabb(g, binc, mats, nodes=None):
    lo, hi, tris = [1e9] * 3, [-1e9] * 3, 0
    for i, n in enumerate(g.get("nodes", [])):
        if "mesh" not in n or i not in mats or (nodes is not None and i not in nodes):
            continue
        for p in g["meshes"][n["mesh"]]["primitives"]:
            pos = read_accessor(g, binc, p["attributes"]["POSITION"])
            for v in pos:
                w = apply(mats[i], v)
                lo, hi = [min(a, b) for a, b in zip(lo, w)], [max(a, b) for a, b in zip(hi, w)]
            if p.get("mode", 4) == 4:
                tris += (g["accessors"][p["indices"]]["count"] if "indices" in p else len(pos)) // 3
    return lo, hi, tris


def image_info(g, binc, idx):
    img = g["images"][idx]
    if "uri" in img or "bufferView" not in img:
        return None, "external or missing image data"
    bv = g["bufferViews"][img["bufferView"]]
    raw = binc[bv.get("byteOffset", 0): bv.get("byteOffset", 0) + bv["byteLength"]]
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", raw[16:24])
        return (w, h), "png"
    if raw[:2] == b"\xff\xd8":
        return (0, 0), "jpeg"
    return None, "unknown image bytes"


def validate(data, spec="lantern"):
    sp, C, M, E = SPECS[spec], {}, {}, []
    try:
        g, binc = parse(data)
    except (ValueError, struct.error, UnicodeDecodeError) as e:
        return {"checks": {"structure": False}, "measured": {}, "errors": [str(e)]}
    try:
        C["structure"] = g.get("asset", {}).get("version") == "2.0" and all("uri" not in b for b in g.get("buffers", []))
        names = {n.get("name"): i for i, n in enumerate(g.get("nodes", []))}
        M["missing_names"] = [n for n in NAMES if n not in names]
        C["parts"] = not M["missing_names"]
        mats = world_mats(g)
        lo, hi, tris = aabb(g, binc, mats)
        M["aabb"], M["triangles"] = {"min": [round(v, 4) for v in lo], "max": [round(v, 4) for v in hi]}, tris
        h = sp["half"]
        C["dimensions"] = all(abs(a - b) <= TOL for a, b in zip(lo + hi, [-h, 0.0, -h, h, sp["height"], h]))
        C["triangle_budget"] = 0 < tris <= 20000
        # panel: hinge position, closed extent, animation end state
        C["panel_hinge"] = C["panel_open"] = False
        if "Panel" in names:
            pi = names["Panel"]
            hinge = apply(mats[pi], (0, 0, 0))
            M["panel_hinge"] = [round(v, 4) for v in hinge]
            sub = set(subtree(g, pi))
            plo, phi, _ = aabb(g, binc, mats, sub)
            hx, hy, hz = sp["hinge"]
            M["panel_closed"] = {"min": [round(v, 4) for v in plo], "max": [round(v, 4) for v in phi]}
            C["panel_hinge"] = (max(abs(a - b) for a, b in zip(hinge, sp["hinge"])) <= 0.004 and abs(plo[0] - hx) <= 0.004
                                and abs(phi[0] - (hx + sp["panel_w"])) <= 0.004 and abs(plo[1] - hy) <= 0.004
                                and abs(phi[1] - (hy + sp["panel_h"])) <= 0.004 and abs((plo[2] + phi[2]) / 2 - hz) <= 0.006)
            anim = next((a for a in g.get("animations", []) if a.get("name") == "PanelOpen"), None)
            ch = next((c for c in (anim or {}).get("channels", []) if c["target"].get("node") == pi and c["target"].get("path") == "rotation"), None)
            if ch:
                smp = anim["samplers"][ch["sampler"]]
                times = [t[0] for t in read_accessor(g, binc, smp["input"])]
                quats = read_accessor(g, binc, smp["output"])
                if smp.get("interpolation") == "CUBICSPLINE":
                    quats = quats[1::3]
                q = quats[-1]
                nq = math.sqrt(sum(v * v for v in q)) or 1
                omats = world_mats(g, {pi: tuple(v / nq for v in q)})
                # free edge: the panel vertex farthest from the hinge when closed, tracked into the open pose
                inv_pts = []
                for i in sub:
                    if "mesh" in g["nodes"][i]:
                        for p in g["meshes"][g["nodes"][i]["mesh"]]["primitives"]:
                            for v in read_accessor(g, binc, p["attributes"]["POSITION"]):
                                inv_pts.append((apply(mats[i], v), apply(omats[i], v)))
                closed, opened = max(inv_pts, key=lambda pr: (pr[0][0] - hinge[0]) ** 2 + (pr[0][2] - hinge[2]) ** 2)
                a0 = math.atan2(closed[2] - hinge[2], closed[0] - hinge[0])
                a1 = math.atan2(opened[2] - hinge[2], opened[0] - hinge[0])
                ang = math.degrees((a1 - a0 + math.pi) % (2 * math.pi) - math.pi)
                M["panel_open_deg"], M["panel_anim_end_s"] = round(ang, 2), round(times[-1], 3)
                M["panel_open_edge_z"] = round(opened[2] - hinge[2], 4)
                C["panel_open"] = abs(abs(ang) - sp["open_deg"]) <= 3 and opened[2] > hinge[2] + 0.05 and abs(times[-1] - 1.0) <= 0.05 \
                    and abs(times[0]) <= 0.05
        # light
        lights = g.get("extensions", {}).get("KHR_lights_punctual", {}).get("lights", [])
        C["light"] = False
        if "LanternLight" in names:
            ln = g["nodes"][names["LanternLight"]]
            li = ln.get("extensions", {}).get("KHR_lights_punctual", {}).get("light")
            pos = apply(mats[names["LanternLight"]], (0, 0, 0))
            if li is None:     # Blender may put the light on a child of the named node
                for c in ln.get("children", []):
                    li = g["nodes"][c].get("extensions", {}).get("KHR_lights_punctual", {}).get("light", li)
            if li is not None and li < len(lights):
                L = lights[li]
                col = L.get("color", [1, 1, 1])
                M["light"] = {"type": L.get("type"), "color": col, "intensity": L.get("intensity", 1.0), "position": [round(v, 4) for v in pos]}
                C["light"] = (L.get("type") == "point" and col[0] >= col[1] >= col[2] and col[0] > col[2] and L.get("intensity", 1.0) > 0
                              and max(abs(a - b) for a, b in zip(pos, sp["light"])) <= 0.01)
        # materials and texture references
        mats_by = {m.get("name"): m for m in g.get("materials", [])}
        refs_ok = True
        for m in g.get("materials", []):
            for key in ("baseColorTexture", "metallicRoughnessTexture"):
                t = m.get("pbrMetallicRoughness", {}).get(key)
                if t and (t.get("index", -1) >= len(g.get("textures", [])) or t.get("index", -1) < 0):
                    refs_ok = False
            for key in ("normalTexture", "emissiveTexture", "occlusionTexture"):
                t = m.get(key)
                if t and not 0 <= t.get("index", -1) < len(g.get("textures", [])):
                    refs_ok = False
        imgs = []
        for t in g.get("textures", []):
            src = t.get("source")
            if src is None or not 0 <= src < len(g.get("images", [])):
                refs_ok = False
                continue
            dims, kind = image_info(g, binc, src)
            imgs.append({"source": src, "dims": dims, "kind": kind})
            refs_ok = refs_ok and dims is not None
        for me in g.get("meshes", []):
            for p in me["primitives"]:
                if "material" in p and not 0 <= p["material"] < len(g.get("materials", [])):
                    refs_ok = False
        M["textures"] = imgs
        brass, glass, flame = mats_by.get("Brass"), mats_by.get("Glass"), mats_by.get("Flame")
        btex = (brass or {}).get("pbrMetallicRoughness", {}).get("baseColorTexture")
        bimg = image_info(g, binc, g["textures"][btex["index"]]["source"]) if btex and refs_ok else (None, None)
        C["textures"] = refs_ok and bool(imgs) and bimg[0] is not None and (bimg[1] == "jpeg" or min(bimg[0]) >= 256)
        C["materials"] = (brass is not None and brass.get("pbrMetallicRoughness", {}).get("metallicFactor", 1.0) >= 0.8 and glass is not None
                          and (glass.get("alphaMode") == "BLEND" or "KHR_materials_transmission" in glass.get("extensions", {}))
                          and flame is not None and max(flame.get("emissiveFactor", [0, 0, 0])) > 0)
    except (KeyError, IndexError, TypeError, ValueError, struct.error) as e:
        E.append(f"{type(e).__name__}: {e}")
        C.setdefault("structure", False)
    return {"checks": C, "measured": M, "errors": E}


if __name__ == "__main__":
    spec = sys.argv[sys.argv.index("--spec") + 1] if "--spec" in sys.argv else "lantern"
    print(json.dumps(validate(open(sys.argv[1], "rb").read(), spec), indent=1))
