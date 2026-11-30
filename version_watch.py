"""Installed versions on the hosts against the latest published ones. Report only: an engine upgrade in the middle
of a suite changes results, so upgrades stay deliberate and happen between suites.

Latest versions come from public release APIs (GitHub, npm, PyPI) with a generic User-Agent and no lab data in the
request. They are cached for a week in ~/bench-data/version-watch.json and refreshed in a background thread, so a
lab-map build never waits on the network. Halogen and libstrix ship as pinned container images and are listed with
their pin only.
"""
import json
import re
import threading
import time
import urllib.request
from pathlib import Path

CACHE = Path.home() / "bench-data" / "version-watch.json"
MAX_AGE_S = 7 * 86400
UA = {"User-Agent": "lab-version-watch", "Accept": "application/json"}
GUIDE = Path.home() / "projects" / "bosgame" / "guide" / "scripts"
_refreshing = threading.Lock()


def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=15) as resp:
        return json.loads(resp.read())


def _llama_latest():
    builds = [r["tag_name"] for r in _get("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=20")
              if re.fullmatch(r"b\d+", r.get("tag_name", ""))]
    return max(builds, key=lambda t: int(t[1:])) if builds else None


SOURCES = {
    "ComfyUI": lambda: _get("https://api.github.com/repos/Comfy-Org/ComfyUI/releases/latest")["tag_name"].lstrip("v"),
    "ComfyUI templates": lambda: _get("https://pypi.org/pypi/comfyui-workflow-templates/json")["info"]["version"],
    "llama.cpp": _llama_latest,
    "opencode": lambda: _get("https://registry.npmjs.org/@opencode%2Fcli/latest")["version"],
    "podman": lambda: _get("https://api.github.com/repos/containers/podman/releases/latest")["tag_name"].lstrip("v"),
}


def _refresh():
    latest, errors = {}, {}
    for name, fetch in SOURCES.items():
        try:
            latest[name] = fetch()
        except Exception as error:   # one source down must not hide the others
            errors[name] = f"{type(error).__name__}: {error}"[:160]
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps({"checked": time.time(), "latest": latest, "errors": errors}, indent=1) + "\n")


def latest(block=False):
    """The cached latest versions; starts a background refresh when the cache is missing or a week old."""
    try:
        data = json.loads(CACHE.read_text())
    except (OSError, ValueError):
        data = {"checked": 0, "latest": {}, "errors": {}}
    if time.time() - data.get("checked", 0) > MAX_AGE_S and _refreshing.acquire(blocking=False):
        def run():
            try:
                _refresh()
            finally:
                _refreshing.release()
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        if block:
            thread.join(60)
            return latest(block=False)
    return data


def _num(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or ""))


def _compare(name, have, want):
    if not have or not want:
        return "unknown", ""
    if name == "llama.cpp" and have.startswith("b") and want.startswith("b"):
        behind = int(want[1:]) - int(re.match(r"b(\d+)", have).group(1)) if re.match(r"b\d+", have) else None
        return ("current", "") if not behind or behind <= 0 else ("behind", f"{behind} builds behind")
    return ("current", "") if _num(have) >= _num(want) else ("behind", f"{want} available")


def _pin(script, pattern):
    try:
        m = re.search(pattern, (GUIDE / script).read_text())
        return m.group(1) if m else None
    except OSError:
        return None


def report(invs):
    data = latest()
    on = [i for i in invs if i.get("online")]
    installed = {
        "ComfyUI": {i["host"]: i["comfy"].get("version") for i in on},
        "ComfyUI templates": {i["host"]: i["comfy"].get("templates") for i in on},
        "llama.cpp": {i["host"]: i.get("llama_cpp") for i in on},
        "opencode": {i["host"]: (i.get("opencode") or [None])[-1] for i in on},
        "podman": {i["host"]: i.get("podman") for i in on},
    }
    rows = []
    for name, per_host in installed.items():
        want = data["latest"].get(name)
        states = [_compare(name, have, want) for have in per_host.values()]
        rank = lambda st: (st[0] == "behind", int((re.findall(r"\d+", st[1]) or ["0"])[0]) if st[0] == "behind" and "builds" in st[1] else 0)
        worst = max(states, key=rank) if states else ("unknown", "")
        rows.append({"name": name, "installed": per_host, "latest": want, "state": worst[0], "detail": worst[1],
                     "error": data["errors"].get(name)})
    for name, script, pattern in (("Halogen", "halogen-serve.sh", r"#\s*(\d+\.\d+\.\d+)"),
                                  ("libstrix", "libstrix-serve.sh", r"#\s*(\d+\.\d+\.\d+)")):
        rows.append({"name": name, "installed": {"pinned": _pin(script, pattern)}, "latest": None, "state": "pinned",
                     "detail": "container image pinned by digest; check its releases by hand", "error": None})
    return {"checked": data.get("checked") or None, "rows": rows}
