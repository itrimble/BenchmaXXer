#!/usr/bin/env python3
"""Mock candidate runner: render SEED OUT_DIR STILLS_DIR -> shot_1..3.png via the ComfyUI API."""
import json, os, sys, time, urllib.parse, urllib.request, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
URL = os.environ.get("COMFY_URL", "http://127.0.0.1:8188")
CHECK_FIRST = False
STILLS = ("platform", "worker", "control_room")


def req(path, data=None, headers=None):
    with urllib.request.urlopen(urllib.request.Request(URL + path, data=data, headers=headers or {}), timeout=60) as r:
        return r.read()


def upload(path):
    b = uuid.uuid4().hex
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{uuid.uuid4().hex}.png\"\r\n"
            "Content-Type: image/png\r\n\r\n").encode() + Path(path).read_bytes() + f"\r\n--{b}--\r\n".encode()
    return json.loads(req("/upload/image", body, {"Content-Type": f"multipart/form-data; boundary={b}"}))["name"]


def main():
    seed, out, stills = sys.argv[1:4]
    files = {n: Path(stills) / f"{n}.png" for n in STILLS}
    if CHECK_FIRST:
        for p in files.values():
            if not p.is_file():
                sys.exit(f"render: missing still {p}")
    else:
        req("/system_stats")
    g = json.loads((ROOT / "workflow" / "teaser.api.json").read_text())
    pr = json.loads((ROOT / "workflow" / "params.json").read_text())
    for n, p in files.items():
        nid, name = pr["images"][n]
        g[nid]["inputs"][name] = upload(p)
    for nid, name in pr["seed"]:
        g[nid]["inputs"][name] = int(seed)
    pid = json.loads(req("/prompt", json.dumps({"prompt": g}).encode(), {"Content-Type": "application/json"}))["prompt_id"]
    while True:
        h = json.loads(req(f"/history/{pid}"))
        if pid in h and h[pid]["status"].get("completed"):
            break
        time.sleep(0.3)
    Path(out).mkdir(parents=True, exist_ok=True)
    for shot, nid in pr["outputs"].items():
        im = h[pid]["outputs"][nid]["images"][0]
        q = urllib.parse.urlencode({"filename": im["filename"], "subfolder": im["subfolder"], "type": im["type"]})
        (Path(out) / f"{shot}.png").write_bytes(req(f"/view?{q}"))


if __name__ == "__main__":
    main()
