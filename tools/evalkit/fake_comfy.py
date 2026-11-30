#!/usr/bin/env python3
"""Fake ComfyUI server for evaluator self-tests (no GPU, no models, stdlib only). NOT a benchmark environment.

Implements the API endpoints the scorers and fixture scripts use and a tiny deterministic executor for a subset of
nodes. "Diffusion" is faked: KSampler + VAEDecode blend the input towards seeded 16-px colour blocks by `denoise`
(only inside a SetLatentNoiseMask mask, if one is set) and add a +/-3 "VAE drift" to every pixel, so a graph that
does not composite the original back outside its mask fails containment, as a real VAE round trip would.

Usage: fake_comfy.py --port 8199 --input DIR --output DIR [--models m1,m2,...]
"""
import argparse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import random
import sys
import threading
import urllib.parse
import uuid
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import png  # noqa: E402

INT, FLOAT, STR = "INT", "FLOAT", "STRING"
SPEC = {  # class_type: (required inputs, outputs)
    "UNETLoader": ({"unet_name": STR, "weight_dtype": STR}, ["MODEL"]),
    "CLIPLoader": ({"clip_name": STR, "type": STR}, ["CLIP"]),
    "VAELoader": ({"vae_name": STR}, ["VAE"]),
    "CLIPTextEncode": ({"text": STR, "clip": "CLIP"}, ["CONDITIONING"]),
    "ModelSamplingAuraFlow": ({"model": "MODEL", "shift": FLOAT}, ["MODEL"]),
    "EmptySD3LatentImage": ({"width": INT, "height": INT, "batch_size": INT}, ["LATENT"]),
    "VAEEncode": ({"pixels": "IMAGE", "vae": "VAE"}, ["LATENT"]),
    "SetLatentNoiseMask": ({"samples": "LATENT", "mask": "MASK"}, ["LATENT"]),
    "KSampler": ({"model": "MODEL", "seed": INT, "steps": INT, "cfg": FLOAT, "sampler_name": STR, "scheduler": STR,
                  "positive": "CONDITIONING", "negative": "CONDITIONING", "latent_image": "LATENT", "denoise": FLOAT}, ["LATENT"]),
    "VAEDecode": ({"samples": "LATENT", "vae": "VAE"}, ["IMAGE"]),
    "LoadImage": ({"image": STR}, ["IMAGE", "MASK"]),
    "LoadImageMask": ({"image": STR, "channel": STR}, ["MASK"]),
    "ImageScale": ({"image": "IMAGE", "upscale_method": STR, "width": INT, "height": INT, "crop": STR}, ["IMAGE"]),
    "ImageCompositeMasked": ({"destination": "IMAGE", "source": "IMAGE", "x": INT, "y": INT, "resize_source": "BOOLEAN"}, ["IMAGE"]),
    "InvertMask": ({"mask": "MASK"}, ["MASK"]),
    "SaveImage": ({"images": "IMAGE", "filename_prefix": STR}, []),
    "PreviewImage": ({"images": "IMAGE"}, []),
}


class Img:
    def __init__(self, w, h, px):
        self.w, self.h, self.px = w, h, px


class Executor:
    def __init__(self, indir, outdir, models):
        self.indir, self.outdir, self.models = Path(indir), Path(outdir), models

    def run(self, graph):
        cache, outputs = {}, {}

        def val(v):
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                return ev(v[0])[v[1]]
            return v

        def ev(nid):
            if nid in cache:
                return cache[nid]
            n = graph[nid]
            a = {k: val(v) for k, v in n["inputs"].items()}
            cache[nid] = self.node(n["class_type"], a, nid, graph, outputs)
            return cache[nid]

        for nid, n in graph.items():
            if n["class_type"] in ("SaveImage", "PreviewImage"):
                ev(nid)
        return outputs

    def _load(self, name):
        p = (self.indir / name).resolve()
        if self.indir.resolve() not in p.parents:
            raise ValueError("image outside input dir")
        return png.read(p)

    def node(self, ct, a, nid, graph, outputs):
        if ct in ("UNETLoader", "CLIPLoader", "VAELoader"):
            name = a.get("unet_name") or a.get("clip_name") or a.get("vae_name")
            if self.models and name not in self.models:
                raise ValueError(f"model {name} not found")
            return (ct + ":" + name,)
        if ct == "CLIPTextEncode":
            return (("cond", a["text"]),)
        if ct == "ModelSamplingAuraFlow":
            return (a["model"],)
        if ct == "EmptySD3LatentImage":
            return ({"w": a["width"], "h": a["height"], "base": None, "mask": None, "noise": None},)
        if ct == "VAEEncode":
            im = a["pixels"]
            return ({"w": im.w, "h": im.h, "base": im, "mask": None, "noise": None},)
        if ct == "SetLatentNoiseMask":
            return ({**a["samples"], "mask": a["mask"]},)
        if ct == "KSampler":
            text = a["positive"][1] if isinstance(a["positive"], tuple) else ""
            return ({**a["latent_image"], "noise": (int(a["seed"]), float(a["denoise"]), zlib.crc32(text.encode()))},)
        if ct == "VAEDecode":
            return (self.decode(a["samples"]),)
        if ct == "LoadImage":
            im = self._load(a["image"]).rgb()
            return (Img(im.width, im.height, bytearray(im.pixels)), Img(im.width, im.height, bytearray(im.width * im.height)))
        if ct == "LoadImageMask":
            im = self._load(a["image"])
            ch = {"red": 0, "green": 1, "blue": 2}.get(a["channel"], 0)
            px = im.pixels if im.channels == 1 else im.pixels[ch::3]
            return (Img(im.width, im.height, bytearray(px)),)
        if ct == "InvertMask":
            m = a["mask"]
            return (Img(m.w, m.h, bytearray(255 - v for v in m.px)),)
        if ct == "ImageScale":
            im, w, h = a["image"], a["width"], a["height"]
            px = bytearray(w * h * 3)
            for y in range(h):
                sy = y * im.h // h
                for x in range(w):
                    s = (sy * im.w + x * im.w // w) * 3
                    px[(y * w + x) * 3:(y * w + x) * 3 + 3] = im.px[s:s + 3]
            return (Img(w, h, px),)
        if ct == "ImageCompositeMasked":
            d, s, m = a["destination"], a["source"], a.get("mask")
            px = bytearray(d.px)
            for i in range(d.w * d.h):
                if m is None or m.px[i] > 127:
                    px[i * 3:i * 3 + 3] = s.px[i * 3:i * 3 + 3]
            return (Img(d.w, d.h, px),)
        if ct in ("SaveImage", "PreviewImage"):
            if ct == "SaveImage":
                im = a["images"]
                name = f"{a['filename_prefix']}_{uuid.uuid4().hex[:8]}.png".replace("/", "_")
                png.write(self.outdir / name, png.Image(im.w, im.h, 3, im.px), {"prompt": json.dumps(graph)})
                outputs[nid] = {"images": [{"filename": name, "subfolder": "", "type": "output"}]}
            return ()
        raise ValueError(f"fake executor does not implement {ct}")

    def decode(self, lat):
        w, h = lat["w"], lat["h"]
        seed, denoise, salt = lat["noise"] or (0, 1.0, 0)
        rng = random.Random(seed * 1000003 + salt)
        bw = (w + 15) // 16
        blocks = [(rng.randrange(256), rng.randrange(256), rng.randrange(256)) for _ in range(bw * ((h + 15) // 16))]
        base, mask = lat["base"], lat["mask"]
        px = bytearray(w * h * 3)
        k = int(round(denoise * 256))
        for y in range(h):
            row = (y // 16) * bw
            for x in range(w):
                i = (y * w + x) * 3
                c = blocks[row + x // 16]
                drift = ((x * 7 + y * 13) % 7) - 3
                if base is None:
                    px[i:i + 3] = bytes(c)
                    continue
                inside = mask is None or mask.px[y * w + x] > 127
                for j in range(3):
                    b = base.px[i + j]
                    v = (b * (256 - k) + c[j] * k) >> 8 if inside else b
                    px[i + j] = max(0, min(255, v + drift))
        return Img(w, h, px)


def object_info():
    return {ct: {"input": {"required": {k: [t, {}] for k, t in req.items()}}, "output": outs, "name": ct}
            for ct, (req, outs) in SPEC.items()}


def make_handler(ex, history, lock):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path == "/object_info":
                return self.send(200, object_info())
            if u.path == "/system_stats":
                return self.send(200, {"system": {"comfyui_version": "fake"}, "devices": [{"name": "fake", "vram_total": 0, "vram_free": 0}]})
            if u.path.startswith("/history/"):
                pid = u.path.split("/")[-1]
                with lock:
                    return self.send(200, {pid: history[pid]} if pid in history else {})
            if u.path == "/view":
                q = urllib.parse.parse_qs(u.query)
                p = (ex.outdir / q["filename"][0]).resolve()
                if ex.outdir.resolve() not in p.parents or not p.exists():
                    return self.send(404, {"error": "not found"})
                return self.send(200, p.read_bytes(), "image/png")
            self.send(404, {"error": "not found"})

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if self.path == "/prompt":
                graph = json.loads(body)["prompt"]
                bad = {nid: n.get("class_type") for nid, n in graph.items() if n.get("class_type") not in SPEC}
                if bad:
                    return self.send(400, {"error": {"type": "invalid_prompt", "message": f"unknown nodes {bad}"}, "node_errors": {}})
                pid = uuid.uuid4().hex
                with lock:
                    history_pending = {"outputs": {}, "status": {"completed": False, "status_str": "running"}}
                    history[pid] = history_pending

                def work():
                    try:
                        outs = ex.run(graph)
                        st = {"outputs": outs, "status": {"completed": True, "status_str": "success"}}
                    except Exception as e:  # noqa: BLE001 - report any executor failure as a ComfyUI error
                        st = {"outputs": {}, "status": {"completed": True, "status_str": "error", "messages": [str(e)]}}
                    with lock:
                        history[pid] = st
                threading.Thread(target=work, daemon=True).start()
                return self.send(200, {"prompt_id": pid, "number": len(history), "node_errors": {}})
            if self.path == "/upload/image":
                boundary = self.headers["Content-Type"].split("boundary=")[1].encode()
                for part in body.split(b"--" + boundary):
                    if b'name="image"' in part:
                        head, data = part.split(b"\r\n\r\n", 1)
                        name = head.split(b'filename="')[1].split(b'"')[0].decode()
                        (ex.indir / os.path.basename(name)).write_bytes(data[:-2])
                        return self.send(200, {"name": os.path.basename(name), "subfolder": "", "type": "input"})
                return self.send(400, {"error": "no image"})
            self.send(404, {"error": "not found"})
    return H


def serve(port, indir, outdir, models=None):
    Path(indir).mkdir(parents=True, exist_ok=True)
    Path(outdir).mkdir(parents=True, exist_ok=True)
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(Executor(indir, outdir, models), {}, threading.Lock()))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8199)
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--models", default="")
    a = ap.parse_args()
    srv = serve(a.port, a.input, a.output, [m for m in a.models.split(",") if m])
    print(f"fake ComfyUI on 127.0.0.1:{a.port}", flush=True)
    threading.Event().wait()
