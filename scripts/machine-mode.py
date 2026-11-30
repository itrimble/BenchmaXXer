#!/usr/bin/env python3
"""Switch the Strix hosts between a benchmark run and ordinary coding.

Regular mode is a shell on the host. That shell sees the GPU, the network and your files.
A CLI agent (opencode, codex, claude, pi) talks to the model server on 127.0.0.1.

Bench mode is the next scored run. The runner starts a container that is not given
/dev/dri or /dev/kfd and has no network except the model socket. The host shell is unchanged.

The runner reads the mark: a single run refuses a host marked regular, and a matrix waits there
(without holding the GPU lock) until the host is marked bench again.

    python3 scripts/machine-mode.py
    python3 scripts/machine-mode.py status
    python3 scripts/machine-mode.py regular              # stop sandbox containers, keep the model
    python3 scripts/machine-mode.py regular --free-gpu   # also stop llama-server, rpc and Halogen
    python3 scripts/machine-mode.py bench
    python3 bench.py tui                                 # first menu item opens this

Stopping is listed and confirmed first. --yes skips that prompt. The weights download and
anything listening on 127.0.0.1:8188 are left running. StrixFold units are reported and
not stopped. The GPU lock is reported and not killed.
"""
import argparse
import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import fleet  # noqa: E402

BENCH_CONTAINER = re.compile(r"^bench-(?:run|score)-[0-9a-f]{12}(?:-s[0-9]{1,3})?$")
HALOGEN_CONTAINER = re.compile(r"^halogen-([0-9]{4,5})$")
LIBSTRIX_CONTAINER = re.compile(r"^libstrix-([0-9]{4,5})$")
UNIT_NAME = re.compile(r"^[a-zA-Z0-9@._-]+\.service$")
CONTROL = re.compile(r"[\x00-\x08\x0a-\x1f\x7f-\x9f]")
MODES = ("bench", "regular")
FIND_HALOGEN = (
    's=~/projects/bosgame/guide/scripts/halogen-serve.sh; '
    '[ -x "$s" ] || s=~/.local/share/bosgame-guide/scripts/halogen-serve.sh; '
    '[ -x "$s" ] || s=~/.local/bin/halogen-serve; '
)
FIND_LIBSTRIX = (
    's=~/projects/bosgame/guide/scripts/libstrix-serve.sh; '
    '[ -x "$s" ] || s=~/.local/share/bosgame-guide/scripts/libstrix-serve.sh; '
)

# Stdlib only. fleet.ssh pipes this to `python3 -` on the host.
INSPECT = r"""
import glob, json, os, re, socket, subprocess
out = {"containers": [], "other_containers": [], "llama_ports": [], "other_units": [],
       "rpc": "inactive", "lock_held": False, "lock_owner": "", "mode": "",
       "gtt_used": 0, "gtt_total": 0, "download": False, "comfy": False, "strixfold": [],
       "error": None}
bench = re.compile(r"^bench-(?:run|score)-[0-9a-f]{12}(?:-s[0-9]{1,3})?$")
halogen = re.compile(r"^(?:halogen|libstrix)-[0-9]{4,5}$")
try:
    names = subprocess.run(["podman", "ps", "--format", "{{.Names}}"],
                           capture_output=True, text=True, timeout=15).stdout.splitlines()
except (OSError, subprocess.TimeoutExpired):
    names = []
for name in names:
    name = name.strip()
    if bench.match(name) or halogen.match(name):
        out["containers"].append(name)
    elif name:
        out["other_containers"].append(name[:80])
units = subprocess.run(["systemctl", "--user", "list-units", "llama-server-*",
                        "--state=active,activating", "--no-legend", "--plain"],
                       capture_output=True, text=True).stdout
for line in units.splitlines():
    unit = line.split()[0] if line.split() else ""
    if not (unit.startswith("llama-server-") and unit.endswith(".service")):
        continue
    port = unit[len("llama-server-"):-len(".service")]
    if port.isdigit() and 18083 <= int(port) <= 18099:
        out["llama_ports"].append(int(port))
    elif unit:
        out["other_units"].append(unit)
rpc = subprocess.run(["systemctl", "--user", "is-active", "llama-rpc-50052"],
                     capture_output=True, text=True).stdout.strip()
out["rpc"] = rpc if rpc in ("active", "activating") else "inactive"
fold = subprocess.run(["systemctl", "--user", "list-units", "strixfold*",
                       "--state=active,activating", "--no-legend", "--plain"],
                      capture_output=True, text=True).stdout
for line in fold.splitlines():
    unit = line.split()[0] if line.split() else ""
    if "strixfold" in unit and unit.endswith(".service"):
        out["strixfold"].append(unit)
runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
lock = os.path.join(runtime, "bench-gpu.lock")
if os.path.exists(lock):
    try:
        fd = os.open(lock, os.O_RDWR)
    except OSError:
        fd = None
    if fd is not None:
        import fcntl
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                out["lock_held"] = True
            else:
                fcntl.flock(fd, fcntl.LOCK_UN)
            os.lseek(fd, 0, os.SEEK_SET)
            out["lock_owner"] = os.read(fd, 400).decode("utf-8", "replace").replace("\n", " ").strip()
        finally:
            os.close(fd)
try:
    word = open(os.path.expanduser("~/.local/state/bench-suite/mode")).read().strip().split()[0]
    if word in ("bench", "regular"):
        out["mode"] = word
except (OSError, IndexError):
    pass
device = next(iter(glob.glob("/sys/class/drm/card*/device/mem_info_gtt_total")), "")
if device:
    base = device[:-len("mem_info_gtt_total")]
    try:
        out["gtt_total"] = int(open(base + "mem_info_gtt_total").read())
        out["gtt_used"] = int(open(base + "mem_info_gtt_used").read())
    except (OSError, ValueError):
        pass
pidfile = os.path.expanduser("~/models/media/minimax-h3/download.pid")
try:
    os.kill(int(open(pidfile).read().strip()), 0)
    out["download"] = True
except (OSError, ValueError):
    pass
try:
    socket.create_connection(("127.0.0.1", 8188), 0.2).close()
    out["comfy"] = True
except OSError:
    pass
print(json.dumps(out))
"""


def clean(value, limit=200):
    text = CONTROL.sub("?", "" if value is None else str(value))
    return text if len(text) <= limit else text[:limit - 1] + "…"


def gib(nbytes):
    if not isinstance(nbytes, int) or nbytes <= 0:
        return None
    return f"{nbytes / 2**30:.1f}"


def inspect(host):
    """Read-only picture of one host. Does not take the GPU lock or stop anything."""
    host = fleet.check_name(host, "host")
    try:
        raw = fleet.ssh(host, "python3 -", stdin=INSPECT, timeout=25)
        data = json.loads(raw)
    except (OSError, ValueError, subprocess.TimeoutExpired, json.JSONDecodeError) as error:
        return {"host": host, "error": str(error)}
    if not isinstance(data, dict):
        return {"host": host, "error": "inspect returned no object"}
    data["host"] = host
    data.setdefault("error", None)
    return data


def _halogen_port(name):
    match = HALOGEN_CONTAINER.fullmatch(name)
    if not match:
        return None
    port = int(match.group(1))
    if not 1024 <= port <= 65535:
        return None
    return port


def _libstrix_port(name):
    match = LIBSTRIX_CONTAINER.fullmatch(name)
    if not match:
        return None
    port = int(match.group(1))
    return port if 1024 <= port <= 65535 else None


def plan(snap, free_gpu=False):
    """Actions regular mode would take. Bench mode takes none. Unknown names are left out."""
    if snap.get("error"):
        raise ValueError(f"{snap.get('host', '?')}: {snap['error']}")
    if free_gpu and snap.get("strixfold"):
        names = ", ".join(str(n) for n in snap["strixfold"])
        raise ValueError(f"{snap['host']} has StrixFold running ({names}). This switch does not stop it.")
    if free_gpu and snap.get("other_units"):
        names = ", ".join(str(n) for n in snap["other_units"])
        raise ValueError(f"{snap['host']} has a llama-server unit outside 18083-18099 ({names}). Nothing was stopped.")
    actions = []
    for name in snap.get("containers") or []:
        if isinstance(name, str) and BENCH_CONTAINER.fullmatch(name):
            actions.append(("podman-stop", name))
    if free_gpu:
        for port in snap.get("llama_ports") or []:
            port = int(port)
            if port not in fleet.PORTS:
                raise ValueError(f"port {port} is outside 18083-18099")
            actions.append(("unload-llama", port))
        if snap.get("rpc") in ("active", "activating"):
            actions.append(("stop-rpc", fleet.RPC_PORT))
        for name in snap.get("containers") or []:
            port = _halogen_port(name) if isinstance(name, str) else None
            if port is not None:
                actions.append(("halogen-stop", port))
            port = _libstrix_port(name) if isinstance(name, str) else None
            if port is not None:
                actions.append(("libstrix-stop", port))
    return tuple(actions)


def describe(action):
    kind, arg = action
    if kind == "podman-stop":
        if not BENCH_CONTAINER.fullmatch(arg):
            raise ValueError(f"refusing container name {arg!r}")
        return f"stop sandbox container {arg}"
    if kind == "unload-llama":
        return f"stop llama-server-{fleet.check_port(arg)}"
    if kind == "stop-rpc":
        if arg != fleet.RPC_PORT:
            raise ValueError("refusing to stop an RPC unit other than llama-rpc-50052")
        return "stop llama-rpc-50052"
    if kind == "halogen-stop":
        port = _halogen_port(f"halogen-{arg}")
        if port is None:
            raise ValueError(f"refusing Halogen port {arg!r}")
        return f"stop Halogen on 127.0.0.1:{port}"
    if kind == "libstrix-stop":
        port = _libstrix_port(f"libstrix-{arg}")
        if port is None:
            raise ValueError(f"refusing libstrix port {arg!r}")
        return f"stop libstrix (vLLM) on 127.0.0.1:{port}"
    raise ValueError(f"unknown action {kind}")


def format_actions(plans, snaps):
    lines = []
    for snap in snaps:
        host = snap["host"]
        actions = plans.get(host) or ()
        if actions:
            lines.append(f"{host} would stop:")
            lines.extend(f"  {describe(action)}" for action in actions)
        else:
            lines.append(f"{host}: nothing to stop.")
        left = []
        if not any(kind == "unload-llama" for kind, _ in actions) and snap.get("llama_ports"):
            left.append("llama-server " + ", ".join(str(p) for p in snap["llama_ports"]))
        if not any(kind == "halogen-stop" for kind, _ in actions):
            left.extend(name for name in snap.get("containers") or [] if _halogen_port(name))
        if not any(kind == "libstrix-stop" for kind, _ in actions):
            left.extend(name for name in snap.get("containers") or [] if _libstrix_port(name))
        if snap.get("download"):
            left.append("the weights download")
        if snap.get("comfy"):
            left.append("whatever is listening on 127.0.0.1:8188")
        if snap.get("strixfold"):
            left.append("StrixFold")
        if snap.get("other_containers"):
            left.append("other containers: " + ", ".join(clean(n, 40) for n in snap["other_containers"]))
        if left:
            lines.append("  left running: " + "; ".join(left))
        if snap.get("lock_held"):
            lines.append("  GPU lock stays held until the runner process exits: " + clean(snap.get("lock_owner"), 160))
    return "\n".join(lines)


def render(snaps):
    lines = ["A normal shell already sees the GPU. Bench mode hides it only inside the sandbox container.", ""]
    for snap in snaps:
        host = clean(snap.get("host"), 40)
        if snap.get("error"):
            lines.append(f"{host}: {clean(snap['error'], 300)}")
            continue
        intent = snap.get("mode") or "unset"
        lines.append(f"{host}  marked {clean(intent, 20)}")
        used, total = gib(snap.get("gtt_used")), gib(snap.get("gtt_total"))
        if used and total:
            lines.append(f"  GTT {used} / {total} GiB")
        if snap.get("llama_ports"):
            lines.append("  llama-server " + ", ".join(str(p) for p in snap["llama_ports"]))
        if snap.get("rpc") in ("active", "activating"):
            lines.append("  llama-rpc-50052")
        for name in snap.get("containers") or []:
            lines.append("  container " + clean(name, 80))
        for name in snap.get("other_containers") or []:
            lines.append("  other container " + clean(name, 80))
        if snap.get("strixfold"):
            lines.append("  strixfold " + ", ".join(clean(n, 60) for n in snap["strixfold"]))
        if snap.get("lock_held"):
            lines.append("  GPU lock held: " + clean(snap.get("lock_owner"), 160))
        if snap.get("download"):
            lines.append("  weights download still running")
        if snap.get("comfy"):
            lines.append("  127.0.0.1:8188 is open")
    return "\n".join(lines)


def _ssh(host, command, timeout=30):
    fleet.ssh(fleet.check_name(host, "host"), command, timeout=timeout)


def set_mode(host, mode):
    if mode not in MODES:
        raise ValueError(f"mode must be bench or regular, not {mode!r}")
    _ssh(host, "mkdir -p ~/.local/state/bench-suite && printf '%s\\n' "
         + shlex.quote(mode) + " > ~/.local/state/bench-suite/mode")


def apply(host, free_gpu, expected, inspect_host=None):
    """Mark the host regular, then stop exactly the actions just shown. Re-reads the host first."""
    inspect_host = inspect_host or inspect
    expected = tuple(expected)
    fresh = plan(inspect_host(host), free_gpu=free_gpu)
    if fresh != expected:
        raise ValueError(f"{host} changed since the list was shown. Nothing was stopped.")
    for action in fresh:
        describe(action)  # raises on a name this module did not construct, before anything changes
    # Mark first: a runner whose container is stopped below reads the mark before it would resume.
    set_mode(host, "regular")
    for action in fresh:
        describe(action)  # raises on a name this module did not construct
        kind, arg = action
        if kind == "podman-stop":
            name = shlex.quote(arg)
            _ssh(host, f"podman stop -t 20 {name} && podman rm -f {name}", timeout=90)
        elif kind == "unload-llama":
            fleet.unload(host, arg)
        elif kind == "stop-rpc":
            _ssh(host, "systemctl --user stop llama-rpc-50052; "
                 "systemctl --user reset-failed llama-rpc-50052 2>/dev/null; true")
        elif kind == "halogen-stop":
            _ssh(host, FIND_HALOGEN + 'if [ ! -x "$s" ]; then echo "halogen-serve is not installed" >&2; exit 1; fi; '
                 f'exec "$s" stop {arg}', timeout=120)
        elif kind == "libstrix-stop":
            _ssh(host, FIND_LIBSTRIX + 'if [ ! -x "$s" ]; then echo "libstrix-serve is not installed" >&2; exit 1; fi; '
                 f'exec "$s" stop {arg}', timeout=120)


def regular_hint(snaps):
    lines = ["Regular mode. A shell on the host sees the GPU, the network and your files.",
             "Point a CLI at the model on 127.0.0.1. This does not enter the sandbox."]
    for snap in snaps:
        if snap.get("error"):
            lines.append(f"{snap.get('host', '?')}: {clean(snap['error'], 200)}")
            continue
        host = clean(snap.get("host"), 40)
        ports = snap.get("llama_ports") or []
        halogen = [n for n in snap.get("containers") or [] if _halogen_port(n)]
        libstrix = [n for n in snap.get("containers") or [] if _libstrix_port(n)]
        if ports:
            lines.append(f"{host}: http://127.0.0.1:{ports[0]}/v1")
        elif halogen:
            port = _halogen_port(halogen[0])
            lines.append(f"{host}: Halogen at http://127.0.0.1:{port}/v1")
        elif libstrix:
            lines.append(f"{host}: libstrix at http://127.0.0.1:{_libstrix_port(libstrix[0])}/v1")
        else:
            lines.append(f"{host}: no model server is running. Load one, then point the CLI at it.")
        if snap.get("lock_held"):
            lines.append(f"{host}: the GPU lock is still held, so a new GPU job waits until that runner exits.")
    return "\n".join(lines)


def bench_hint():
    return ("Bench mode marked. The host shell is unchanged.\n"
            "A scored run starts its own container, without /dev/dri, /dev/kfd, or a network "
            "except the model socket. The model must already be running:\n"
            "  python3 runner/run.py --bench <id> --harness <name> --model local/<preset> --host <host>")


def _confirm_text(plans):
    if any(plans.values()):
        return "Stop what is listed above?"
    return "Mark these hosts? Nothing is stopped."


def interactive(hosts, choose, confirm, inspect_host=None, apply_host=None, set_mode_host=None):
    inspect_host = inspect_host or inspect
    apply_host = apply_host or apply
    set_mode_host = set_mode_host or set_mode
    snaps = [inspect_host(h) for h in hosts]
    print(render(snaps), flush=True)
    choice = choose("Machine mode", [
        "Status only",
        "Regular: code on the host, keep the loaded model",
        "Regular: free the GPU",
        "Bench: next run uses the sandbox",
    ])
    if choice == "Status only":
        return snaps
    if choice == "Bench: next run uses the sandbox":
        print("Nothing is stopped. The marker is the only change.", flush=True)
        if not confirm("Mark these hosts bench?"):
            print("Nothing changed.")
            return snaps
        for host in hosts:
            set_mode_host(host, "bench")
        print(bench_hint(), flush=True)
        return snaps
    free = choice == "Regular: free the GPU"
    if choice != "Regular: code on the host, keep the loaded model" and not free:
        raise ValueError(f"unknown choice {choice!r}")
    plans = {snap["host"]: plan(snap, free_gpu=free) for snap in snaps}
    print(format_actions(plans, snaps), flush=True)
    if not confirm(_confirm_text(plans)):
        print("Nothing changed.")
        return snaps
    for host, actions in plans.items():
        apply_host(host, free, actions)
    print(regular_hint([inspect_host(h) for h in hosts]), flush=True)
    return snaps


def gum_choose(header, options):
    if shutil.which("gum"):
        result = subprocess.run(["gum", "choose", "--header", header, *options],
                                check=True, stdout=subprocess.PIPE, text=True)
        return result.stdout.strip()
    for index, option in enumerate(options, 1):
        print(f"{index}. {option}")
    picked = int(input("Choice: ").strip())
    return options[picked - 1]


def gum_confirm(question):
    if shutil.which("gum"):
        return subprocess.run(["gum", "confirm", question]).returncode == 0
    print(question)
    return input("Type yes to continue: ").strip().lower() == "yes"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", nargs="?", choices=("status", "regular", "bench"))
    parser.add_argument("--host", action="append")
    parser.add_argument("--free-gpu", action="store_true",
                        help="regular: also stop llama-server, llama-rpc-50052 and Halogen")
    parser.add_argument("--yes", action="store_true", help="apply the stop list without prompting")
    args = parser.parse_args(argv)
    hosts = [fleet.check_name(h, "host") for h in (args.host or ["strix1", "strix2"])]
    if args.action is None:
        interactive(hosts, gum_choose, gum_confirm)
        return
    snaps = [inspect(h) for h in hosts]
    print(render(snaps), flush=True)
    if args.action == "status":
        return
    if args.action == "bench":
        if not args.yes and not gum_confirm("Mark these hosts bench? Nothing is stopped."):
            print("Nothing changed.")
            return
        for host in hosts:
            set_mode(host, "bench")
        print(bench_hint(), flush=True)
        return
    plans = {snap["host"]: plan(snap, free_gpu=args.free_gpu) for snap in snaps}
    print(format_actions(plans, snaps), flush=True)
    if not args.yes and not gum_confirm(_confirm_text(plans)):
        print("Nothing changed.")
        return
    for host, actions in plans.items():
        apply(host, args.free_gpu, actions)
    print(regular_hint([inspect(h) for h in hosts]), flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        raise SystemExit(clean(error, 600))
