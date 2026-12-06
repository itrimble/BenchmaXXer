"""The lab map: a live inventory of both Strix hosts, classified by capability and use, with plan items that check
themselves. lab_map_render.py turns it into the page the dashboard serves at /lab-map.

Nothing here is a hand-kept list of what is installed. INVENTORY_PY runs on each host (stdlib only, piped over SSH
like probe_host.py) and reports presets, model folders, media files, ComfyUI trees, Kokoro voices, sandbox images
and services. RULES only say how to describe a model when it is found; a folder or media file no rule matches is
listed as unclassified, so a new install shows up without anyone editing this file. PLAN items carry a check that
is evaluated against the same inventory, so "done" means the files, images or receipts are actually there.

  python3 lab_map.py [--out lab-map.html] [--fonts google|local]   build once from the live hosts
"""
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import fleet

TTL_S = 600
RUNS = Path.home() / "bench-data" / "runs"
_cache = {"ts": 0.0, "hosts": None, "data": None}
_lock = threading.Lock()

INVENTORY_PY = r'''
import glob, json, os, re, socket, subprocess
H = os.path.expanduser("~"); M = H + "/models"
def ls(d):
    try: return sorted(n for n in os.listdir(d) if not n.startswith("."))
    except OSError: return []
def read(p, d=""):
    try:
        with open(p) as f: return f.read()
    except OSError: return d
def run(cmd):
    try: return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired): return ""
out = {"presets": [], "dirs": {}, "media": [], "trees": {}, "voices": [], "images": [], "containers": []}
for line in read(H + "/.local/share/bosgame-guide/models/presets.tsv").splitlines():
    if not line.strip() or line.startswith("#"): continue
    c = line.split("\t")
    out["presets"].append({"name": c[0], "model": c[1] if len(c) > 1 else "", "boxes": c[-1] if len(c) > 5 else "1",
                           "note": c[4] if len(c) > 4 else ""})
for top in ("official", "abliterated", "extras", "media", "halogen", "libstrix", "strixfold"):
    out["dirs"][top] = [n for n in ls(M + "/" + top) if os.path.isdir(os.path.join(M, top, n))]
for p in glob.glob(M + "/media/**/*", recursive=True):
    if os.path.isfile(p) and p.endswith((".safetensors", ".gguf", ".pth", ".pt", ".bin")) and "/voices/" not in p:
        out["media"].append({"path": os.path.relpath(p, M), "bytes": os.path.getsize(p)})
for t in ls(M + "/comfy-trees"):
    out["trees"][t] = sorted(os.path.basename(p) for p in glob.glob(M + "/comfy-trees/" + t + "/**/*", recursive=True)
                             if os.path.isfile(p))
out["voices"] = [n[:-3] for n in ls(M + "/extras/kokoro-82m/voices") if n.endswith(".pt")]
cv = re.search(r'"([0-9.]+)"', read(H + "/.local/share/fleet-ai/ComfyUI/comfyui_version.py"))
out["comfy"] = {"version": cv.group(1) if cv else None, "nodes": ls(H + "/.local/share/fleet-ai/ComfyUI/custom_nodes")}
tv = glob.glob(H + "/.local/share/fleet-ai/venv/lib/python3*/site-packages/torch-*.dist-info")
out["torch"] = os.path.basename(tv[0])[6:-10] if tv else None
for l in run(["podman", "images", "--format", "{{.Repository}}:{{.Tag}} {{.ID}}"]).splitlines():
    if "bench-sandbox" in l: out["images"].append(l.split()[0])
out["containers"] = run(["podman", "ps", "--format", "{{.Names}}"]).split()
out["fand"] = run(["systemctl", "is-active", "strix-halo-fand"]).strip() or "unknown"
s = socket.socket(); s.settimeout(0.3)
out["comfy_listening"] = s.connect_ex(("127.0.0.1", 8188)) == 0; s.close()
gfx = [l.split()[-1] for p in glob.glob("/sys/class/kfd/kfd/topology/nodes/*/properties")
       for l in read(p).splitlines() if l.startswith("gfx_target_version") and l.split()[-1] != "0"]
out["gfx"] = ("gfx%d%d%x" % (int(gfx[0]) // 10000, int(gfx[0]) // 100 % 100, int(gfx[0]) % 100)) if gfx else None
cpu = re.search(r"model name\s*:\s*(.+)", read("/proc/cpuinfo"))
out["cpu"] = cpu.group(1).strip() if cpu else None
mem = re.search(r"MemTotal:\s*(\d+)", read("/proc/meminfo"))
out["mem_gib"] = round(int(mem.group(1)) / 2**20) if mem else None
st = os.statvfs(H); out["disk_free_gib"] = round(st.f_bavail * st.f_frsize / 2**30); out["disk_gib"] = round(st.f_blocks * st.f_frsize / 2**30)
import hashlib, time
G = H + "/.local/share/bosgame-guide"
def sha(p):
    try:
        with open(p, "rb") as f: return hashlib.sha256(f.read()).hexdigest()[:12]
    except OSError: return None
out["hashes"] = {n: sha(G + "/scripts/" + n) for n in ("model-serve.sh", "halogen-serve.sh", "libstrix-serve.sh", "strixfold-serve.sh")}
out["hashes"]["presets.tsv"] = sha(G + "/models/presets.tsv")
RD = H + "/.local/share/lab-router/"
out["router_files"] = {n: sha(RD + n) for n in ("lab_router.py", "probe_host.py", "lab_router_peer.sh", "lab_status.py")}
def guide_digest(path):   # lab_guide.file_digest, stdlib only
    try:
        t = open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return "missing"
    a, b = "<!-- lab-guide:start -->", "<!-- lab-guide:end -->"
    if a not in t or b not in t:
        return "missing"
    blk = a + t.split(a, 1)[1].split(b, 1)[0] + b + "\n"
    return hashlib.sha256(re.sub(r"\(generated [^)]*\)", "", blk).encode()).hexdigest()[:16]
out["guides"] = {agent: guide_digest(H + "/" + rel) for agent, rel in __GUIDE_FILES__.items()
                 if os.path.isdir(H + "/" + (rel.split("/")[0] if not rel.startswith(".config/") else "/".join(rel.split("/")[:2])))}
out["llama_cpp"] = run(["git", "-C", H + "/.local/src/llama.cpp", "describe", "--tags", "--always"]).strip() or None
out["opencode"] = sorted(n for n in ls(H + "/.local/share/mise/installs/opencode") if re.fullmatch(r"\d+\.\d+\.\d+", n))
out["podman"] = (run(["podman", "--version"]).split() or [None])[-1]
wt = glob.glob(H + "/.local/share/fleet-ai/venv/lib/python3*/site-packages/comfyui_workflow_templates-*.dist-info")
out["comfy"]["templates"] = os.path.basename(wt[0])[:-len(".dist-info")].split("-", 1)[1] if wt else None
out["containers_started"] = {}
for l in run(["podman", "ps", "--format", "{{.Names}}\t{{.StartedAt}}"]).splitlines():
    n, _, t = l.partition("\t")
    if t.strip().isdigit(): out["containers_started"][n] = int(t)
pid8188 = None
for l in run(["ss", "-ltnpH", "sport", "= :8188"]).splitlines():
    m = re.search(r"pid=(\d+)", l)
    if m: pid8188 = int(m.group(1))
owned = set()
for f in glob.glob(H + "/.cache/bench-runs/*/comfy.pid") + glob.glob(H + "/.cache/*/run/comfy.pid"):
    owned.add(read(f).strip())
out["comfy_8188"] = {"pid": pid8188, "owned": str(pid8188) in owned,
                     "started": int(os.stat("/proc/%d" % pid8188).st_mtime) if pid8188 and os.path.exists("/proc/%d" % pid8188) else None}
lock = read("/run/user/%d/bench-gpu.lock" % os.getuid()).strip()
out["gpu_lock"] = lock
try:
    lj = json.loads(lock) if lock else {}
    out["gpu_lock_host_pid_alive"] = (os.path.exists("/proc/%d" % int(lj["pid"])) if lj.get("pid") and not lj.get("controller") else None)
except (ValueError, TypeError, KeyError):
    out["gpu_lock_host_pid_alive"] = None
now = time.time()
out["partials"] = [{"path": os.path.relpath(p, M), "bytes": os.path.getsize(p), "age_s": int(now - os.path.getmtime(p))}
                   for p in glob.glob(M + "/**/*.part", recursive=True)]
out["fetch_fail"] = [l.strip() for f in glob.glob(H + "/.cache/fetch*.log") for l in read(f).splitlines() if l.startswith("FAIL")][-10:]
out["now"] = int(now)
print(json.dumps(out))
'''

import lab_guide  # noqa: E402
INVENTORY_PY = INVENTORY_PY.replace("__GUIDE_FILES__", json.dumps(lab_guide.GUIDE_FILES))

# Describe a model when it is found. match: preset name, model folder ("top/name") or media file path (regexes).
# rocm: ok (runs natively on gfx1151), switch (being replaced), measure (being timed), cpu (CPU by design), wait (untested).
RULES = [
    ("Coding agents · one box", "Benchmark suites, local coding", [
        {"preset": r"^halogen-qwen3\.8-flash-next$", "model": "Halogen Qwen3.8 Flash-Next", "engine": "Halogen · .hgn checkpoint · 262K", "rocm": "ok", "note": "AMD-tuned engine; leads the leaderboard"},
        {"preset": r"^glm-flash-fast$", "model": "GLM-5.3 Flash", "engine": "llama.cpp HIP · UD-IQ2_XXS · 128K", "rocm": "ok", "note": "FA + Q8 KV"},
        {"preset": r"^libstrix-inkling2-mini$", "model": "Inkling 2 Mini (libstrix)", "engine": "libstrix · vLLM + gfx1151 kernels", "rocm": "ok", "note": "2.8× llama.cpp decode"},
        {"preset": r"^inkling2-mini$", "model": "Inkling 2 Mini", "engine": "llama.cpp · Q8_0", "rocm": "ok", "note": "also -agent and -fast presets"},
        {"preset": r"^flash-next$", "model": "Qwen3.8 Flash-Next", "engine": "llama.cpp HIP or Vulkan · UD-IQ4_XS", "rocm": "ok", "note": "Vulkan preset with DFlash2 draft exists"},
        {"preset": r"^qwen27b-q8$", "model": "Qwen3.8 27B", "engine": "llama.cpp · UD-Q8_K_XL", "rocm": "ok", "note": "best non-abliterated 27B"},
        {"preset": r"^mellum$", "model": "Mellum 2.1 12B", "engine": "llama.cpp · Q4_K_M", "rocm": "ok", "note": "small coding sidecar"},
        {"preset": r"^qwen4-35b-a3b$", "model": "Qwen4 35B-A3B", "engine": "Gufo 0.40.0 · UD-Q4_K_XL · 262K", "rocm": "ok", "note": "everyday pinned model; own MTP head and vision"},
        {"preset": r"^halogen-flint$", "model": "Flint v1.1 40B-A2.5B", "engine": "Halogen · int4 preview · 262K", "rocm": "ok", "note": "text only; Halogen preview image"},
        {"preset": r"^ornith-35b-mtp$", "model": "Ornith 35B-A3B (MTP)", "engine": "llama.cpp Vulkan · Q8_0 · 262K", "rocm": "ok", "note": "model's own MTP head as draft"},
        {"preset": r"^ornith-35b$", "model": "Ornith 35B-A3B", "engine": "llama.cpp Vulkan · Q8_0 · 262K", "rocm": "ok", "note": "no draft"},
    ]),
    ("Large models · two boxes", "Models bigger than one GPU pool", [
        {"preset": r"^strixfold-", "model": "DeepSeek V4.1 Flash", "engine": "StrixFold TP2 · EXL3 over USB4", "rocm": "ok", "note": "needs both GPUs free"},
        {"preset": r"^glm-flash-2box", "model": "GLM-5.3 Flash, two-box", "engine": "llama.cpp RPC across the link", "rocm": "ok", "note": "agent-sized context"},
        {"preset": r"^flash-next-strata$", "model": "Qwen3.8 Flash-Next IQ3_S", "engine": "Strata", "rocm": "wait", "note": "built on ROCm, never run"},
    ]),
    ("Chat · uncensored", "Unfiltered chat and writing", [
        {"preset": r"^qwen27b-(q6k|q4k|bf16)$", "model": "Qwen3.8 27B abliterated", "engine": "llama.cpp · Q6_K / Q4_K / bf16", "rocm": "ok", "note": "Q6_K has 262K context"},
        {"preset": r"^gemma4-heretic", "model": "Gemma 4 26B A4B heretic", "engine": "llama.cpp · Q4 / Q6_K / Q8_0", "rocm": "ok", "note": "3.8B active"},
    ]),
    ("Video with sound", "Last Train trailer", [
        {"media": r"minimax_h3_fl2va_pruned-Q6_K\.gguf$", "model": "MiniMax H3 FL2VA · GGUF Q6_K", "engine": "ComfyUI · unpacked each step", "rocm": "switch", "note": "with the Q4 encoder: text-to-video only"},
        {"media": r"minimax_h3_fl2va_pruned_bf16\.safetensors$", "model": "MiniMax H3 FL2VA · bf16", "engine": "ComfyUI · bf16 + Comfy Kitchen attention", "rocm": "ok", "note": "pinned; ~10 min per 5.2 s shot (4-step)"},
        {"media": r"qwen3vl_32b_minimax_h3_bf16\.safetensors$", "model": "H3 text encoder · bf16", "engine": "ComfyUI CLIPLoader", "rocm": "ok", "note": "needed for image-to-video"},
        {"media": r"qwen3vl_32b_minimax_h3-Q4_K_M\.gguf$", "model": "H3 text encoder · GGUF Q4", "engine": "ComfyUI-GGUF-h3", "rocm": "switch", "note": "breaks on image input"},
        {"media": r"minimax_h3_fl2v_turbo_\d+step", "model": "H3 turbo LoRAs", "engine": "4- and 8-step", "rocm": "ok", "note": "vs 20 standard steps"},
        {"media": r"minimax_h3_(video|audio)_vae", "model": "H3 video and audio VAEs", "engine": "fp16 / fp32", "rocm": "ok", "note": ""},
    ]),
    ("Images", "ComfyUI image benches, reference plates", [
        {"media": r"qwen_image_2\.1_bf16\.safetensors$", "model": "Qwen-Image 2.1 · bf16", "engine": "ComfyUI · native bf16", "rocm": "ok", "note": "98 s/image vs 148 GGUF; pin switch with the fixture rebuild"},
        {"dir": r"^extras/qwen-image-2\.1-q4km$", "model": "Qwen-Image 2.1 · GGUF Q4_K_M", "engine": "ComfyUI · unpacked each step", "rocm": "switch", "note": "made the trailer plates"},
        {"media": r"qwen3vl_8b_bf16\.safetensors$", "model": "Qwen-Image encoder · bf16", "engine": "ComfyUI CLIPLoader", "rocm": "ok", "note": "replaces int8 convrot"},
        {"dir": r"^extras/(flux1-schnell|z-image-turbo)$", "model": "FLUX.1-schnell · Z-Image-Turbo", "engine": "diffusers safetensors", "rocm": "ok", "note": "unused by benches"},
    ]),
    ("Music", "Trailer score", [
        {"media": r"minimax_music3_dit_fp16", "model": "MiniMax Music 3 · fp16", "engine": "ComfyUI · DAV VAE", "rocm": "ok", "note": "pinned; 1-3 min per cue"},
        {"media": r"minimax_music3_dit_int8", "model": "MiniMax Music 3 · int8", "engine": "ComfyUI · Comfy Kitchen int8", "rocm": "measure", "note": "hip int8 kernels exist"},
        {"media": r"minimax_music3_text_encoder", "model": "Music 3 text encoders", "engine": "bf16 / int8", "rocm": "measure", "note": ""},
        {"media": r"minimax_music3_dav", "model": "Music 3 DAV VAE", "engine": "safetensors", "rocm": "ok", "note": ""},
        {"dir": r"^media/(ACE-Step|Comfy-Org-YuE2)", "model": "ACE-Step 1.5 · YuE2", "engine": "safetensors", "rocm": "ok", "note": "alternatives"},
    ]),
    ("Speech", "Dialogue, Noisy Subtitles fixture", [
        {"dir": r"^extras/kokoro-82m$", "model": "Kokoro 82M", "engine": "PyTorch on CPU · hash-pinned voices", "rocm": "cpu", "note": "keeps the GPU for the benchmark"},
        {"dir": r"^media/(fishaudio-s2-pro|Qwen-Qwen3-TTS)", "model": "Fish Audio S2 Pro · Qwen3-TTS", "engine": "safetensors", "rocm": "ok", "note": "not wired to the sandbox"},
        {"dir": r"^extras/neutts-air", "model": "NeuTTS Air", "engine": "GGUF Q4", "rocm": "ok", "note": ""},
    ]),
    ("Listening", "Caption checks", [
        {"dir": r"^media/(openai-whisper|whisper\.cpp)", "model": "Whisper large-v3-turbo", "engine": "PyTorch · whisper.cpp", "rocm": "ok", "note": ""},
    ]),
    ("Upscaling", "1344×768 video to 1080p", [
        {"dir": r"^extras/seedvr2$", "model": "SeedVR2 3B", "engine": "ComfyUI dev-media tree · fp16", "rocm": "ok", "note": "not in the video tree yet"},
    ]),
    ("Faster decoding", "Speculative drafts", [
        {"dir": r"^extras/(dflash2|inkling2-mini-dspark)$", "model": "DFlash2 and dspark drafts", "engine": "GGUF Q8_0", "rocm": "wait", "note": "GLM + DFlash2 aborts on b12779 and b12839 (llama.cpp #30093, open); GLM's own MTP head: +80% code, +32% prose"},
    ]),
    ("Embeddings", "Retrieval", [
        {"dir": r"^extras/(bge-small|embeddinggemma)", "model": "bge-small · EmbeddingGemma 2", "engine": "GGUF · safetensors", "rocm": "ok", "note": ""},
    ]),
]
# Folders that hold the weights of presets (described by the preset rules) or tooling, not models of their own.
COVERED_DIRS = r"^(official|abliterated|halogen|libstrix|strixfold)/|^extras/(mellum|qwen-image)|^media/minimax-"

# A plan item is done when its check passes on every host (or on the Mac for receipts).
PLAN = [
    ("Noisy Subtitles unblocked", "Kokoro speech fixture frozen and scored.", {"receipt": "v3-halogen-noisy-subtitles-opencode-local-halogen-qwen3.8-flash-next-r1"}),
    ("Frozen fixtures found", "Ad in a Minute and Two-Box Finale run after the runner fix.", {"receipt": "v3-halogen-two-box-finale-opencode-local-halogen-qwen3.8-flash-next-r1"}),
    ("28 English Kokoro voices", "hash-pinned; the sandbox can list and use them.", {"voices": 28}),
    ("Fans on firmware auto", "custom curve gave no measurable speed.", {"fand_off": True}),
    ("Sandbox image 2026-11-28", "adds Three.js for Last Shift v4.", {"image": "localhost/bench-sandbox:2026-11-28"}),
    ("bf16 H3 and encoder", "native bf16 replaces GGUF for video.", {"media": ["minimax_h3_fl2va_pruned_bf16.safetensors", "qwen3vl_32b_minimax_h3_bf16.safetensors"]}),
    ("Qwen-Image 2.1 bf16", "native bf16 for the image benches.", {"media": ["qwen_image_2.1_bf16.safetensors", "qwen3vl_8b_bf16.safetensors"]}),
    ("MiniMax Music 3", "fp16 and int8, timed against each other.", {"media": ["minimax_music3_dit_fp16.safetensors", "minimax_music3_dav.safetensors"]}),
    ("ComfyUI launch on gfx1151", "Comfy Kitchen attention: 1.79× for H3, 1.5× for Qwen-Image bf16.", {"manual": "done"}),
    ("Split-box trailer run", "LLM on strix1, ComfyUI and sandbox on strix2.", {"manual": "next"}),
    ("DFlash2 trial", "done: GLM's built-in MTP head already gives +80% code; DFlash2 still aborts on b12839 (#30093).", {"manual": "done"}),
    ("llama.cpp b12839 trial", "GLM -4% decode, Flash-Next +3%, prefill same: keep b12779 for suites; b12839 kept side by side on strix2.", {"manual": "done"}),
    ("ComfyUI image fixtures", "stills and masks for the two image benches.", {"manual": "next"}),
]


def probe(host):
    try:
        return {"host": host, "online": True, **json.loads(fleet.ssh(host, "python3 -", stdin=INVENTORY_PY, timeout=40))}
    except Exception as error:   # an offline host is shown as offline, never hidden
        return {"host": host, "online": False, "error": str(error)[:300]}


def _hits(rule, inv):
    if not inv.get("online"):
        return False
    if "preset" in rule:
        return any(re.search(rule["preset"], p["name"]) for p in inv["presets"])
    if "dir" in rule:
        return any(re.search(rule["dir"], f"{top}/{name}") for top, names in inv["dirs"].items() for name in names)
    return any(re.search(rule["media"], m["path"]) for m in inv["media"])


def classify(invs):
    groups = []
    for cap, use, rules in RULES:
        rows = []
        for rule in rules:
            on = [i["host"] for i in invs if _hits(rule, i)]
            if on:
                rows.append({**{k: rule[k] for k in ("model", "engine", "rocm", "note")}, "hosts": on})
        if rows:
            groups.append({"cap": cap, "use": use, "rows": rows})
    known = []
    for _cap, _use, rules in RULES:
        known += [rule.get("dir") for rule in rules if "dir" in rule]
    media_rules = [rule["media"] for _c, _u, rules in RULES for rule in rules if "media" in rule]
    extra = {}
    for inv in invs:
        if not inv.get("online"):
            continue
        for top, names in inv["dirs"].items():
            for name in names:
                rel = f"{top}/{name}"
                if top == "media" and not any(m["path"].startswith(rel + "/") for m in inv["media"]):
                    continue   # only partial files so far: a download in progress, not a model yet
                if top == "media" and any(re.search(r, m["path"]) for m in inv["media"] if m["path"].startswith(rel + "/") for r in media_rules):
                    continue
                if not re.search(COVERED_DIRS, rel) and not any(re.search(k, rel) for k in known):
                    extra.setdefault(rel, []).append(inv["host"])
        for m in inv["media"]:
            top2 = "/".join(m["path"].split("/")[:2])
            if re.search(COVERED_DIRS, top2) or any(re.search(k, top2) for k in known):
                continue
            if not any(re.search(r, m["path"]) for r in media_rules):
                extra.setdefault(m["path"], []).append(inv["host"])
    if extra:
        groups.append({"cap": "Unclassified", "use": "found on the hosts, no rule describes it yet",
                       "rows": [{"model": rel, "engine": "", "rocm": "wait", "note": "add a rule in lab_map.RULES", "hosts": hosts}
                                for rel, hosts in sorted(extra.items())]})
    return groups


def plan_status(invs):
    online = [i for i in invs if i.get("online")]
    items = []
    for title, detail, check in PLAN:
        if "manual" in check:
            status, where = check["manual"], ""
        elif "receipt" in check:
            path = RUNS / check["receipt"] / "receipt.json"
            try:
                ok = (json.loads(path.read_text()).get("score_summary") or {}) and not json.loads(path.read_text()).get("error")
            except (OSError, ValueError):
                ok = False
            status, where = ("done" if ok else "doing"), ""
        else:
            def passes(inv):
                if "voices" in check:
                    return len(inv["voices"]) >= check["voices"]
                if "fand_off" in check:
                    return inv["fand"] != "active"
                if "image" in check:
                    return check["image"] in inv["images"]
                names = {m["path"].rsplit("/", 1)[-1] for m in inv["media"]}
                return all(n in names for n in check["media"])
            ok = [i["host"] for i in online if passes(i)]
            status = "done" if online and len(ok) == len(online) else ("doing" if ok or "media" in check or "image" in check else "next")
            where = "" if status == "done" else (f"on {', '.join(ok)} only" if ok else "not yet on any host")
        items.append({"title": title, "detail": detail, "status": status, "where": where})
    return items


def build(hosts=("strix1", "strix2"), force=False):
    hosts = tuple(hosts)
    with _lock:
        if not force and _cache["data"] and _cache["hosts"] == hosts and time.time() - _cache["ts"] < TTL_S:
            return _cache["data"]
    with ThreadPoolExecutor(max_workers=len(hosts)) as pool:
        invs = list(pool.map(probe, hosts))
    import lab_watch, readiness, suite_report, version_watch
    data = {"built": time.strftime("%Y-%m-%d %H:%M"), "hosts": invs, "groups": classify(invs), "plan": plan_status(invs),
            "readiness": readiness.table(), "suites": suite_report.report(), "versions": version_watch.report(invs)}
    data["guide"] = lab_guide.block(data)
    data["watch"] = lab_watch.report(invs, guide=lab_guide.digest(data["guide"]))
    with _lock:
        _cache.update(ts=time.time(), hosts=hosts, data=data)
    return data


def watch_summary(hosts=("strix1", "strix2")):
    """What the dashboard's nav badge shows: the cached build's warnings (scans only when the cache is cold)."""
    w = build(hosts)["watch"]
    return {"count": w["count"], "items": w["items"], "parity": len(w["parity"])}


def page(hosts=("strix1", "strix2"), force=False, fonts="local", theme=None, fragment=False):
    import lab_map_render
    return lab_map_render.render(build(hosts, force), fonts=fonts, theme=theme, fragment=fragment)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="lab-map.html")
    ap.add_argument("--fonts", choices=("google", "local"), default="google")
    ap.add_argument("--host", action="append")
    ap.add_argument("--fragment", action="store_true", help="no html/head/body (for a host that wraps the page)")
    a = ap.parse_args()
    Path(a.out).write_text(page(a.host or ("strix1", "strix2"), force=True, fonts=a.fonts, fragment=a.fragment))
    print(a.out)
