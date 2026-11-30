#!/usr/bin/env python3
"""Write the evaluator's reference lanterns as GLB with the standard library only (evaluator-only).

Usage: make_ref_glb.py OUT.glb [--scale 1.25 --open-deg 80 --variant ref_b] [--break panel|texture]
Boxes and a pyramid, an embedded 256x256 PNG brass texture, a point light, and a PanelOpen animation. The default
matches task.md; the ref_b variant is scaled and opens to 80 degrees so a viewer that hard-codes values is caught.
--break makes a deliberately wrong file for validator self-tests.
"""
import json
import math
import struct
import sys
import zlib


def png(w=256, h=256):
    rows = b"".join(b"\x00" + bytes(v for x in range(w) for v in (
        170 + (x * 7 + y * 3) % 40, 120 + (x * 5 + y * 11) % 30, 40 + (x ^ y) % 25)) for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b"")


def box(x0, y0, z0, x1, y1, z1):
    v = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    f = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    return v, f


def merge(parts):
    verts, faces = [], []
    for v, f in parts:
        base = len(verts)
        verts += v
        faces += [(a + base, b + base, c + base) for a, b, c in f]
    return verts, faces


class Writer:
    def __init__(self):
        self.bin, self.g = bytearray(), {"asset": {"version": "2.0", "generator": "make_ref_glb"}, "bufferViews": [],
                                         "accessors": [], "meshes": [], "nodes": [], "materials": []}

    def view(self, data):
        while len(self.bin) % 4:
            self.bin += b"\x00"
        self.g["bufferViews"].append({"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)})
        self.bin += data
        return len(self.g["bufferViews"]) - 1

    def acc(self, values, ctype, atype, minmax=False):
        fmt = {5126: "f", 5125: "I"}[ctype]
        flat = [c for v in values for c in (v if isinstance(v, tuple) else (v,))]
        a = {"bufferView": self.view(struct.pack("<" + fmt * len(flat), *flat)), "componentType": ctype,
             "count": len(values), "type": atype}
        if minmax:
            n = len(values[0])
            a["min"] = [min(v[i] for v in values) for i in range(n)]
            a["max"] = [max(v[i] for v in values) for i in range(n)]
        self.g["accessors"].append(a)
        return len(self.g["accessors"]) - 1

    def mesh(self, name, verts, faces, material):
        uv = [(x * 5 + z * 5, y * 5) for x, y, z in verts]
        prim = {"attributes": {"POSITION": self.acc(verts, 5126, "VEC3", True), "TEXCOORD_0": self.acc(uv, 5126, "VEC2")},
                "indices": self.acc([i for f in faces for i in f], 5125, "SCALAR"), "material": material}
        self.g["meshes"].append({"name": name, "primitives": [prim]})
        return len(self.g["meshes"]) - 1

    def node(self, **kw):
        self.g["nodes"].append(kw)
        return len(self.g["nodes"]) - 1

    def glb(self):
        while len(self.bin) % 4:
            self.bin += b"\x00"
        self.g["buffers"] = [{"byteLength": len(self.bin)}]
        js = json.dumps(self.g, separators=(",", ":")).encode()
        js += b" " * (-len(js) % 4)
        total = 12 + 8 + len(js) + 8 + len(self.bin)
        return struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<II", len(js), 0x4E4F534A) + js + \
            struct.pack("<II", len(self.bin), 0x004E4942) + bytes(self.bin)


def build(s=1.0, open_deg=100.0, broken=None):
    w = Writer()
    w.g["images"] = [{"bufferView": w.view(png()), "mimeType": "image/png", "name": "brass"}]
    w.g["textures"] = [{"source": 0 if broken != "texture" else 3}]
    w.g["materials"] = [
        {"name": "Brass", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 0.9, "roughnessFactor": 0.4}},
        {"name": "Glass", "alphaMode": "BLEND", "pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.9, 1.0, 0.3], "metallicFactor": 0.0}},
        {"name": "Flame", "emissiveFactor": [1.0, 0.6, 0.2], "pbrMetallicRoughness": {"baseColorFactor": [1, 0.7, 0.3, 1], "metallicFactor": 0.0}}]
    S = lambda *a: tuple(v * s for v in a)  # noqa: E731
    base = w.mesh("Base", *box(*S(-0.09, 0, -0.09, 0.09, 0.03, 0.09)), 0)
    posts = w.mesh("Frame", *merge([box(*S(x - 0.006, 0.03, z - 0.006, x + 0.006, 0.27, z + 0.006)) for x in (-0.084, 0.084) for z in (-0.084, 0.084)]), 0)
    glass = w.mesh("Glass", *merge([box(*S(-0.087, 0.035, -0.075, -0.081, 0.265, 0.075)), box(*S(0.081, 0.035, -0.075, 0.087, 0.265, 0.075)),
                                    box(*S(-0.075, 0.035, -0.087, 0.075, 0.265, -0.081))]), 1)
    pw = 0.15 if broken != "panel" else 0.12
    panel = w.mesh("Panel", *box(*S(0, 0, -0.003, pw, 0.22, 0.003)), 1)
    cap_v = [S(-0.09, 0.27, -0.09), S(0.09, 0.27, -0.09), S(0.09, 0.27, 0.09), S(-0.09, 0.27, 0.09), S(0, 0.33, 0)]
    cap = w.mesh("Cap", cap_v, [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4), (0, 2, 1), (0, 3, 2)], 0)
    handle = w.mesh("Handle", *merge([box(*S(-0.05, 0.388, -0.006, 0.05, 0.40, 0.006)), box(*S(-0.05, 0.33, -0.006, -0.038, 0.40, 0.006)),
                                      box(*S(0.038, 0.33, -0.006, 0.05, 0.40, 0.006))]), 0)
    flame = w.mesh("Flame", *merge([box(*S(-0.015, 0.03, -0.015, 0.015, 0.12, 0.015)), box(*S(-0.006, 0.12, -0.006, 0.006, 0.15, 0.006))]), 2)
    w.g["extensions"] = {"KHR_lights_punctual": {"lights": [{"type": "point", "color": [1.0, 0.72, 0.4], "intensity": 4.0, "range": 3.0}]}}
    w.g["extensionsUsed"] = ["KHR_lights_punctual"]
    kids = [w.node(name="Base", mesh=base), w.node(name="Frame", mesh=posts), w.node(name="Glass", mesh=glass),
            w.node(name="Panel", mesh=panel, translation=list(S(-0.075, 0.04, 0.084))), w.node(name="Cap", mesh=cap),
            w.node(name="Handle", mesh=handle), w.node(name="Flame", mesh=flame),
            w.node(name="LanternLight", translation=list(S(0, 0.16, 0)), extensions={"KHR_lights_punctual": {"light": 0}})]
    root = w.node(name="Lantern", children=kids)
    w.g["scenes"], w.g["scene"] = [{"nodes": [root]}], 0
    half = math.radians(-open_deg) / 2
    keys = [(0.0, 0.0), (1.0, half)]
    t_acc = w.acc([(t,) for t, _ in keys], 5126, "SCALAR", True)
    q_acc = w.acc([(0.0, math.sin(h), 0.0, math.cos(h)) for _, h in keys], 5126, "VEC4")
    w.g["animations"] = [{"name": "PanelOpen", "samplers": [{"input": t_acc, "output": q_acc, "interpolation": "LINEAR"}],
                          "channels": [{"sampler": 0, "target": {"node": kids[3], "path": "rotation"}}]}]
    return w.glb()


if __name__ == "__main__":
    a = sys.argv
    val = lambda k, d: type(d)(a[a.index(k) + 1]) if k in a else d  # noqa: E731
    open(a[1], "wb").write(build(val("--scale", 1.0), val("--open-deg", 100.0), val("--break", "") or None))
