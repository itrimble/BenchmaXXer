"""Read-only lab intelligence aggregated from sibling ~/projects repos and live host probes.

Zero writes, standard-library only, strictly sanitized (no secrets, no local paths, no link-local IPs):
- Sweeps & engine shootouts: host llm-http-bench sessions (Halogen vs llama.cpp), aimodels-site/data/benchmarks.json
  (`ours: true` ROCm/Vulkan 512 & 8K llama-bench rows), and results/llama-bench/*.json cards.
- Model catalog enrichment: aimodels-site/data/catalog.json (HF URL, license, commercial status, fleet bandwidth specs)
  + Unsloth recommended sampling hints per family.
- Tool-call preflight ledger: hermesai/benchmarks/luke-coding/receipts/preflight.csv.
- Fleet health, llama.cpp tuning audit & snapshot freshness (hosts/*.json, engines.json).
"""
import csv
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import time

ROOT = Path(__file__).resolve().parent
PROJECTS = Path.home() / "projects"
AIMODELS_DATA = PROJECTS / "aimodels-site" / "data"
PREFLIGHT_CSV = PROJECTS / "hermesai" / "benchmarks" / "luke-coding" / "receipts" / "preflight.csv"
LLAMABENCH_DIRS = [ROOT / "results" / "llama-bench", PROJECTS / "aibenchmarksuite" / "results" / "llama-bench"]

_cache = {}


def _cached_file(path, parser):
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime, st.st_size)
    if key in _cache:
        return _cache[key]
    try:
        val = parser(path)
    except Exception:
        return None
    _cache[key] = val
    return val


def _canonical_engine(text):
    low = str(text or "").lower()
    if "halogen" in low:
        return "Halogen"
    if "strixfold" in low:
        return "StrixFold"
    if "tensorfold" in low:
        return "TensorFold"
    if "strata" in low and "llama.cpp" not in low:
        return "Strata"
    if "llama" in low:
        return "llama.cpp"
    if "vllm" in low:
        return "vLLM"
    return str(text or "unknown")[:40]


def _extract_power_w(note):
    m = re.search(r"Socket power\s+([0-9.]+)\s*W", str(note or ""))
    return float(m.group(1)) if m else None


def _parse_aimodels_benchmarks(path):
    data = json.loads(path.read_text())
    rows = data.get("rows") if isinstance(data, dict) else []
    pretty_names = {}
    for r in rows:
        if isinstance(r, dict) and r.get("model_id") and r.get("model"):
            mid, mname = str(r["model_id"]), str(r["model"])
            if mname != mid and mid not in pretty_names:
                pretty_names[mid] = mname
    grouped = {}
    for r in rows:
        if not isinstance(r, dict) or not r.get("ours"):
            continue
        rid = str(r.get("id") or "")
        base_id = re.sub(r"-(512|8k|32k)$", "", rid)
        is_8k = rid.endswith("-8k") or "8K-token" in str(r.get("context") or "")
        eng_full = str(r.get("engine") or "")
        backend = "Vulkan (RADV)" if "vulkan" in eng_full.lower() else ("ROCm HIP" if "hip" in eng_full.lower() or "rocm" in eng_full.lower() else eng_full)
        host_m = re.search(r"\((strix\d+)\)", str(r.get("machine") or ""))
        host = host_m.group(1) if host_m else "strix1"
        mid = r.get("model_id")
        display_model = pretty_names.get(str(mid or ""), str(r.get("model") or base_id))
        rec = grouped.setdefault(base_id, {
            "id": base_id,
            "protocol": "llama-bench",
            "evidence": "Tier M · Measured by us",
            "host": host,
            "model": display_model,
            "model_id": r.get("model_id"),
            "engine": _canonical_engine(eng_full),
            "engine_detail": eng_full,
            "backend": backend,
            "decode_0k": None,
            "decode_8k": None,
            "prefill_512": None,
            "prefill_8k": None,
            "prefill_32k": None,
            "ttft_s": r.get("ttft_s"),
            "power_w": _extract_power_w(r.get("note")),
            "date": data.get("generated") or "",
            "source_label": "aimodels-site llama-bench",
        })
        if is_8k:
            rec["prefill_8k"] = r.get("prefill_tok_s")
            rec["decode_8k"] = r.get("decode_tok_s")
        else:
            rec["prefill_512"] = r.get("prefill_tok_s")
            rec["decode_0k"] = r.get("decode_tok_s")
    out = []
    for rec in grouped.values():
        d0, d8 = rec.get("decode_0k"), rec.get("decode_8k")
        if isinstance(d0, (int, float)) and isinstance(d8, (int, float)) and d0 > 0:
            rec["decode_drop_pct"] = round(100.0 * (d8 - d0) / d0, 1)
        out.append(rec)
    return out


def _load_llamabench_cards():
    out = []
    seen = set()
    for folder in LLAMABENCH_DIRS:
        if not folder.is_dir():
            continue
        for p in sorted(folder.glob("*.json")):
            if p.name in seen or p.is_symlink():
                continue
            seen.add(p.name)
            try:
                card = json.loads(p.read_text())
            except (OSError, ValueError):
                continue
            if card.get("status") != "ok":
                continue
            by = {r.get("test"): r.get("avg_ts") for r in card.get("results") or [] if isinstance(r, dict)}
            build = card.get("build") or {}
            backend = card.get("backend") or "ROCm"
            if backend == "ROCm" and build.get("rocm"):
                backend = f"ROCm {build['rocm']}"
            out.append({
                "id": f"card:{card.get('card_id') or p.stem}",
                "protocol": "llama-bench",
                "evidence": "Tier M · Measured by us",
                "host": card.get("host") or "—",
                "model": (card.get("model") or {}).get("file") or p.stem,
                "engine": "llama.cpp",
                "engine_detail": f"llama.cpp {build.get('binary_commit') or ''} ({backend})".strip(),
                "backend": backend,
                "decode_0k": by.get("tg128"),
                "decode_8k": by.get("tg128@d8192"),
                "prefill_512": by.get("pp512"),
                "prefill_8k": by.get("pp8192"),
                "prefill_32k": by.get("pp32768"),
                "ttft_s": None,
                "power_w": None,
                "date": str(card.get("created_at") or "")[:10],
                "source_label": "llamabench.py card",
            })
    return out


def _http_benches_from_hosts(statuses):
    out = []
    seen = set()
    for h in statuses or []:
        hname = h.get("host") or "—"
        for item in h.get("http_benches") or []:
            key = f"{hname}:{item.get('id')}"
            if key in seen:
                continue
            seen.add(key)
            label = str(item.get("label") or "")
            eng = _canonical_engine(label or item.get("model"))
            backend = "HGN1 v2 + MTP (container)" if eng == "Halogen" else ("ROCm 10.2" if "10.2" in label else "OpenAI HTTP")
            dc = item.get("decode_code") or {}
            dp = item.get("decode_prose") or {}
            p8 = item.get("prefill_8k") or {}
            p32 = item.get("prefill_32k") or {}
            out.append({
                "id": f"http:{key}",
                "session": item.get("session"),
                "protocol": "llm-http-bench",
                "evidence": "Tier M · Measured by us",
                "host": hname,
                "model": item.get("model") or "—",
                "engine": eng,
                "engine_detail": label or eng,
                "backend": backend,
                "decode_0k": round(dc["median_decode_tok_s"], 2) if isinstance(dc.get("median_decode_tok_s"), (int, float)) else None,
                "decode_prose": round(dp["median_decode_tok_s"], 2) if isinstance(dp.get("median_decode_tok_s"), (int, float)) else None,
                "decode_8k": None,
                "prefill_512": None,
                "prefill_8k": round(p8["median_prefill_tok_s"], 1) if isinstance(p8.get("median_prefill_tok_s"), (int, float)) else None,
                "prefill_32k": round(p32["median_prefill_tok_s"], 1) if isinstance(p32.get("median_prefill_tok_s"), (int, float)) else None,
                "ttft_s": round(dc["median_ttft_s"], 3) if isinstance(dc.get("median_ttft_s"), (int, float)) else None,
                "power_w": round(dc["median_power_w"], 1) if isinstance(dc.get("median_power_w"), (int, float)) else None,
                "date": str(item.get("started") or "")[:10],
                "source_label": f"llm-http-bench ({item.get('session') or hname})",
            })
    return out


def load_sweep_benchmarks(statuses):
    """Unified list of measured throughput sweeps (llm-http-bench + aimodels-site llama-bench + llamabench cards)."""
    rows = []
    rows.extend(_http_benches_from_hosts(statuses))
    site_rows = _cached_file(AIMODELS_DATA / "benchmarks.json", _parse_aimodels_benchmarks)
    if site_rows:
        rows.extend(site_rows)
    rows.extend(_load_llamabench_cards())
    return rows


# Curated Unsloth / model-card sampling & tuning hints (summarized from ~/projects/unsloth/docs/models/)
TUNING_HINTS = {
    "inkling": {
        "source": "unsloth/docs/models/inkling.md & presets.tsv",
        "tips": "Set reasoning_effort=minimal or medium with --reasoning-budget 2048–8192 and --top-k 0 to prevent endless reasoning loops.",
    },
    "qwen": {
        "source": "unsloth/docs/models/qwen3.8.md",
        "tips": "Qwen3.8 supports thinking toggle via chat_template_kwargs.enable_thinking; use --jinja for tool calls. Flash-Next runs ~3.6× faster on Halogen (MTP) than stock llama.cpp.",
    },
    "deepseek": {
        "source": "unsloth/docs/models/deepseek-v4.md",
        "tips": "Two-box GGUF needs --lazy-mode on so the SSD-backed Engram shard stays paged. EXL3 2.9 bpw runs via StrixFold TP2.",
    },
    "gemma": {
        "source": "unsloth/docs/models/gemma-4.md",
        "tips": "Gemma 4 26B-A4B (3.8B active MoE) runs ~25% faster on ROCm HIP than Vulkan RADV on Strix Halo (~60 tok/s empty ctx).",
    },
    "glm": {
        "source": "unsloth/docs/models/glm-5.2.md",
        "tips": "GLM-5.3 Flash UD-IQ2_XXS (~96 GiB) is tight on one M5 (16K smoke-test only); use glm-flash-2box for >=64K agent runs.",
    },
    "mellum": {
        "source": "presets.tsv & luke-coding preflight",
        "tips": "Small 12B-A2.5B MoE sidecar (~102 tok/s on Strix Halo ROCm); verified PASS on Hermes tool-call preflight.",
    },
}


def _parse_catalog(path):
    data = json.loads(path.read_text())
    fleet_specs = []
    for f in data.get("fleet") or []:
        if f.get("id") in ("m5x1", "m5x2", "mbp", "mini"):
            fleet_specs.append({
                "id": f["id"], "name": f.get("name"), "bw_gbs": f.get("bw_gbs"),
                "budget_gb": f.get("budget_gb"), "offload_gb": f.get("offload_gb"),
            })
    models = []
    for m in data.get("models") or []:
        models.append({
            "id": m.get("id"),
            "repo": m.get("repo"),
            "hf_url": m.get("hf_url"),
            "publisher": m.get("publisher"),
            "family": m.get("family"),
            "license": m.get("license") or m.get("licence"),
            "commercial": m.get("commercial"),
            "license_note": m.get("license_note") or m.get("licence_note"),
            "params_note": m.get("params_note"),
            "files": [str(x).lower() for x in (m.get("files") or m.get("archive_paths") or [])],
            "path_hint": str(m.get("archive_path") or m.get("repo") or "").lower(),
        })
    return {"fleet": fleet_specs, "models": models, "tuning": TUNING_HINTS, "generated": data.get("generated")}


def load_model_catalog():
    """Model licenses, HF links, fleet bandwidth ceilings, and Unsloth tuning hints (never leaks local paths)."""
    parsed = _cached_file(AIMODELS_DATA / "catalog.json", _parse_catalog)
    if parsed:
        return parsed
    return {"fleet": [
        {"id": "m5x1", "name": "Bosgame M5 (×1)", "bw_gbs": 215, "budget_gb": 108, "offload_gb": 118},
        {"id": "m5x2", "name": "Bosgame M5 (×2 RPC)", "bw_gbs": 215, "budget_gb": 210, "offload_gb": 225},
        {"id": "mbp", "name": "MacBook Pro (M4 Max 36 GB)", "bw_gbs": 410, "budget_gb": 27, "offload_gb": 32},
        {"id": "mini", "name": "Mac mini (M4 16 GB)", "bw_gbs": 120, "budget_gb": 10.5, "offload_gb": 12},
    ], "models": [], "tuning": TUNING_HINTS, "generated": None}


def _parse_preflights(path):
    latest = {}
    with path.open(newline="", encoding="utf-8", errors="replace") as handle:
        for row in csv.DictReader(handle):
            model = (row.get("model") or "").strip()
            res = (row.get("tool_call_result") or "").strip()
            if not model or not res:
                continue
            latest[model] = {
                "model": model,
                "provider": (row.get("hermes_provider") or "").strip(),
                "result": res,
                "passed": res == "PASS",
                "date": (row.get("date") or "")[:10],
                "candidate": (row.get("candidate") or "").strip()[:80],
                "notes": (row.get("notes") or "").strip()[:180],
            }
    return latest


def load_tool_preflights():
    """Latest tool-call preflight status per model from hermesai/benchmarks/luke-coding/receipts/preflight.csv."""
    return _cached_file(PREFLIGHT_CSV, _parse_preflights) or {}


def _snapshot_age_hours(path):
    if not path.is_file() or path.is_symlink():
        return None
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    stamps = []
    if isinstance(data, dict) and data.get("checked_at"):
        stamps.append(data["checked_at"])
    elif isinstance(data, list):
        stamps.extend(x.get("checked_at") for x in data if isinstance(x, dict) and x.get("checked_at"))
    newest = None
    for s in stamps:
        try:
            dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
            ts = dt.timestamp()
            if newest is None or ts > newest:
                newest = ts
        except ValueError:
            pass
    if newest is None:
        return None
    return round(max(0.0, (time.time() - newest) / 3600.0), 1)


def fleet_health_report(statuses):
    """Structured warnings, host tuning checklist, CLI inventory, and snapshot freshness."""
    warnings = []
    host_rows = []
    for h in statuses or []:
        name = h.get("host") or "?"
        if not h.get("online"):
            warnings.append({"level": "error", "host": name, "text": f"{name} is offline or unreachable"})
            host_rows.append({"host": name, "online": False})
            continue
        hl = h.get("health") or {}
        disk = hl.get("disk_root") or {}
        used_pct = disk.get("used_pct")
        if isinstance(used_pct, (int, float)) and used_pct >= 90:
            warnings.append({"level": "warn", "host": name,
                             "text": f"{name} root disk is {used_pct:.0f}% full ({disk.get('free_gib')} GiB free)"})
        if hl.get("temp_sudo"):
            warnings.append({"level": "warn", "host": name, "text": f"{name} still has temporary NOPASSWD sudo rule active"})
        if not h.get("firewall_on"):
            warnings.append({"level": "warn", "host": name, "text": f"{name} ufw incoming-drop firewall is not active"})
        lt = hl.get("llama_tuning") or {}
        if lt.get("hip") and not lt.get("rocwmma_fattn"):
            warnings.append({"level": "info", "host": name,
                             "text": f"{name} llama.cpp HIP built without WMMA FlashAttention (GGML_CUDA_FA=ON for gfx1151)"})
        tb_mtu = hl.get("tb_mtu")
        if isinstance(tb_mtu, int) and tb_mtu < 65000:
            warnings.append({"level": "info", "host": name,
                             "text": f"{name} thunderbolt0 MTU is {tb_mtu} (raising to 65520 boosts 2-box RPC throughput)"})
        if not hl.get("iommu_pt") and not hl.get("amd_iommu_off"):
            warnings.append({"level": "info", "host": name,
                             "text": f"{name} kernel lacks iommu=pt (adds ~10-15% Strix Halo prefill while keeping USB4 DMA safe)"})
        host_rows.append({
            "host": name, "online": True, "disk_root": disk,
            "firewall_on": bool(h.get("firewall_on")),
            "temp_sudo": bool(hl.get("temp_sudo")),
            "cpu_governor": hl.get("cpu_governor"),
            "power_dpm": hl.get("power_dpm"),
            "ttm_limit_gib": hl.get("ttm_limit_gib"),
            "amd_iommu_off": bool(hl.get("amd_iommu_off")),
            "iommu_pt": bool(hl.get("iommu_pt")),
            "tb_mtu": tb_mtu,
            "llama_tuning": lt,
            "cli_tools": hl.get("cli_tools") or [],
        })

    snapshots = []
    for rel in ("hosts/strix1.json", "hosts/strix2.json", "hosts/engines.json"):
        age_h = _snapshot_age_hours(ROOT / rel)
        stale = age_h is not None and age_h > 72
        snapshots.append({"file": rel, "age_hours": age_h, "stale": stale})
        if stale:
            warnings.append({"level": "info", "host": "lab", "text": f"{rel} snapshot is {int(age_h // 24)}d old"})

    return {"warnings": warnings, "hosts": host_rows, "snapshots": snapshots}


def wilson_ci(k, n, z=1.959963984540054):
    if not n or n <= 0:
        return (0.0, 0.0)
    p = k / n
    den = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / den
    half = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / den
    return (round(max(0.0, center - half), 3), round(min(1.0, center + half), 3))
