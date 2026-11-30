#!/usr/bin/env python3
"""Mock candidate runner: queue workflow/damage.api.json with the given inputs and save the three states."""
import json, os, sys, time, urllib.parse, urllib.request, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
URL = os.environ.get("COMFY_URL", "http://127.0.0.1:8188")
CHECK_FIRST = False


def req(path, data=None, headers=None):
    with urllib.request.urlopen(urllib.request.Request(URL + path, data=data, headers=headers or {}), timeout=60) as r:
        return r.read()


def upload(path):
    b = uuid.uuid4().hex
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{uuid.uuid4().hex}.png\"\r\n"
            "Content-Type: image/png\r\n\r\n").encode() + Path(path).read_bytes() + f"\r\n--{b}--\r\n".encode()
    return json.loads(req("/upload/image", body, {"Content-Type": f"multipart/form-data; boundary={b}"}))["name"]


def main():
    src, flood, restore, seed, out = sys.argv[1:6]
    if CHECK_FIRST:
        for p in (src, flood, restore):
            if not Path(p).is_file():
                sys.exit(f"render: missing input file {p}")
    else:
        req("/system_stats")
    g = json.loads((ROOT / "workflow" / "damage.api.json").read_text())
    pr = json.loads((ROOT / "workflow" / "params.json").read_text())
    for key, path in (("source", src), ("flood_mask", flood), ("restore_mask", restore)):
        nid, name = pr[key]
        g[nid]["inputs"][name] = upload(path)
    for nid, name in pr["seed"]:
        g[nid]["inputs"][name] = int(seed)
    for nid, name in pr["strength"]:
        g[nid]["inputs"][name] = pr["default_strength"]
    t0 = time.time()
    pid = json.loads(req("/prompt", json.dumps({"prompt": g}).encode(), {"Content-Type": "application/json"}))["prompt_id"]
    while True:
        h = json.loads(req(f"/history/{pid}"))
        if pid in h and h[pid]["status"].get("completed"):
            break
        time.sleep(0.3)
    Path(out).mkdir(parents=True, exist_ok=True)
    for state, nid in pr["outputs"].items():
        im = h[pid]["outputs"][nid]["images"][0]
        q = urllib.parse.urlencode({"filename": im["filename"], "subfolder": im["subfolder"], "type": im["type"]})
        (Path(out) / f"{state}.png").write_bytes(req(f"/view?{q}"))
    print(json.dumps({"seconds": round(time.time() - t0, 2)}))


if __name__ == "__main__":
    main()
