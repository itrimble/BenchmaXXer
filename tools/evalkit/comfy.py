"""ComfyUI API client and graph checks for the ComfyUI benchmarks (stdlib only, evaluator-only).

The scorer never runs candidate code on the GPU host. It reads the candidate's API-format graph (JSON data),
checks every node against ALLOWED (no file, network or code-execution nodes), substitutes the evaluator's own
seeds and hidden images through the candidate's params.json, and queues it on a dedicated scoring ComfyUI
instance whose input and output folders hold only that run's files.

VIDEO_EXTRA is the MiniMax H3 set for last-train-below-trailer. It is not part of ALLOWED. Image graphs that
use one of those nodes still fail. The last-train scorer passes video_allowed() only when a candidate API
graph is present. The runner does not schedule that bench.

Endpoints used (ComfyUI server API; re-verify on 0.46.3 with `preflight`): GET /object_info, GET /system_stats,
POST /upload/image (multipart: image, overwrite), POST /prompt {"prompt", "client_id"}, GET /history/<id>,
GET /view?filename=&subfolder=&type=.
"""
import copy
import json
import urllib.error
import time
import urllib.parse
import urllib.request
import uuid

ALLOWED = {
    # loaders (filenames are checked against the pinned list separately)
    "UNETLoader", "CLIPLoader", "VAELoader",   # bf16 since 28 Nov (was UnetLoaderGGUF)
    # conditioning and sampling
    "CLIPTextEncode", "TextEncodeQwenImageEdit", "TextEncodeQwenImageEditPlus", "ConditioningZeroOut",
    "ConditioningCombine", "ConditioningSetTimestepRange", "ReferenceLatent", "ModelSamplingAuraFlow", "CFGNorm",
    "KSampler", "KSamplerAdvanced",
    # latents
    "EmptySD3LatentImage", "EmptyLatentImage", "VAEEncode", "VAEDecode", "VAEEncodeForInpaint", "SetLatentNoiseMask",
    "InpaintModelConditioning", "LatentUpscale", "LatentUpscaleBy",
    # images and masks
    "LoadImage", "LoadImageMask", "SaveImage", "PreviewImage", "ImageScale", "ImageScaleBy", "ImageScaleToTotalPixels",
    "ImageCrop", "ImageCompositeMasked", "ImageBlend", "ImageBatch", "ImageInvert", "ImageSharpen", "ImageBlur",
    "ImagePadForOutpaint", "MaskToImage", "ImageToMask", "InvertMask", "GrowMask", "FeatherMask", "MaskComposite",
    "SolidMask", "ThresholdMask", "CropMask",
    # literals
    "PrimitiveInt", "PrimitiveFloat", "PrimitiveString", "PrimitiveBoolean",
}
# Nodes a MiniMax H3 trailer graph needs. Folder loaders, recorders, and other
# families (Wan, LTX, Hunyuan, ACE-Step) stay off this set. Not merged into ALLOWED.
VIDEO_EXTRA = frozenset({
    # the official MiniMax H3 and Music 3 workflows (bf16 loaders, turbo LoRA, the custom sampler chain)
    "UNETLoader", "LoraLoaderModelOnly", "SamplerCustomAdvanced", "BasicGuider", "CFGGuider", "KSamplerSelect",
    "BasicScheduler", "RandomNoise", "MiniMaxMusic3TextEncode", "EmptyMiniMaxMusic3LatentAudio", "VAEDecodeAudioTiled",
    "CLIPLoaderGGUF",
    "EmptyMiniMaxH3LatentAV",
    "MiniMaxH3AddGuide",
    "MiniMaxH3ContextWindows",
    "MiniMaxH3ImageConditioning",
    "MiniMaxH3ImageToVideo",
    "MiniMaxH3ReferenceToVideo",
    "MiniMaxH3SigmaShift",
    "VAEDecodeAudio",
    "VAEEncodeAudio",
    "CreateVideo",
    "SaveVideo",
    "LoadAudio",
    "SaveAudio",
})
MODEL_INPUTS = ("unet_name", "clip_name", "vae_name", "ckpt_name", "lora_name")


def video_allowed():
    """Image allowlist plus VIDEO_EXTRA. The returned set is a copy."""
    return set(ALLOWED) | set(VIDEO_EXTRA)


def is_link(v):
    return isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and isinstance(v[1], int)


def validate_api(graph, object_info=None, models=None, allowed=ALLOWED, require_save="SaveImage"):
    """Errors for an API-format graph: {"id": {"class_type": str, "inputs": {...}}}."""
    errs = []
    if not isinstance(graph, dict) or not graph:
        return ["graph is not a non-empty object of nodes"]
    for nid, node in graph.items():
        if not isinstance(node, dict) or not isinstance(node.get("class_type"), str) or not isinstance(node.get("inputs"), dict):
            errs.append(f"node {nid}: needs class_type and inputs")
            continue
        ct = node["class_type"]
        if ct not in allowed:
            errs.append(f"node {nid}: class_type {ct} is not on the allowlist")
        if object_info is not None and ct not in object_info:
            errs.append(f"node {nid}: class_type {ct} is not installed on this host")
        for name, v in node["inputs"].items():
            if is_link(v):
                src = graph.get(v[0])
                if not isinstance(src, dict):
                    errs.append(f"node {nid}.{name}: link to missing node {v[0]}")
                elif object_info is not None and src.get("class_type") in object_info:
                    outs = object_info[src["class_type"]].get("output", [])
                    if not 0 <= v[1] < max(1, len(outs)):
                        errs.append(f"node {nid}.{name}: output index {v[1]} out of range")
            elif name in MODEL_INPUTS and models is not None and v not in models:
                errs.append(f"node {nid}.{name}: model file {v!r} is not pinned on this host")
        if object_info is not None and ct in object_info:
            req = (object_info[ct].get("input") or {}).get("required") or {}
            for name in req:
                if name not in node["inputs"]:
                    errs.append(f"node {nid}: missing required input {name}")
    required = (require_save,) if isinstance(require_save, str) else tuple(require_save)
    if not any(isinstance(n, dict) and n.get("class_type") in required for n in graph.values()):
        errs.append("graph has no " + " or ".join(required) + " node")
    return errs


def validate_ui(ui, api):
    """The editable (UI-format) workflow must exist and contain the same node types as the API graph."""
    if not isinstance(ui, dict) or not isinstance(ui.get("nodes"), list) or "links" not in ui:
        return ["UI workflow needs 'nodes' and 'links'"]
    ui_types = {n.get("type") for n in ui["nodes"] if isinstance(n, dict)}
    api_types = {n.get("class_type") for n in api.values() if isinstance(n, dict)}
    missing = sorted(t for t in api_types - ui_types if t)
    return [f"UI workflow lacks node types {missing}"] if missing else []


def set_inputs(graph, refs, value):
    """refs: [[node_id, input_name], ...]; each must be an existing literal input. Returns a new graph."""
    g = copy.deepcopy(graph)
    for nid, name in refs:
        node = g.get(str(nid))
        if not node or name not in node.get("inputs", {}) or is_link(node["inputs"][name]):
            raise KeyError(f"param {nid}.{name} is not a literal input of the graph")
        node["inputs"][name] = value
    return g


def topology(graph):
    """Node types and links, ignoring literal values: used to prove a run did not edit the graph's structure."""
    return sorted((nid, n.get("class_type"), tuple(sorted((k, tuple(v)) for k, v in n.get("inputs", {}).items() if is_link(v))))
                  for nid, n in graph.items() if isinstance(n, dict))


class Client:
    def __init__(self, base, timeout=30):
        self.base, self.timeout, self.client_id = base.rstrip("/"), timeout, uuid.uuid4().hex

    def _req(self, path, data=None, headers=None):
        req = urllib.request.Request(self.base + path, data=data, headers=headers or {})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return r.read()

    def get_json(self, path):
        return json.loads(self._req(path))

    def object_info(self):
        return self.get_json("/object_info")

    def system_stats(self):
        return self.get_json("/system_stats")

    def upload_image(self, path, name):
        boundary = uuid.uuid4().hex
        with open(path, "rb") as f:
            body = f.read()
        parts = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n"
                 f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\n"
                 f"Content-Type: image/png\r\n\r\n").encode() + body + f"\r\n--{boundary}--\r\n".encode()
        return json.loads(self._req("/upload/image", parts, {"Content-Type": f"multipart/form-data; boundary={boundary}"}))

    def queue(self, graph):
        data = json.dumps({"prompt": graph, "client_id": self.client_id}).encode()
        try:
            return json.loads(self._req("/prompt", data, {"Content-Type": "application/json"}))["prompt_id"]
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"ComfyUI rejected the graph: {e.read()[:2000].decode('utf-8', 'replace')}") from e

    def wait(self, prompt_id, limit=1800):
        t0 = time.time()
        while time.time() - t0 < limit:
            h = self.get_json(f"/history/{prompt_id}")
            if prompt_id in h:
                st = h[prompt_id].get("status", {})
                if st.get("completed") or st.get("status_str") in ("success", "error"):
                    return h[prompt_id], time.time() - t0
            time.sleep(0.5)
        raise TimeoutError(f"prompt {prompt_id} did not finish in {limit}s")

    def images(self, entry, node_id):
        out = []
        for im in (entry.get("outputs", {}).get(str(node_id), {}) or {}).get("images", []):
            q = urllib.parse.urlencode({"filename": im["filename"], "subfolder": im.get("subfolder", ""), "type": im.get("type", "output")})
            out.append(self._req(f"/view?{q}"))
        return out

    def run(self, graph, limit=1800):
        pid = self.queue(graph)
        entry, secs = self.wait(pid, limit)
        return pid, entry, secs
