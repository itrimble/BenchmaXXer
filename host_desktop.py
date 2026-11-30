"""Low-latency Wayland desktop streaming (MJPEG over persistent SSH), persistent input injection, and Screen Sharing.

Architecture & security invariants:
- Video (`GET /host/<host>/stream.mjpg`): one persistent SSH worker per active viewer using `zwlr_screencopy_manager_v1`
  (reused `memfd` `wl_shm` buffer + `copy_with_damage`) and `libturbojpeg.so.0` SIMD JPEG (~15 ms at 4K, 0% CPU when
  idle, zero GPU/ROCm interference, zero new ports or tunnels). Automatically terminates when the browser disconnects.
- Input (`POST /host/<host>/input`): one persistent SSH worker per host holding an open `zwlr_virtual_pointer_v1`
  socket + `wtype` (~3-5 ms LAN latency, reaped after 60 s idle). All actions/keys/modifiers/coordinates are strictly
  allowlisted and passed as JSON over stdin — never interpolated into a shell.
- Interactive 60 fps native option (`POST /host/<host>/desktop`): launches macOS Screen Sharing (`open vnc://<target>`)
  to `wayshare` (:5900). Resolved SSH HostName values are validated and NEVER returned in HTTP responses or logs.
"""
import base64
import json
import re
import select
import socket
import struct
import subprocess
import sys
import threading
import time

import fleet

SCREEN_MAX_BYTES = 4 * 1024 * 1024
SCREEN_CACHE_TTL_S = 0.25
INPUT_IDLE_REAP_S = 60.0
HOST_ADDR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
KEY_NAME_RE = re.compile(r"^[A-Za-z0-9_]{1,24}$")
ALLOWED_MODS = ("shift", "ctrl", "alt", "logo")
ALLOWED_BUTTONS = {"left": 272, "right": 273, "middle": 274}
ALLOWED_ACTIONS = {"click", "dblclick", "move", "drag", "scroll", "type", "key", "wake", "omarchy", "open_url"}
ALLOWED_WEB_PORTS = {3000, 6006, 7860, 8080, 8188, 8189, 8888} | set(range(18083, 18100))
ALLOWED_OMARCHY_CMDS = {
    "menu", "apps", "terminal", "browser", "files", "activity", "quake", "keys", "clipboard",
    "system", "dismiss_notifs", "open_comfyui",
    "win_maximize", "win_fullscreen", "win_minimize", "win_float", "win_split", "win_pop", "win_close",
    "scratchpad", "ws_prev", "ws_next", "ws_1", "ws_2", "ws_3", "ws_4", "ws_5",
}

_screen_lock = threading.Lock()
_screen_cache = {}  # host -> (ts, jpeg_bytes)
_workers_lock = threading.Lock()
_input_workers = {}  # host -> _InputWorker

# One-shot fallback screenshot (`GET /host/<host>/screen.jpg`). Uses full-speed grim without software downscaling (~31 ms).
SCREEN_PROBE = r"""
import base64, glob, json, os, subprocess

CAP = 4 * 1024 * 1024
xdg = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
env = dict(os.environ, XDG_RUNTIME_DIR=xdg)

if not env.get("WAYLAND_DISPLAY"):
    socks = sorted(
        os.path.basename(p) for p in glob.glob(os.path.join(xdg, "wayland-[0-9]*"))
        if not p.endswith(".lock")
    )
    if socks:
        env["WAYLAND_DISPLAY"] = socks[0]

if not env.get("HYPRLAND_INSTANCE_SIGNATURE"):
    hdir = os.path.join(xdg, "hypr")
    try:
        subs = sorted(
            (os.path.join(hdir, d) for d in os.listdir(hdir) if os.path.isdir(os.path.join(hdir, d))),
            key=os.path.getmtime, reverse=True,
        )
        if subs:
            env["HYPRLAND_INSTANCE_SIGNATURE"] = os.path.basename(subs[0])
    except OSError:
        pass

if not env.get("WAYLAND_DISPLAY"):
    print(json.dumps({"error": "No Wayland display socket found on host."}))
    raise SystemExit(0)

try:
    res = subprocess.run(["grim", "-t", "jpeg", "-q", "65", "-"], env=env, capture_output=True, timeout=6)
except (OSError, subprocess.SubprocessError) as exc:
    print(json.dumps({"error": f"grim unavailable: {exc}"}))
    raise SystemExit(0)

if res.returncode == 0 and res.stdout:
    data = res.stdout
    if len(data) > CAP:
        print(json.dumps({"error": "Screenshot exceeded 4 MiB limit."}))
        raise SystemExit(0)
    print(json.dumps({"ok": True, "bytes": len(data), "b64": base64.b64encode(data).decode("ascii")}))
else:
    err = (res.stderr.decode("utf-8", "replace") if res.stderr else f"grim exited {res.returncode}").strip()[:200]
    print(json.dumps({"error": err or "Desktop capture failed."}))
""".strip()

# Persistent Wayland screencopy + libturbojpeg frame streamer (stdlib only).
# Writes length-prefixed JPEG frames (`>I` length + raw JPEG bytes) to stdout. Uses `copy_with_damage` after frame 0 so
# idle desktops consume ~0% CPU and 0 bytes/s, while motion streams at ~15-20 ms/frame (~25-30 fps).
STREAM_RUNNER = r"""
import array, ctypes, glob, mmap, os, select, socket, struct, subprocess, sys, time

fps = max(1, min(30, int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 24))
quality = max(35, min(85, int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 65))
min_interval = 1.0 / fps

xdg = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
env = dict(os.environ, XDG_RUNTIME_DIR=xdg)
if not env.get("WAYLAND_DISPLAY"):
    socks = sorted(
        os.path.basename(p) for p in glob.glob(os.path.join(xdg, "wayland-[0-9]*"))
        if not p.endswith(".lock")
    )
    if socks:
        env["WAYLAND_DISPLAY"] = socks[0]
if not env.get("WAYLAND_DISPLAY"):
    raise SystemExit(2)

out = sys.stdout.buffer

def emit_frame(jpg_bytes):
    out.write(struct.pack(">I", len(jpg_bytes)) + jpg_bytes)
    out.flush()

# Load libturbojpeg; fall back to grim loop only if unavailable
tj = None
tj_handle = None
try:
    tj = ctypes.CDLL("libturbojpeg.so.0")
    tj.tjInitCompress.restype = ctypes.c_void_p
    tj.tjCompress2.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_ulong),
        ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ]
    tj.tjFree.argtypes = [ctypes.c_void_p]
    tj.tjDestroy.argtypes = [ctypes.c_void_p]
    tj_handle = tj.tjInitCompress()
except OSError:
    tj = None

if not tj or not tj_handle:
    try:
        while True:
            t0 = time.monotonic()
            r = subprocess.run(["grim", "-t", "jpeg", "-q", str(quality), "-"], env=env, capture_output=True, timeout=5)
            if r.returncode == 0 and r.stdout:
                emit_frame(r.stdout)
            dt = time.monotonic() - t0
            if dt < min_interval:
                time.sleep(min_interval - dt)
    except (BrokenPipeError, KeyboardInterrupt):
        raise SystemExit(0)

TJPF_RGBX, TJPF_BGRX, TJSAMP_420 = 7, 8, 2
TJFLAG_BOTTOMUP, TJFLAG_FASTDCT = 2, 2048

def wl_msg(obj, op, payload=b""):
    return struct.pack("<IHH", obj, op, 8 + len(payload)) + payload

def wl_str(s):
    b = s.encode("utf-8") + b"\0"
    return struct.pack("<I", len(b)) + b + (b"\0" * ((-len(b)) & 3))

def pixfmt_for(wl_fmt):
    # WL_SHM_FORMAT_ABGR8888 (0x34324241) / XBGR8888 (0x34324258) -> RGBX; ARGB8888 (0) / XRGB8888 (1) -> BGRX
    if wl_fmt in (0x34324241, 0x34324258):
        return TJPF_RGBX
    return TJPF_BGRX

sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
sock.connect(os.path.join(xdg, env["WAYLAND_DISPLAY"]))
sock.sendall(wl_msg(1, 1, struct.pack("<I", 2)) + wl_msg(1, 0, struct.pack("<I", 3)))
buf = b""
globs = {}
done = False
while not done:
    chunk = sock.recv(65536)
    if not chunk:
        raise SystemExit(1)
    buf += chunk
    while len(buf) >= 8:
        obj, op, sz = struct.unpack_from("<IHH", buf, 0)
        if len(buf) < sz:
            break
        body = buf[8:sz]; buf = buf[sz:]
        if obj == 2 and op == 0:
            name, slen = struct.unpack_from("<II", body, 0)
            iface = body[8:8 + slen - 1].decode("utf-8", "replace")
            ver = struct.unpack_from("<I", body, 8 + ((slen + 3) & ~3))[0]
            globs[iface] = (name, ver)
        elif obj == 3 and op == 0:
            done = True

if "zwlr_screencopy_manager_v1" not in globs or "wl_shm" not in globs or "wl_output" not in globs:
    raise SystemExit(3)

shm_n, _ = globs["wl_shm"]
out_n, out_v = globs["wl_output"]
sc_n, sc_v = globs["zwlr_screencopy_manager_v1"]
sc_ver = min(sc_v, 3)
sock.sendall(
    wl_msg(2, 0, struct.pack("<I", shm_n) + wl_str("wl_shm") + struct.pack("<II", 1, 4))
    + wl_msg(2, 0, struct.pack("<I", out_n) + wl_str("wl_output") + struct.pack("<II", min(out_v, 4), 5))
    + wl_msg(2, 0, struct.pack("<I", sc_n) + wl_str("zwlr_screencopy_manager_v1") + struct.pack("<II", sc_ver, 6))
)

next_id = 7
shm_fd = None
shm_mm = None
shm_addr = 0
shm_spec = None  # (fmt, w, h, stride)
pool_id = None
buf_id = None

def ensure_shm(fmt, w, h, stride):
    global next_id, shm_fd, shm_mm, shm_addr, shm_spec, pool_id, buf_id
    if shm_spec == (fmt, w, h, stride) and shm_mm is not None:
        return
    if buf_id is not None:
        sock.sendall(wl_msg(buf_id, 0))  # wl_buffer.destroy
    if pool_id is not None:
        sock.sendall(wl_msg(pool_id, 1))  # wl_shm_pool.destroy
    if shm_mm is not None:
        shm_mm.close()
    if shm_fd is not None:
        os.close(shm_fd)
    size = stride * h
    shm_fd = os.memfd_create("bench-sc")
    os.ftruncate(shm_fd, size)
    shm_mm = mmap.mmap(shm_fd, size, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE)
    shm_addr = ctypes.addressof(ctypes.c_char.from_buffer(shm_mm))
    pool_id, buf_id = next_id, next_id + 1
    next_id += 2
    sock.sendmsg(
        [wl_msg(4, 0, struct.pack("<Ii", pool_id, size))],
        [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [shm_fd]))],
    )
    sock.sendall(wl_msg(pool_id, 0, struct.pack("<Iiiiii", buf_id, 0, w, h, stride, fmt)))
    shm_spec = (fmt, w, h, stride)

frame_num = 0
last_emit = 0.0
try:
    while True:
        fid = next_id
        next_id += 1
        if next_id > 0x0FFFFFF0:
            break  # clean reconnect after millions of frames
        sock.sendall(wl_msg(6, 0, struct.pack("<IiI", fid, 1, 5)))  # capture_output(overlay_cursor=1)
        fmt = w = h = stride = None
        flags = 0
        got_buffer = False
        failed = False
        while not got_buffer and not failed:
            r, _, _ = select.select([sock], [], [], 2.0)
            if not r:
                continue
            chunk = sock.recv(65536)
            if not chunk:
                raise SystemExit(0)
            buf += chunk
            while len(buf) >= 8:
                obj, op, sz = struct.unpack_from("<IHH", buf, 0)
                if len(buf) < sz:
                    break
                body = buf[8:sz]; buf = buf[sz:]
                if obj != fid:
                    continue
                if op == 0:  # buffer
                    fmt, w, h, stride = struct.unpack_from("<IIII", body, 0)
                    if sc_ver < 3:
                        got_buffer = True
                elif op == 6:  # buffer_done (v3)
                    got_buffer = True
                elif op == 3:  # failed
                    failed = True
        if failed or fmt is None or w <= 0 or h <= 0:
            sock.sendall(wl_msg(fid, 1))
            time.sleep(0.1)
            continue
        ensure_shm(fmt, w, h, stride)
        # Frame 0 uses copy (immediate initial frame); subsequent frames use copy_with_damage (0 CPU while idle)
        copy_op = 2 if (frame_num > 0 and sc_ver >= 2) else 0
        sock.sendall(wl_msg(fid, copy_op, struct.pack("<I", buf_id)))
        ready = False
        while not ready and not failed:
            r, _, _ = select.select([sock], [], [], 1.0)
            if not r:
                # Idle wait: emit zero-length heartbeat to detect broken pipe promptly? No — stdout write only on frame,
                # check if parent closed stdin/pipe via zero-byte select on stderr/stdout or wait cleanly.
                continue
            chunk = sock.recv(65536)
            if not chunk:
                raise SystemExit(0)
            buf += chunk
            while len(buf) >= 8:
                obj, op, sz = struct.unpack_from("<IHH", buf, 0)
                if len(buf) < sz:
                    break
                body = buf[8:sz]; buf = buf[sz:]
                if obj != fid:
                    continue
                if op == 1:  # flags
                    flags = struct.unpack_from("<I", body, 0)[0]
                elif op == 2:  # ready
                    ready = True
                elif op == 3:  # failed
                    failed = True
        sock.sendall(wl_msg(fid, 1))  # destroy frame
        if failed:
            shm_spec = None
            time.sleep(0.05)
            continue
        out_ptr = ctypes.c_void_p()
        out_sz = ctypes.c_ulong(0)
        tj_flags = TJFLAG_FASTDCT | (TJFLAG_BOTTOMUP if (flags & 1) else 0)
        rc = tj.tjCompress2(
            tj_handle, ctypes.c_void_p(shm_addr), w, stride, h,
            pixfmt_for(fmt), ctypes.byref(out_ptr), ctypes.byref(out_sz),
            TJSAMP_420, quality, tj_flags,
        )
        if rc == 0 and out_ptr.value and out_sz.value:
            jpg = ctypes.string_at(out_ptr.value, out_sz.value)
            tj.tjFree(out_ptr)
            emit_frame(jpg)
            frame_num += 1
        elif out_ptr.value:
            tj.tjFree(out_ptr)
        now = time.monotonic()
        wait = min_interval - (now - last_emit)
        if wait > 0.002:
            time.sleep(wait)
        last_emit = time.monotonic()
except (BrokenPipeError, KeyboardInterrupt, OSError):
    pass
finally:
    try:
        tj.tjDestroy(tj_handle)
    except Exception:
        pass
    try:
        if shm_mm is not None:
            shm_mm.close()
        if shm_fd is not None:
            os.close(shm_fd)
        sock.close()
    except Exception:
        pass
""".strip()

# Persistent Wayland input daemon (stdlib only). Holds ONE open zwlr_virtual_pointer_v1 socket for ~3 ms input RTT.
INPUT_DAEMON = r"""
import glob, json, os, socket, struct, subprocess, sys, time

xdg = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
env = dict(os.environ, XDG_RUNTIME_DIR=xdg)

if not env.get("WAYLAND_DISPLAY"):
    socks = sorted(
        os.path.basename(p) for p in glob.glob(os.path.join(xdg, "wayland-[0-9]*"))
        if not p.endswith(".lock")
    )
    if socks:
        env["WAYLAND_DISPLAY"] = socks[0]

if not env.get("HYPRLAND_INSTANCE_SIGNATURE"):
    hdir = os.path.join(xdg, "hypr")
    try:
        subs = sorted(
            (os.path.join(hdir, d) for d in os.listdir(hdir) if os.path.isdir(os.path.join(hdir, d))),
            key=os.path.getmtime, reverse=True,
        )
        if subs:
            env["HYPRLAND_INSTANCE_SIGNATURE"] = os.path.basename(subs[0])
    except OSError:
        pass

if not env.get("WAYLAND_DISPLAY"):
    print(json.dumps({"error": "No Wayland display socket found on host."}), flush=True)
    raise SystemExit(1)

def wl_msg(obj, op, payload=b""):
    return struct.pack("<IHH", obj, op, 8 + len(payload)) + payload

def wl_str(s):
    b = s.encode("utf-8") + b"\0"
    return struct.pack("<I", len(b)) + b + (b"\0" * ((-len(b)) & 3))

def wl_fixed(v):
    return int(round(float(v) * 256.0))

def now_ms():
    return int(time.monotonic() * 1000) & 0xFFFFFFFF

sock = None
next_cb = 6

def ensure_vptr():
    global sock, next_cb
    if sock is not None:
        return sock
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(os.path.join(xdg, env["WAYLAND_DISPLAY"]))
    s.sendall(wl_msg(1, 1, struct.pack("<I", 2)) + wl_msg(1, 0, struct.pack("<I", 3)))
    s.settimeout(1.5)
    buf = b""
    globs = {}
    done = False
    while not done:
        chunk = s.recv(65536)
        if not chunk:
            break
        buf += chunk
        while len(buf) >= 8:
            obj, op, size = struct.unpack_from("<IHH", buf, 0)
            if len(buf) < size:
                break
            body = buf[8:size]; buf = buf[size:]
            if obj == 2 and op == 0:
                name, slen = struct.unpack_from("<II", body, 0)
                iface = body[8:8 + slen - 1].decode("utf-8", "replace")
                ver = struct.unpack_from("<I", body, 8 + ((slen + 3) & ~3))[0]
                globs[iface] = (name, ver)
            elif obj == 3 and op == 0:
                done = True
    if "zwlr_virtual_pointer_manager_v1" not in globs:
        s.close()
        raise RuntimeError("Compositor does not expose zwlr_virtual_pointer_manager_v1")
    vp_name, vp_ver = globs["zwlr_virtual_pointer_manager_v1"]
    s.sendall(
        wl_msg(2, 0, struct.pack("<I", vp_name) + wl_str("zwlr_virtual_pointer_manager_v1") + struct.pack("<II", min(vp_ver, 2), 4))
        + wl_msg(4, 0, struct.pack("<II", 0, 5))
    )
    next_cb = 6
    sock = s
    return sock

def sync_vptr(s):
    global next_cb
    cb = next_cb
    next_cb += 1
    if next_cb > 0x0FFFFFF0:
        next_cb = 6
    s.sendall(wl_msg(1, 0, struct.pack("<I", cb)))
    s.settimeout(1.0)
    buf = b""
    while True:
        try:
            chunk = s.recv(65536)
        except socket.timeout:
            break
        if not chunk:
            raise OSError("Wayland display disconnected")
        buf += chunk
        while len(buf) >= 8:
            obj, op, size = struct.unpack_from("<IHH", buf, 0)
            if len(buf) < size:
                break
            buf = buf[size:]
            if obj == cb and op == 0:
                return

def wake_dpms():
    for cmd in (["hyprctl", "dispatch", 'hl.dsp.dpms({action="enable"})'], ["hyprctl", "dispatch", "dpms", "on"]):
        try:
            r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=2)
            if r.returncode == 0 and "ok" in (r.stdout or "").lower():
                break
        except (OSError, subprocess.SubprocessError):
            pass

def _spawn_detached(argv):
    subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

def _hypr_dispatch(*args):
    subprocess.run(["hyprctl", "dispatch", *args], env=env, capture_output=True, text=True, timeout=2)

def run_omarchy(cmd_id):
    if cmd_id == "menu":
        _spawn_detached(["omarchy-menu", "toggle", "root"])
    elif cmd_id == "apps":
        _spawn_detached(["omarchy-shell", "omarchy.dock", "apps"])
    elif cmd_id == "terminal":
        _spawn_detached(["omarchy-launch-terminal"])
    elif cmd_id == "browser":
        _spawn_detached(["omarchy-launch-browser"])
    elif cmd_id == "open_comfyui":
        _spawn_detached(["omarchy-launch-browser", "http://127.0.0.1:8188"])
    elif cmd_id == "files":
        _spawn_detached(["omarchy-launch-nautilus"])
    elif cmd_id == "activity":
        _spawn_detached(["omarchy-launch-tui", "btop"])
    elif cmd_id == "quake":
        _hypr_dispatch("togglespecialworkspace", "qconsole")
    elif cmd_id == "keys":
        _spawn_detached(["omarchy-menu-keybindings"])
    elif cmd_id == "clipboard":
        _spawn_detached(["omarchy-shell", "shell", "toggle", "omarchy.clipboard"])
    elif cmd_id == "system":
        _spawn_detached(["omarchy-menu", "toggle", "system"])
    elif cmd_id == "dismiss_notifs":
        _spawn_detached(["omarchy-shell", "notifications", "dismissAll"])
    elif cmd_id == "win_maximize":
        _hypr_dispatch("fullscreen", "1")
    elif cmd_id == "win_fullscreen":
        _hypr_dispatch("fullscreen", "0")
    elif cmd_id == "win_minimize":
        # Floating workspaces use Omarchy's dock minimizer; tiled workspaces stash to special:scratchpad.
        ws_id = None
        try:
            aw = json.loads(subprocess.run(["hyprctl", "activeworkspace", "-j"], env=env, capture_output=True, text=True, timeout=1.5).stdout or "{}")
            ws_id = aw.get("id")
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        layout = ""
        if ws_id is not None:
            try:
                layout = subprocess.run(["omarchy-hyprland-workspace-layout-current", str(ws_id)], env=env, capture_output=True, text=True, timeout=1.5).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                pass
        if layout == "floating":
            _spawn_detached(["omarchy-hyprland-window-minimize"])
        else:
            _hypr_dispatch("movetoworkspacesilent", "special:scratchpad")
    elif cmd_id == "win_float":
        _hypr_dispatch("togglefloating")
    elif cmd_id == "win_split":
        _hypr_dispatch("togglesplit")
    elif cmd_id == "win_pop":
        _spawn_detached(["omarchy-hyprland-window-pop"])
    elif cmd_id == "win_close":
        _hypr_dispatch("killactive")
    elif cmd_id == "scratchpad":
        _hypr_dispatch("togglespecialworkspace", "scratchpad")
    elif cmd_id == "ws_prev":
        _hypr_dispatch("workspace", "m-1")
    elif cmd_id == "ws_next":
        _hypr_dispatch("workspace", "m+1")
    elif cmd_id in ("ws_1", "ws_2", "ws_3", "ws_4", "ws_5"):
        slot = int(cmd_id.split("_")[1])
        base = 1
        try:
            aw = json.loads(subprocess.run(["hyprctl", "activeworkspace", "-j"], env=env, capture_output=True, text=True, timeout=1.5).stdout or "{}")
            cur_id = int(aw.get("id") or 1)
            if cur_id >= 1:
                base = ((cur_id - 1) // 10) * 10 + 1
        except (OSError, ValueError, TypeError, subprocess.SubprocessError):
            pass
        _hypr_dispatch("workspace", str(base + slot - 1))
    else:
        raise ValueError("Unsupported Omarchy command.")
    return {"ok": True, "action": "omarchy", "cmd": cmd_id}

last_activity = 0.0

def handle(req):
    global sock, last_activity
    act = req["action"]
    now_t = time.monotonic()
    if act in ("click", "dblclick", "key", "type", "omarchy") and (req.get("wake") or now_t - last_activity > 8.0):
        wake_dpms()
    last_activity = now_t
    if act == "omarchy":
        return run_omarchy(req["cmd"])
    if act == "open_url":
        port = int(req["port"])
        wake_dpms()
        _spawn_detached(["omarchy-launch-browser", f"http://127.0.0.1:{port}/"])
        return {"ok": True, "action": "open_url", "port": port}
    if act == "wake":
        wake_dpms()
        time.sleep(0.05)
        s = ensure_vptr()
        s.sendall(wl_msg(5, 1, struct.pack("<IIIII", now_ms(), 5000, 5000, 10000, 10000)) + wl_msg(5, 4))
        sync_vptr(s)
        return {"ok": True, "action": "wake"}
    if act in ("move", "click", "dblclick", "drag", "scroll"):
        x = max(0, min(10000, int(round(req["x"] * 10000))))
        y = max(0, min(10000, int(round(req["y"] * 10000))))
        s = ensure_vptr()
        s.sendall(wl_msg(5, 1, struct.pack("<IIIII", now_ms(), x, y, 10000, 10000)) + wl_msg(5, 4))
        if act == "move":
            sync_vptr(s)
            return {"ok": True, "action": "move"}
        sync_vptr(s)
        if act in ("click", "dblclick"):
            btn = int(req["button_code"])
            count = 2 if act == "dblclick" else 1
            for i in range(count):
                s.sendall(wl_msg(5, 2, struct.pack("<III", now_ms(), btn, 1)) + wl_msg(5, 4))
                sync_vptr(s)
                time.sleep(0.02)
                s.sendall(wl_msg(5, 2, struct.pack("<III", now_ms(), btn, 0)) + wl_msg(5, 4))
                sync_vptr(s)
                if i + 1 < count:
                    time.sleep(0.05)
        elif act == "drag":
            x2 = max(0, min(10000, int(round(req["x2"] * 10000))))
            y2 = max(0, min(10000, int(round(req["y2"] * 10000))))
            btn = int(req["button_code"])
            s.sendall(wl_msg(5, 2, struct.pack("<III", now_ms(), btn, 1)) + wl_msg(5, 4))
            sync_vptr(s)
            for step in range(1, 6):
                ix = int(round(x + (x2 - x) * step / 5))
                iy = int(round(y + (y2 - y) * step / 5))
                s.sendall(wl_msg(5, 1, struct.pack("<IIIII", now_ms(), ix, iy, 10000, 10000)) + wl_msg(5, 4))
                sync_vptr(s)
                time.sleep(0.01)
            s.sendall(wl_msg(5, 2, struct.pack("<III", now_ms(), btn, 0)) + wl_msg(5, 4))
            sync_vptr(s)
        elif act == "scroll":
            dy = float(req.get("dy") or 0.0)
            dx = float(req.get("dx") or 0.0)
            pkt = wl_msg(5, 5, struct.pack("<I", 0))
            if dy:
                disc = 1 if dy > 0 else -1
                steps = max(1, min(10, int(round(abs(dy)))))
                pkt += wl_msg(5, 7, struct.pack("<IIii", now_ms(), 0, wl_fixed(dy * 15.0), disc * steps))
            if dx:
                disc = 1 if dx > 0 else -1
                steps = max(1, min(10, int(round(abs(dx)))))
                pkt += wl_msg(5, 7, struct.pack("<IIii", now_ms(), 1, wl_fixed(dx * 15.0), disc * steps))
            pkt += wl_msg(5, 4)
            s.sendall(pkt)
            sync_vptr(s)
        return {"ok": True, "action": act}
    if act == "type":
        res = subprocess.run(["wtype", "-"], input=req["text"], text=True, env=env, capture_output=True, timeout=4)
        if res.returncode != 0:
            raise RuntimeError((res.stderr or f"wtype exited {res.returncode}").strip()[:200])
        return {"ok": True, "action": "type"}
    if act == "key":
        cmd = ["wtype"]
        mods = req.get("mods") or []
        for m in mods:
            cmd += ["-M", m]
        cmd += ["-k", req["key"]]
        for m in reversed(mods):
            cmd += ["-m", m]
        res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=4)
        if res.returncode != 0:
            raise RuntimeError((res.stderr or f"wtype exited {res.returncode}").strip()[:200])
        return {"ok": True, "action": "key"}
    return {"error": "Unsupported input action."}

ensure_vptr()
print(json.dumps({"ready": True}), flush=True)
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        out = handle(json.loads(line))
    except OSError as exc:
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
            sock = None
        out = {"error": str(exc)[:240]}
    except Exception as exc:
        out = {"error": str(exc)[:240]}
    print(json.dumps(out), flush=True)
""".strip()


def _check_host(host, hosts):
    name = fleet.check_name(host, "host")
    if name not in hosts:
        raise ValueError("Unknown host.")
    return name


def _ssh_argv(host, remote_cmd):
    """Build argv for a streaming/persistent SSH process reusing fleet's ControlMaster (or local bash if on host)."""
    name = fleet.check_name(host, "host")
    if name == socket.gethostname().split(".")[0].lower():
        return ["bash", "-c", remote_cmd]
    fleet.CONTROL.mkdir(mode=0o700, exist_ok=True)
    return [
        "ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "-o", "ControlMaster=auto",
        "-o", f"ControlPath={fleet.CONTROL}/%C", "-o", "ControlPersist=300",
        name, remote_cmd,
    ]


def invalidate_screen_cache(host):
    with _screen_lock:
        _screen_cache.pop(host, None)


def capture_screen(host, hosts):
    """Capture a one-shot JPEG screenshot of the host's Wayland desktop over SSH (read-only, 0.25 s cache)."""
    name = _check_host(host, hosts)
    now = time.monotonic()
    with _screen_lock:
        hit = _screen_cache.get(name)
        if hit and now - hit[0] < SCREEN_CACHE_TTL_S:
            return hit[1]
    raw_out = fleet.ssh(name, "python3 -", stdin=SCREEN_PROBE, timeout=10)
    try:
        reply = json.loads(raw_out)
    except ValueError as exc:
        raise ValueError("Invalid desktop screenshot reply.") from exc
    if "error" in reply:
        raise ValueError(str(reply["error"]))
    b64 = reply.get("b64")
    if not isinstance(b64, str) or not b64:
        raise ValueError("Empty desktop screenshot.")
    data = base64.b64decode(b64)
    if len(data) > SCREEN_MAX_BYTES:
        raise ValueError("Screenshot exceeds size limit.")
    with _screen_lock:
        _screen_cache[name] = (time.monotonic(), data)
    return data


def _read_exact(stream, n):
    chunks = bytearray()
    while len(chunks) < n:
        part = stream.read(n - len(chunks))
        if not part:
            return None
        chunks.extend(part)
    return bytes(chunks)


def _client_closed(conn):
    try:
        peek = conn.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT)
        return peek == b""
    except BlockingIOError:
        return False
    except OSError:
        return True


def serve_mjpeg(handler, host, hosts, fps=24, quality=65):
    """Stream live Wayland desktop frames as HTTP `multipart/x-mixed-replace` over one persistent SSH connection."""
    name = _check_host(host, hosts)
    fps = max(1, min(30, int(fps)))
    quality = max(35, min(85, int(quality)))
    b64_script = base64.b64encode(STREAM_RUNNER.encode("utf-8")).decode("ascii")
    remote_cmd = f"python3 -c 'import base64,sys; src=base64.b64decode(sys.argv.pop(1)); exec(src)' {b64_script} {fps} {quality}"
    proc = subprocess.Popen(
        _ssh_argv(name, remote_cmd),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0,
    )
    boundary = b"benchframe"
    handler.send_response(200)
    handler.send_header("Content-Type", f"multipart/x-mixed-replace; boundary={boundary.decode()}")
    handler.send_header("Cache-Control", "no-store, no-cache")
    handler.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("X-Accel-Buffering", "no")
    handler.end_headers()

    conn = handler.connection
    try:
        while True:
            rlist = [proc.stdout]
            if conn is not None:
                rlist.append(conn)
            ready, _, _ = select.select(rlist, [], [], 1.0)
            if conn is not None and conn in ready and _client_closed(conn):
                break
            if proc.stdout not in ready:
                if proc.poll() is not None:
                    break
                continue
            hdr = _read_exact(proc.stdout, 4)
            if not hdr:
                break
            (length,) = struct.unpack(">I", hdr)
            if not 0 < length <= SCREEN_MAX_BYTES:
                break
            jpg = _read_exact(proc.stdout, length)
            if not jpg:
                break
            frame = (
                b"--" + boundary + b"\r\n"
                b"Content-Type: image/jpeg\r\n"
                + f"Content-Length: {len(jpg)}\r\n\r\n".encode("ascii")
                + jpg + b"\r\n"
            )
            handler.wfile.write(frame)
            handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, OSError):
        pass
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            if proc.stdout:
                proc.stdout.close()
        except Exception:
            pass


def _unit_float(val, label):
    if not isinstance(val, (int, float)) or isinstance(val, bool):
        raise ValueError(f"Invalid {label} coordinate.")
    f = float(val)
    if not (-0.01 <= f <= 1.01):
        raise ValueError(f"{label} coordinate out of range.")
    return max(0.0, min(1.0, f))


def validate_input_payload(payload):
    """Validate and normalize an interactive desktop input payload (strict allowlists)."""
    if not isinstance(payload, dict):
        raise ValueError("Input payload must be a JSON object.")
    action = str(payload.get("action") or "").strip().lower()
    if action not in ALLOWED_ACTIONS:
        raise ValueError("Unsupported desktop input action.")
    if action == "wake":
        return {"action": "wake"}
    wake_flag = bool(payload.get("wake"))
    if action == "omarchy":
        cmd_id = str(payload.get("cmd") or "").strip().lower()
        if cmd_id not in ALLOWED_OMARCHY_CMDS:
            raise ValueError("Unsupported Omarchy command.")
        out = {"action": "omarchy", "cmd": cmd_id}
        if wake_flag:
            out["wake"] = True
        return out
    if action == "open_url":
        port = payload.get("port")
        if not isinstance(port, int) or isinstance(port, bool) or port not in ALLOWED_WEB_PORTS:
            raise ValueError("Port is not an allowlisted local tool Web UI port.")
        return {"action": "open_url", "port": port}
    if action in ("move", "click", "dblclick", "drag", "scroll"):
        out = {
            "action": action,
            "x": _unit_float(payload.get("x"), "x"),
            "y": _unit_float(payload.get("y"), "y"),
        }
        if wake_flag and action != "move":
            out["wake"] = True
        if action in ("click", "dblclick", "drag"):
            btn = str(payload.get("button") or "left").lower()
            if btn not in ALLOWED_BUTTONS:
                raise ValueError("Invalid mouse button.")
            out["button_code"] = ALLOWED_BUTTONS[btn]
        if action == "drag":
            out["x2"] = _unit_float(payload.get("x2"), "x2")
            out["y2"] = _unit_float(payload.get("y2"), "y2")
        if action == "scroll":
            dx = payload.get("dx", 0.0)
            dy = payload.get("dy", 0.0)
            if not isinstance(dx, (int, float)) or isinstance(dx, bool) or not isinstance(dy, (int, float)) or isinstance(dy, bool):
                raise ValueError("Invalid scroll delta.")
            out["dx"] = max(-20.0, min(20.0, float(dx)))
            out["dy"] = max(-20.0, min(20.0, float(dy)))
        return out
    if action == "type":
        text = payload.get("text")
        if not isinstance(text, str) or not text or len(text) > 500 or "\x00" in text:
            raise ValueError("Text must be 1–500 characters with no NUL bytes.")
        out = {"action": "type", "text": text}
        if wake_flag:
            out["wake"] = True
        return out
    key = str(payload.get("key") or "")
    if not KEY_NAME_RE.fullmatch(key):
        raise ValueError("Invalid key name.")
    raw_mods = payload.get("mods") or []
    if not isinstance(raw_mods, list) or len(raw_mods) > 4:
        raise ValueError("Invalid modifier list.")
    mods = []
    for m in raw_mods:
        ms = str(m).lower()
        if ms not in ALLOWED_MODS:
            raise ValueError(f"Unsupported modifier '{ms}'.")
        if ms not in mods:
            mods.append(ms)
    out = {"action": "key", "key": key, "mods": mods}
    if wake_flag:
        out["wake"] = True
    return out


class _InputWorker:
    """Persistent SSH process per host holding an open zwlr_virtual_pointer_v1 connection (~3-5 ms input RTT)."""

    def __init__(self, host):
        self.host = host
        self.lock = threading.Lock()
        self.proc = None
        self.last_used = 0.0

    def close(self):
        proc = self.proc
        self.proc = None
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:
            pass
        try:
            proc.terminate()
            proc.wait(timeout=1.5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def _start(self):
        self.close()
        b64_script = base64.b64encode(INPUT_DAEMON.encode("utf-8")).decode("ascii")
        remote_cmd = f"python3 -u -c 'import base64,sys; exec(base64.b64decode(sys.argv[1]))' {b64_script}"
        proc = subprocess.Popen(
            _ssh_argv(self.host, remote_cmd),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        r, _, _ = select.select([proc.stdout], [], [], 5.0)
        line = proc.stdout.readline() if r else ""
        if not line:
            err = ""
            try:
                proc.terminate()
                err = (proc.stderr.read() or "").strip()[:200]
            except Exception:
                pass
            raise OSError(err or f"{self.host}: desktop input daemon failed to start")
        try:
            hello = json.loads(line)
        except ValueError as exc:
            proc.terminate()
            raise OSError("Invalid input daemon handshake.") from exc
        if "error" in hello:
            proc.terminate()
            raise ValueError(str(hello["error"]))
        self.proc = proc
        self.last_used = time.monotonic()

    def send(self, req):
        with self.lock:
            for attempt in range(2):
                if self.proc is None or self.proc.poll() is not None:
                    self._start()
                try:
                    self.proc.stdin.write(json.dumps(req, separators=(",", ":")) + "\n")
                    self.proc.stdin.flush()
                    r, _, _ = select.select([self.proc.stdout], [], [], 4.0)
                    if not r:
                        raise TimeoutError("Desktop input timed out.")
                    line = self.proc.stdout.readline()
                    if not line:
                        raise BrokenPipeError("Desktop input daemon closed.")
                    self.last_used = time.monotonic()
                    reply = json.loads(line)
                    if "error" in reply:
                        raise ValueError(str(reply["error"]))
                    return reply
                except (BrokenPipeError, OSError, TimeoutError):
                    self.close()
                    if attempt == 1:
                        raise


def _reap_idle_workers():
    while True:
        time.sleep(15)
        now = time.monotonic()
        with _workers_lock:
            workers = list(_input_workers.values())
        for w in workers:
            if w.proc is not None and now - w.last_used > INPUT_IDLE_REAP_S:
                if w.lock.acquire(blocking=False):
                    try:
                        if w.proc is not None and now - w.last_used > INPUT_IDLE_REAP_S:
                            w.close()
                    finally:
                        w.lock.release()


threading.Thread(target=_reap_idle_workers, daemon=True, name="desktop-input-reaper").start()


def _worker_for(host):
    with _workers_lock:
        w = _input_workers.get(host)
        if w is None:
            w = _InputWorker(host)
            _input_workers[host] = w
        return w


def send_input(host, hosts, payload):
    """Send one validated Wayland pointer/keyboard/wake action to a host over the persistent SSH worker."""
    name = _check_host(host, hosts)
    clean = validate_input_payload(payload)
    _worker_for(name).send(clean)
    invalidate_screen_cache(name)
    return {"ok": True, "host": name, "action": clean["action"]}


def resolve_vnc_target(host, hosts):
    """Resolve an SSH host alias to its configured HostName via `ssh -G` (never passed to a shell or returned via HTTP)."""
    name = _check_host(host, hosts)
    res = subprocess.run(["ssh", "-G", name], capture_output=True, text=True, timeout=4)
    if res.returncode != 0:
        raise ValueError(f"Could not resolve SSH target for {name}.")
    target = None
    for line in res.stdout.splitlines():
        if line.startswith("hostname "):
            target = line.split(" ", 1)[1].strip()
            break
    if not target or not HOST_ADDR_RE.fullmatch(target):
        raise ValueError(f"Invalid SSH HostName for {name}.")
    return target


def open_screen_sharing(host, hosts):
    """Launch macOS Screen Sharing connected to the host's wayshare server (port 5900). Never exposes internal IPs."""
    name = _check_host(host, hosts)
    if sys.platform != "darwin":
        raise ValueError("Interactive Screen Sharing launcher is only supported on macOS.")
    target = resolve_vnc_target(name, hosts)
    subprocess.Popen(
        ["open", f"vnc://{target}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return {
        "ok": True,
        "host": name,
        "message": f"Opened macOS Screen Sharing for {name}.",
    }
