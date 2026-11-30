"""Things in the lab that drift or get stuck, found from lab_map's live scan plus the Mac's own files. Flags only:
nothing here stops, deletes or copies anything (scripts/sync-pins.py fixes parity when asked).

parity(invs)    files, voices, images, nodes, scripts and versions that differ between the hosts (and the Mac copy)
orphans(invs)   a ComfyUI on :8188 no run owns, a GPU lock whose holder is gone, bench containers past any budget
warnings(invs)  sustained heat, an idle loaded model, low disk on the Mac or a host, stalled or failed downloads
"""
import hashlib
import os
import shutil
import socket
import sqlite3
import time
from pathlib import Path

GUIDE = Path.home() / "projects" / "bosgame" / "guide"
DB = Path.home() / "bench-data" / "lab.sqlite"
HEAT_C, HEAT_MIN = 95.0, 10          # edge at or above this for this many minutes in the last hour
IDLE_GIB, IDLE_H = 20.0, 3           # GPU memory held this long with no generation and no run
MAC_DISK_GIB, HOST_DISK_GIB = 15, 100
STALL_S = 15 * 60                    # a .part file unchanged this long
CONTAINER_H = 5.5                    # longer than any budget (4 h) plus grace


def _mac_hashes():
    files = {f"scripts/{n}": n for n in ("model-serve.sh", "halogen-serve.sh", "libstrix-serve.sh", "strixfold-serve.sh")}
    files["models/presets.tsv"] = "presets.tsv"
    out = {}
    for rel, name in files.items():
        try:
            out[name] = hashlib.sha256((GUIDE / rel).read_bytes()).hexdigest()[:12]
        except OSError:
            out[name] = None
    return out


def _item(level, kind, host, text, fix=""):
    return {"level": level, "kind": kind, "host": host, "text": text, "fix": fix}


def parity(invs):
    on = [i for i in invs if i.get("online")]
    if len(on) < 2:
        return []
    names = [i["host"] for i in on]
    rows = []

    def differ(label, values, fix=""):
        if len({str(v) for v in values.values()}) > 1:
            rows.append({"item": label, "values": values, "fix": fix})

    mac = _mac_hashes()
    for script in mac:
        vals = {i["host"]: (i.get("hashes") or {}).get(script) for i in on}
        vals["Mac"] = mac[script]
        differ(script, vals, "copy the Mac's guide copy to both hosts (bosgame guide)")
    media = {i["host"]: {m["path"] for m in i["media"]} for i in on}
    for path in sorted(set().union(*media.values())):
        have = [h for h in names if path in media[h]]
        if len(have) < len(names):
            rows.append({"item": path, "values": {h: ("present" if h in have else "missing") for h in names},
                         "fix": "scripts/sync-pins.py --apply"})
    voices = {i["host"]: set(i["voices"]) for i in on}
    differ("Kokoro voices", {h: f"{len(v)} voices" for h, v in voices.items()}, "scripts/sync-pins.py --apply")
    differ("sandbox images", {i["host"]: ", ".join(sorted(x.split(":")[-1] for x in i["images"])) for i in on},
           "podman save | ssh <host> podman load")
    differ("ComfyUI custom nodes", {i["host"]: ", ".join(n for n in i["comfy"]["nodes"] if not n.startswith(("_", "example", "websocket"))) for i in on})
    for key, label in (("llama_cpp", "llama.cpp build"), ("podman", "podman"), ("torch", "ComfyUI torch")):
        differ(label, {i["host"]: i.get(key) for i in on})
    differ("ComfyUI", {i["host"]: i["comfy"].get("version") for i in on})
    differ("opencode", {i["host"]: ", ".join(i.get("opencode") or []) for i in on})
    return rows


def orphans(invs):
    out = []
    me = socket.gethostname().split(".")[0].lower()
    for inv in invs:
        if not inv.get("online"):
            continue
        h, c = inv["host"], inv.get("comfy_8188") or {}
        if c.get("pid") and not c.get("owned"):
            age = f" for {(inv['now'] - c['started']) / 3600:.0f} h" if c.get("started") else ""
            out.append(_item("warn", "orphan", h, f"ComfyUI pid {c['pid']} holds :8188{age} and no run owns it",
                             "stop it when the host is idle; a runner start would refuse the busy port"))
        lock = inv.get("gpu_lock") or ""
        if lock.startswith("{"):
            import json
            try:
                lj = json.loads(lock)
            except ValueError:
                lj = {}
            ctl = str(lj.get("controller") or "").split(".")[0].lower()
            dead = inv.get("gpu_lock_host_pid_alive") is False
            if ctl and ctl == me and lj.get("pid"):
                try:
                    os.kill(int(lj["pid"]), 0)
                except ProcessLookupError:
                    dead = True
                except (PermissionError, ValueError):
                    pass
            if dead:
                out.append(_item("warn", "orphan", h, f"GPU lock held by '{lj.get('owner')}' (pid {lj.get('pid')}), which has exited",
                                 "clear the lock file once nothing is running on the GPU"))
        for name, started in (inv.get("containers_started") or {}).items():
            hours = (inv["now"] - started) / 3600
            if name.startswith("bench-run-") and hours > CONTAINER_H:
                out.append(_item("warn", "orphan", h, f"{name} has run {hours:.1f} h, past any budget", "check its run, then podman rm -f"))
    return out


def _telemetry(host, since):
    try:
        with sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=2) as db:
            return db.execute("select ts, edge_c, gtt_used_gib, gen_tps, run_id from run_telemetry where host=? and ts>=? order by ts",
                              (host, since)).fetchall()
    except sqlite3.Error:
        return []


def warnings(invs, now=None):
    now = now or time.time()
    out = []
    free = shutil.disk_usage(Path.home()).free / 2**30
    if free < MAC_DISK_GIB:
        out.append(_item("warn", "disk", "Mac", f"{free:.0f} GiB free on the Mac (runs and fixtures live in ~/bench-data)",
                         "move old runs to the NAS or free space"))
    for inv in invs:
        h = inv["host"]
        if not inv.get("online"):
            out.append(_item("warn", "offline", h, f"{h} did not answer the scan", inv.get("error", "")[:160]))
            continue
        if inv["disk_free_gib"] < HOST_DISK_GIB:
            out.append(_item("warn", "disk", h, f"{inv['disk_free_gib']} GiB free of {inv['disk_gib']}"))
        for part in inv.get("partials") or []:
            if part["age_s"] > STALL_S:
                out.append(_item("info", "download", h, f"{part['path']} unchanged for {part['age_s'] // 60} min "
                                 f"({part['bytes'] / 2**30:.1f} GiB so far)", "paused or stalled; rerun scripts/fetch-pins.sh to resume"))
        for line in inv.get("fetch_fail") or []:
            out.append(_item("warn", "download", h, line, "check the file and rerun the fetch"))
        rows = _telemetry(h, now - 3600)
        hot = [ts for ts, edge, *_ in rows if edge is not None and edge >= HEAT_C]
        if hot and (hot[-1] - hot[0]) / 60 >= HEAT_MIN and len(hot) >= 0.5 * len(rows):
            out.append(_item("warn", "heat", h, f"edge at {HEAT_C:.0f} °C or more for {(hot[-1] - hot[0]) / 60:.0f} of the last 60 min",
                             "firmware fans are on auto; enable strix-halo-fand for more cooling"))
        idle = _telemetry(h, now - IDLE_H * 3600)
        if idle and (now - idle[0][0]) > IDLE_H * 3600 * 0.9 and all(
                (g or 0) >= IDLE_GIB and not (tps or 0) and not run for _ts, _e, g, tps, run in idle):
            out.append(_item("info", "idle", h, f"{idle[-1][2]:.0f} GiB of GPU memory held for {IDLE_H}+ h with no generation and no run",
                             "unload the model if nothing needs it"))
    return out


def guide_drift(invs, want):
    """Agents whose copy of the lab guide differs from the one the current scan generates (boxes and this Mac)."""
    import lab_guide
    machines = [(i["host"], i.get("guides") or {}) for i in invs if i.get("online")]
    mac = {}
    for agent, rel in lab_guide.GUIDE_FILES.items():
        path = Path.home() / rel
        home = Path.home() / (Path(rel).parts[0] if not rel.startswith(".config/") else "/".join(Path(rel).parts[:2]))
        if home.is_dir():
            try:
                mac[agent] = lab_guide.file_digest(path.read_text(errors="replace"))
            except OSError:
                mac[agent] = "missing"
    out = []
    for host, guides in machines + [("Mac", mac)]:
        stale = sorted(a for a, d in guides.items() if d != want)
        if stale:
            out.append(_item("info", "agent guide", host, f"lab guide missing or out of date for {', '.join(stale)}",
                             "python3 scripts/lab-agents.py guide --apply"))
    return out


ROUTER_FILES = ("lab_router.py", "probe_host.py", "lab_router_peer.sh", "lab_status.py")


def _sha12(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]
    except OSError:
        return None


def router_drift(invs, repo=Path(__file__).resolve().parent):
    """Machines whose installed lab-router files differ from this checkout (or are missing)."""
    want = {n: _sha12(repo / n) for n in ROUTER_FILES}
    mac = {n: _sha12(Path.home() / ".local/share/lab-router" / n) for n in ROUTER_FILES}
    out = []
    for host, have in [(i["host"], i.get("router_files")) for i in invs if i.get("online")] + [("Mac", mac)]:
        if not have:
            continue
        stale = [n for n in ROUTER_FILES if have.get(n) != want[n]]
        if stale:
            missing = all(have.get(n) is None for n in ROUTER_FILES)
            out.append(_item("info", "lab router", host, "lab router not installed" if missing else
                             f"lab router files differ from this checkout: {', '.join(stale)}",
                             "python3 scripts/lab-agents.py router --apply"))
    return out


def report(invs, guide=None):
    items = orphans(invs) + warnings(invs) + (guide_drift(invs, guide) if guide else []) + router_drift(invs)
    rows = parity(invs)
    return {"items": items, "parity": rows, "count": sum(1 for i in items if i["level"] == "warn") + (1 if rows else 0)}
