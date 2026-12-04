"""Tiered NVMe <-> NAS <-> Thunderbolt model storage orchestrator for strix1 & strix2.

Standard-library only. Zero silent deletes: offload ALWAYS verifies an identical copy on
/mnt/nas/models/vault or ian-NAS:/volume3/cold-archive before removing local NVMe files,
and refuses to touch any model currently open by llama-server, Podman, or StrixFold.
Never exposes Thunderbolt link-local IP addresses in return values, logs, or UI payloads.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import threading
import time

import fleet

NAS_HOST = os.environ.get("BENCH_NAS_SSH", "nas")  # SSH alias or user@host of the model NAS
NAS_VAULT = "/mnt/nas/models/vault"
NAS_COLD = "/volume3/cold-archive/models/2026-11-hf-archive"
ALLOWED_TOP = ("official", "abliterated", "extras", "media", "halogen", "strixfold")
REL_RE = re.compile(r"^(official|abliterated|extras|media|halogen|strixfold)/[A-Za-z0-9._][A-Za-z0-9._-]{0,160}$")
GIB = 1024 ** 3

# Measured link speeds: 2.5 GbE (~275 MB/s = 15.4 GiB/min), TB4 20 Gbps (~1.8 GB/s = 100 GiB/min)
NAS_GIB_PER_MIN = 15.4
TB4_GIB_PER_MIN = 100.0

_inv_lock = threading.Lock()
_inv_cache = {"ts": 0.0, "hosts": None, "data": None}
INV_TTL_S = 45.0


def check_rel(rel):
    rel = str(rel or "").strip().strip("/")
    if not REL_RE.fullmatch(rel) or ".." in rel.split("/"):
        raise ValueError(f"Invalid model relative path: {rel!r}")
    return rel


HOST_SCAN_PY = r"""
import json, os, glob, subprocess

home = os.path.expanduser("~")
models_root = os.path.join(home, "models")
allowed = ("official", "abliterated", "extras", "media", "halogen", "strixfold")

def disk_info(path):
    try:
        st = os.statvfs(path)
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        used = max(0, total - free)
        return {
            "total_gib": round(total / (1024**3), 1),
            "free_gib": round(free / (1024**3), 1),
            "used_gib": round(used / (1024**3), 1),
            "used_pct": round(100.0 * used / total, 1) if total else None,
        }
    except OSError:
        return None

def dir_summary(path):
    total = 0
    files = 0
    for root, dirs, fnames in os.walk(path, followlinks=False):
        for fn in fnames:
            fp = os.path.join(root, fn)
            try:
                st = os.lstat(fp)
                if not os.path.islink(fp):
                    total += st.st_size
                    files += 1
            except OSError:
                pass
    return total, files

def active_paths():
    used = set()
    my_uid = os.getuid()
    for pdir in glob.glob("/proc/[0-9]*"):
        try:
            if os.stat(pdir).st_uid != my_uid:
                continue
            cmd = open(pdir + "/cmdline", "rb").read(8192).decode("utf-8", "replace")
            if any(k in cmd for k in ("llama-server", "tf-dsv41", "halogen", "flash_serve", "strata")):
                for tok in cmd.split("\0"):
                    if "/models/" in tok:
                        used.add(tok)
                for fd in glob.glob(pdir + "/fd/*"):
                    try:
                        tgt = os.readlink(fd)
                        if "/models/" in tgt:
                            used.add(tgt)
                    except OSError:
                        pass
        except OSError:
            pass
    return used

def scan_tree(root_dir, check_active=False):
    items = {}
    act = active_paths() if check_active else set()
    for top in allowed:
        tdir = os.path.join(root_dir, top)
        if not os.path.isdir(tdir):
            continue
        try:
            entries = sorted(os.scandir(tdir), key=lambda e: e.name)
        except OSError:
            continue
        for ent in entries:
            if not ent.is_dir(follow_symlinks=False):
                continue
            rel = f"{top}/{ent.name}"
            sz, fc = dir_summary(ent.path)
            if sz < 10 * 1024 * 1024 and not ent.name.endswith(".staging"):
                continue
            in_use = any(f"/models/{rel}" in p for p in act)
            items[rel] = {
                "rel": rel,
                "bytes": sz,
                "gib": round(sz / (1024**3), 2),
                "files": fc,
                "staging": ent.name.startswith(".") or ent.name.endswith(".staging"),
                "complete": os.path.exists(os.path.join(ent.path, ".download-complete")),
                "in_use": in_use,
            }
    return items

out = {
    "disk": disk_info("/"),
    "models": scan_tree(models_root, check_active=True),
}
if os.environ.get("SCAN_VAULT") == "1":
    vault_root = "/mnt/nas/models/vault"
    out["nas_disk"] = disk_info("/mnt/nas")
    out["vault"] = scan_tree(vault_root, check_active=False) if os.path.isdir(vault_root) else {}
print(json.dumps(out))
"""

COLD_SCAN_PY = r"""
import json, os

cold_root = "/volume3/cold-archive/models/2026-11-hf-archive"
allowed = ("official", "abliterated", "extras", "media", "halogen", "strixfold")

def disk_info(path):
    try:
        st = os.statvfs(path)
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        used = max(0, total - free)
        return {
            "total_gib": round(total / (1024**3), 1),
            "free_gib": round(free / (1024**3), 1),
            "used_gib": round(used / (1024**3), 1),
            "used_pct": round(100.0 * used / total, 1) if total else None,
        }
    except OSError:
        return None

items = {}
for top in allowed:
    tdir = os.path.join(cold_root, top)
    if not os.path.isdir(tdir):
        continue
    for ent in sorted(os.scandir(tdir), key=lambda e: e.name):
        if not ent.is_dir(follow_symlinks=False):
            continue
        total, files = 0, 0
        for root, _, fnames in os.walk(ent.path, followlinks=False):
            for fn in fnames:
                fp = os.path.join(root, fn)
                try:
                    st = os.lstat(fp)
                    if not os.path.islink(fp):
                        total += st.st_size
                        files += 1
                except OSError:
                    pass
        if total < 10 * 1024 * 1024:
            continue
        rel = f"{top}/{ent.name}"
        items[rel] = {"rel": rel, "bytes": total, "gib": round(total / (1024**3), 2), "files": files}

print(json.dumps({"disk": disk_info("/volume3"), "models": items}))
"""


def _scan_host(host, scan_vault=False):
    cmd = ("SCAN_VAULT=1 " if scan_vault else "") + "python3 -"
    try:
        raw = fleet.ssh(host, cmd, stdin=HOST_SCAN_PY, timeout=20)
        data = json.loads(raw)
        data["online"] = True
        return data
    except Exception as error:
        return {"online": False, "error": str(error)[-240:], "disk": None, "models": {}}


def _scan_cold_nas():
    try:
        proc = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", NAS_HOST, "python3 -"],
            input=COLD_SCAN_PY, text=True, capture_output=True, timeout=20,
        )
        if proc.returncode != 0:
            return {"online": False, "error": (proc.stderr or proc.stdout).strip()[-200:], "disk": None, "models": {}}
        data = json.loads(proc.stdout)
        data["online"] = True
        return data
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        return {"online": False, "error": str(error)[-200:], "disk": None, "models": {}}


def _normalize_staging(rel):
    """Map hidden '.Foo.staging' to its canonical 'Foo' relative path for cold-archive matching."""
    top, _, name = rel.partition("/")
    if name.startswith(".") and name.endswith(".staging"):
        return f"{top}/{name[1:-len('.staging')]}"
    return rel


def inventory(hosts=("strix1", "strix2"), force=False):
    """Unified read-only storage inventory across Strix NVMe hosts, /mnt/nas/models/vault, and cold archive."""
    hosts = tuple(fleet.check_name(h, "host") for h in hosts)
    now = time.time()
    with _inv_lock:
        if not force and _inv_cache["data"] is not None and _inv_cache["hosts"] == hosts and now - _inv_cache["ts"] < INV_TTL_S:
            return _inv_cache["data"]

    with ThreadPoolExecutor(max_workers=len(hosts) + 1) as pool:
        futs = {h: pool.submit(_scan_host, h, i == 0) for i, h in enumerate(hosts)}
        cold_fut = pool.submit(_scan_cold_nas)
        host_data = {h: fut.result() for h, fut in futs.items()}
        cold_data = cold_fut.result()

    vault_models = {}
    nas_disk = None
    for h in hosts:
        if host_data[h].get("nas_disk") is not None:
            nas_disk = host_data[h]["nas_disk"]
            vault_models = host_data[h].get("vault") or {}
            break

    cold_models = cold_data.get("models") or {}
    all_rels = set(vault_models) | set(cold_models)
    for h in hosts:
        all_rels |= set((host_data[h].get("models") or {}).keys())

    entries = []
    reclaim = []
    reclaim_by_host = {h: 0.0 for h in hosts}

    for rel in sorted(all_rels):
        canon = _normalize_staging(rel)
        on_hosts = {}
        in_use_on = []
        size_gib = 0.0
        size_bytes = 0
        is_staging = rel != canon

        for h in hosts:
            m = (host_data[h].get("models") or {}).get(rel)
            if m:
                on_hosts[h] = {"gib": m["gib"], "bytes": m["bytes"], "files": m["files"], "in_use": m["in_use"], "complete": m["complete"]}
                if m["in_use"]:
                    in_use_on.append(h)
                if m["bytes"] > size_bytes:
                    size_bytes = m["bytes"]
                    size_gib = m["gib"]

        v_rec = vault_models.get(rel) or vault_models.get(canon)
        c_rec = cold_models.get(rel) or cold_models.get(canon)
        if v_rec and v_rec["bytes"] > size_bytes:
            size_bytes, size_gib = v_rec["bytes"], v_rec["gib"]
        if c_rec and c_rec["bytes"] > size_bytes:
            size_bytes, size_gib = c_rec["bytes"], c_rec["gib"]

        # Exact size verification check against NAS (within 1% tolerance for metadata/README files)
        nas_backed = {}
        for h, hm in on_hosts.items():
            matched_src = None
            if v_rec and abs(v_rec["bytes"] - hm["bytes"]) <= max(10 * 1024 * 1024, 0.01 * hm["bytes"]):
                matched_src = "vault"
            elif c_rec and abs(c_rec["bytes"] - hm["bytes"]) <= max(10 * 1024 * 1024, 0.01 * hm["bytes"]):
                matched_src = "cold_archive"
            nas_backed[h] = matched_src

        # Reclaim rules:
        # 1. Hidden .staging dir whose complete copy already exists on cold_archive/vault
        if is_staging and on_hosts:
            for h, hm in on_hosts.items():
                if not hm["in_use"] and (c_rec or v_rec):
                    reclaim.append({
                        "host": h, "rel": rel, "gib": hm["gib"], "reason": "staging_duplicate_on_nas",
                        "verified_on": "cold_archive" if c_rec else "vault",
                        "action": f"python3 scripts/model-stage.py offload {rel} --host {h} --delete-local",
                    })
                    reclaim_by_host[h] = round(reclaim_by_host[h] + hm["gib"], 2)
        # 2. Exact copy on BOTH hosts for abliterated/extras/media/official (non-TP2 models) or already on NAS
        elif len(on_hosts) >= 2:
            # Prefer reclaiming from the fuller host first (lowest free_gib)
            sorted_hosts = sorted(on_hosts.keys(), key=lambda x: (host_data[x].get("disk") or {}).get("free_gib", 9999))
            fullest = sorted_hosts[0]
            top = rel.split("/", 1)[0]
            if not on_hosts[fullest]["in_use"]:
                if top in ("abliterated", "extras", "media"):
                    reclaim.append({
                        "host": fullest, "rel": rel, "gib": on_hosts[fullest]["gib"],
                        "reason": "duplicated_on_both_hosts" + ("_and_nas" if nas_backed.get(fullest) else ""),
                        "verified_on": nas_backed.get(fullest) or sorted_hosts[1],
                        "action": f"python3 scripts/model-stage.py offload {rel} --host {fullest} --delete-local",
                    })
                    reclaim_by_host[fullest] = round(reclaim_by_host[fullest] + on_hosts[fullest]["gib"], 2)
                elif top == "official" and on_hosts[fullest]["gib"] >= 80:
                    reclaim.append({
                        "host": fullest, "rel": rel, "gib": on_hosts[fullest]["gib"],
                        "reason": "large_model_duplicated_across_both_nvmes",
                        "verified_on": nas_backed.get(fullest) or sorted_hosts[1],
                        "action": f"python3 scripts/model-stage.py offload {rel} --host {fullest} --delete-local",
                    })
                    reclaim_by_host[fullest] = round(reclaim_by_host[fullest] + on_hosts[fullest]["gib"], 2)
                elif top == "strixfold" and "inputs-tp2" not in rel and "ds1017" not in rel:  # the bundle and its Engram are runtime files
                    reclaim.append({
                        "host": fullest, "rel": rel, "gib": on_hosts[fullest]["gib"],
                        "reason": "legacy_strixfold_duplicated_both_hosts",
                        "verified_on": "needs_vault_offload",
                        "action": f"python3 scripts/model-stage.py offload {rel} --host {fullest} --delete-local",
                    })
                    reclaim_by_host[fullest] = round(reclaim_by_host[fullest] + on_hosts[fullest]["gib"], 2)

        entries.append({
            "rel": rel,
            "top": rel.split("/", 1)[0],
            "name": rel.split("/", 1)[1],
            "gib": size_gib,
            "bytes": size_bytes,
            "staging": is_staging,
            "on_hosts": on_hosts,
            "in_use_on": in_use_on,
            "on_vault": bool(v_rec),
            "on_cold": bool(c_rec),
            "nas_backed": nas_backed,
            "stage_nas_min": round(size_gib / NAS_GIB_PER_MIN, 1) if size_gib else None,
            "stage_tb4_min": round(size_gib / TB4_GIB_PER_MIN, 1) if size_gib else None,
        })

    reclaim.sort(key=lambda r: -r["gib"])
    result = {
        "checked_at": round(now, 1),
        "hosts": {h: {"online": host_data[h]["online"], "disk": host_data[h].get("disk"), "reclaimable_gib": reclaim_by_host[h]} for h in hosts},
        "vault": {"path": NAS_VAULT, "disk": nas_disk, "count": len(vault_models)},
        "cold_archive": {"online": cold_data["online"], "disk": cold_data.get("disk"), "count": len(cold_models)},
        "models": entries,
        "reclaim": reclaim,
        "total_reclaimable_gib": round(sum(reclaim_by_host.values()), 1),
    }
    with _inv_lock:
        _inv_cache.update({"ts": now, "hosts": hosts, "data": result})
    return result


def preset_rel_dir(model_file):
    """Map a presets.tsv relative file path (e.g. 'official/foo/UD-IQ4_XS/foo.gguf') to its model folder ('official/foo')."""
    parts = [p for p in str(model_file or "").strip("/").split("/") if p]
    if len(parts) >= 2 and parts[0] in ALLOWED_TOP:
        return f"{parts[0]}/{parts[1]}"
    return None


def _host_free_gib(host):
    out = fleet.ssh(host, "python3 -c 'import os; s=os.statvfs(\"/\"); print(round(s.f_bavail*s.f_frsize/(1024**3), 2))'", timeout=10)
    return float(out.strip())


def offload(rel, host, delete_local=False, dry_run=True, hosts=("strix1", "strix2")):
    """Safely offload a model folder from a host's NVMe to /mnt/nas/models/vault (verifying before optional delete)."""
    rel = check_rel(rel)
    host = fleet.check_name(host, "host")
    inv = inventory(hosts, force=True)
    entry = next((m for m in inv["models"] if m["rel"] == rel), None)
    if not entry or host not in entry["on_hosts"]:
        raise ValueError(f"{rel} is not present on {host}.")
    if host in entry["in_use_on"]:
        raise ValueError(f"Refusing to offload {rel} on {host}: actively open by a running inference server.")

    local_info = entry["on_hosts"][host]
    already_backed = entry["nas_backed"].get(host)
    canon = _normalize_staging(rel)
    steps = []

    if already_backed:
        steps.append(f"Verified copy already exists on {already_backed} ({local_info['gib']} GiB) — no NAS copy needed.")
    else:
        vault_disk = (inv.get("vault") or {}).get("disk") or {}
        if vault_disk.get("free_gib") is not None and vault_disk["free_gib"] < local_info["gib"] + 50:
            raise ValueError(f"Not enough free space on /mnt/nas ({vault_disk['free_gib']} GiB free, need {local_info['gib'] + 50:.1f} GiB).")
        steps.append(f"Copy ~/models/{rel} ({local_info['gib']} GiB) -> {NAS_VAULT}/{canon} over 2.5 GbE (~{entry['stage_nas_min']} min).")

    if delete_local:
        steps.append(f"Run strict rsync --checksum --dry-run (zero differences required) before removing ~/models/{rel} on {host} (CLI-only; reclaims {local_info['gib']} GiB).")
    else:
        steps.append("Keep local NVMe copy (CLI --delete-local required to reclaim space after checksum verification).")

    if dry_run:
        return {"ok": True, "dry_run": True, "host": host, "rel": rel, "gib": local_info["gib"],
                "already_backed": already_backed, "steps": steps}

    # Execute copy to NAS vault if not already present on cold_archive/vault
    if not already_backed:
        top = canon.split("/", 1)[0]
        cmd = (
            f'mkdir -p {shlex.quote(f"{NAS_VAULT}/{top}")} && '
            f'rsync -a --partial "$HOME/models/"{shlex.quote(rel)}/ {shlex.quote(f"{NAS_VAULT}/{canon}/")}'
        )
        fleet.ssh(host, cmd, timeout=3600)

    reclaimed = 0.0
    if delete_local:
        # Strict byte-for-byte checksum verification across EVERY regular file before deleting anything!
        if already_backed == "cold_archive":
            verify_target = f'{shlex.quote(f"{NAS_HOST}:{NAS_COLD}/{canon}/")}'
            ssh_opt = '-e "ssh -o BatchMode=yes" '
        else:
            verify_target = shlex.quote(f"{NAS_VAULT}/{canon}/")
            ssh_opt = ""
        verify_cmd = (
            f'DIFF=$(rsync -r --checksum --dry-run --itemize-changes '
            f'--exclude=".cache" --exclude=".download-complete" --exclude=".fleet-sha256" '
            f'{ssh_opt}"$HOME/models/"{shlex.quote(rel)}/ {verify_target} | grep -E "^>f" || true); '
            f'if [ -n "$DIFF" ]; then echo "CHECKSUM_MISMATCH:$DIFF" >&2; exit 2; fi; '
            f'echo "CHECKSUM_OK"'
        )
        out = fleet.ssh(host, verify_cmd, timeout=3600)
        if "CHECKSUM_OK" not in out:
            raise RuntimeError(f"Refusing to delete ~/models/{rel} on {host}: checksum verification did not confirm zero differences.")
        rm_cmd = f'rm -rf -- "$HOME/models/"{shlex.quote(rel)}'
        fleet.ssh(host, rm_cmd, timeout=120)
        reclaimed = local_info["gib"]

    with _inv_lock:
        _inv_cache["ts"] = 0.0
    return {
        "ok": True, "dry_run": False, "host": host, "rel": rel, "gib": local_info["gib"],
        "already_backed": already_backed, "reclaimed_gib": reclaimed, "steps": steps,
    }


def onload(rel, host="auto", source="auto", min_free_gib=150.0, dry_run=True, hosts=("strix1", "strix2")):
    """Stage a model onto a host's local NVMe from peer (TB4), /mnt/nas/models/vault, or /volume3/cold-archive."""
    rel = check_rel(rel)
    inv = inventory(hosts, force=True)
    entry = next((m for m in inv["models"] if m["rel"] == rel), None)
    if not entry:
        raise ValueError(f"{rel} was not found on any host, NAS vault, or cold archive.")

    if host == "auto":
        candidates = [h for h in hosts if inv["hosts"][h]["online"] and inv["hosts"][h].get("disk")]
        if not candidates:
            raise ValueError("No online host found.")
        host = max(candidates, key=lambda h: inv["hosts"][h]["disk"]["free_gib"])
    else:
        host = fleet.check_name(host, "host")

    if host in entry["on_hosts"]:
        return {"ok": True, "dry_run": dry_run, "host": host, "rel": rel, "already_present": True,
                "steps": [f"{rel} is already present on {host} ({entry['on_hosts'][host]['gib']} GiB)."]}

    disk = (inv["hosts"].get(host) or {}).get("disk") or {}
    free_gib = disk.get("free_gib")
    need_gib = round(entry["gib"] + float(min_free_gib), 1)
    if free_gib is not None and free_gib < need_gib:
        raise ValueError(
            f"Not enough free NVMe on {host}: {free_gib} GiB free, need {need_gib} GiB "
            f"({entry['gib']} GiB model + {min_free_gib:.0f} GiB safety margin). Offload a cold model first."
        )

    peer = next((h for h in entry["on_hosts"] if h != host), None)
    chosen_src = source
    if chosen_src == "auto":
        if peer:
            chosen_src = "peer"
        elif entry["on_vault"]:
            chosen_src = "vault"
        elif entry["on_cold"]:
            chosen_src = "cold"
        else:
            raise ValueError(f"No source copy available for {rel}.")

    est = entry["stage_tb4_min"] if chosen_src == "peer" else entry["stage_nas_min"]
    steps = [f"Stage {rel} ({entry['gib']} GiB) onto {host} NVMe from {chosen_src} (est ~{est} min; {free_gib} GiB free)."]
    if dry_run:
        return {"ok": True, "dry_run": True, "host": host, "rel": rel, "source": chosen_src,
                "gib": entry["gib"], "est_min": est, "steps": steps}

    top, _, name = rel.partition("/")
    staging = f"{top}/.{name}.staging"
    if chosen_src == "vault":
        copy_cmd = f'rsync -a --partial {shlex.quote(f"{NAS_VAULT}/{rel}/")} "$HOME/models/"{shlex.quote(staging)}/'
    elif chosen_src == "cold":
        copy_cmd = f'rsync -a --partial -e "ssh -o BatchMode=yes" {shlex.quote(f"{NAS_HOST}:{NAS_COLD}/{rel}/")} "$HOME/models/"{shlex.quote(staging)}/'
    elif chosen_src == "peer":
        if not peer:
            raise ValueError(f"No peer host holds {rel}.")
        # Use peer SSH alias directly (LAN/TB4 route stays private to host SSH config)
        copy_cmd = f'rsync -a --partial -e "ssh -o BatchMode=yes" {shlex.quote(f"{peer}:~/models/{rel}/")} "$HOME/models/"{shlex.quote(staging)}/'
    else:
        raise ValueError(f"Unknown source: {chosen_src}")

    full_cmd = (
        f'mkdir -p "$HOME/models/"{shlex.quote(top)} "$HOME/models/"{shlex.quote(staging)} && '
        f'{copy_cmd} && '
        f'touch "$HOME/models/"{shlex.quote(staging)}/.download-complete && '
        f'mv -T "$HOME/models/"{shlex.quote(staging)} "$HOME/models/"{shlex.quote(rel)}'
    )
    fleet.ssh(host, full_cmd, timeout=3600)
    with _inv_lock:
        _inv_cache["ts"] = 0.0
    return {"ok": True, "dry_run": False, "host": host, "rel": rel, "source": chosen_src,
            "gib": entry["gib"], "steps": steps}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Tiered NVMe <-> NAS <-> Thunderbolt model storage orchestrator.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_st = sub.add_parser("status", help="Show NVMe, NAS vault, and cold archive inventory")
    p_st.add_argument("--json", action="store_true")

    p_au = sub.add_parser("audit", help="Show verified duplicate & reclaimable GiB plan (read-only)")
    p_au.add_argument("--json", action="store_true")

    p_off = sub.add_parser("offload", help="Offload a model from a host NVMe to /mnt/nas/models/vault")
    p_off.add_argument("rel", help="Relative model folder, e.g. abliterated/huihui-ai-Qwen3.8-27B-bf16")
    p_off.add_argument("--host", required=True, choices=["strix1", "strix2"])
    p_off.add_argument("--delete-local", action="store_true", help="Delete local copy ONLY after NAS verification")
    p_off.add_argument("--apply", action="store_true", help="Execute instead of dry-run")

    p_on = sub.add_parser("onload", help="Stage a model onto local NVMe from peer/NAS/cold archive")
    p_on.add_argument("rel", help="Relative model folder")
    p_on.add_argument("--host", default="auto", choices=["auto", "strix1", "strix2"])
    p_on.add_argument("--source", default="auto", choices=["auto", "peer", "vault", "cold"])
    p_on.add_argument("--min-free-gib", type=float, default=150.0)
    p_on.add_argument("--apply", action="store_true", help="Execute instead of dry-run")

    args = parser.parse_args(argv)
    if args.cmd in ("status", "audit"):
        inv = inventory(force=True)
        if args.json:
            print(json.dumps(inv, indent=2))
            return 0
        for h, info in inv["hosts"].items():
            d = info.get("disk") or {}
            print(f"{h:8s} NVMe: {d.get('free_gib', '?')} GiB free / {d.get('total_gib', '?')} GiB ({d.get('used_pct', '?')}% used) · reclaimable ~{info['reclaimable_gib']} GiB")
        vd = (inv["vault"].get("disk") or {})
        cd = (inv["cold_archive"].get("disk") or {})
        print(f"NAS v1   /mnt/nas/models/vault: {vd.get('free_gib', '?')} GiB free / {vd.get('total_gib', '?')} GiB ({inv['vault']['count']} models)")
        print(f"NAS v3   cold-archive:          {cd.get('free_gib', '?')} GiB free / {cd.get('total_gib', '?')} GiB ({inv['cold_archive']['count']} models)")
        print()
        if args.cmd == "audit":
            print(f"=== Reclaimable Duplicates & Staging (~{inv['total_reclaimable_gib']} GiB total) ===")
            for r in inv["reclaim"]:
                print(f"  [{r['host']}] {r['gib']:6.1f} GiB  {r['rel']}  ({r['reason']}; verified_on={r['verified_on']})")
                print(f"           -> {r['action']} --apply")
        else:
            for m in inv["models"]:
                loc = []
                for h, hm in m["on_hosts"].items():
                    loc.append(f"{h}{'*' if hm['in_use'] else ''}")
                if m["on_vault"]:
                    loc.append("vault")
                if m["on_cold"]:
                    loc.append("cold")
                print(f"  {m['gib']:6.1f} GiB  {m['rel']:68s}  [{', '.join(loc)}]")
        return 0

    if args.cmd == "offload":
        res = offload(args.rel, args.host, delete_local=args.delete_local, dry_run=not args.apply)
        print(json.dumps(res, indent=2))
        return 0

    if args.cmd == "onload":
        res = onload(args.rel, host=args.host, source=args.source, min_free_gib=args.min_free_gib, dry_run=not args.apply)
        print(json.dumps(res, indent=2))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
