"""Shared sandbox helpers for the browser one-shot scorers (evaluator-only; an identical copy sits in each
benchmark's evaluator folder so every folder is self-contained).

Pattern copied from benchmarks/godot-golf/evaluator/score.py (2026-11-25):
- candidate commands run inside the sandbox image via podman: --network=none, the workspace copy is the only
  writable mount, each hidden input is copied ALONE into a read-only /inputs folder, outputs are written inside
  the workspace copy;
- --unsafe-local runs candidate code directly on this machine and exists only for the mock self-tests;
- if podman is missing the scorer fails closed (score 0 and a clear message), it never falls back.
"""
import base64
import html
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import signal
import threading
import time
import uuid

OUTPUT_CAP = 16 * 1024 * 1024      # bytes kept per output stream; a run that prints more is killed
DISK_BUDGET = 8 * 1024 ** 3         # bytes a run may leave in the workspace copy (/tmp is RAM-backed on the strix boxes)
DISK_ENTRIES = 200_000              # files and folders a run may leave there
FSIZE_LIMIT = "--ulimit=fsize=4294967296:4294967296"  # inside the container: no single file over 4 GiB


def _tree_usage(root, max_entries=DISK_ENTRIES):
    """(allocated bytes, entries, error) under root, without following links; stops counting past max_entries.
    Fails closed: a folder it cannot list (e.g. chmod 000 by the candidate) or a file it cannot stat is reported
    as an error, which the caller treats as over budget. Only a file deleted mid-walk is ignored."""
    total = entries = 0
    errors = []
    for dirpath, dirnames, filenames in os.walk(root, onerror=errors.append):
        if errors:
            return total, entries, f"cannot read {errors[0].filename}"
        for n in dirnames + filenames:
            entries += 1
            try:
                total += os.lstat(os.path.join(dirpath, n)).st_blocks * 512
            except FileNotFoundError:
                pass
            except OSError as error:
                return total, entries, f"cannot stat {error.filename}"
            if entries > max_entries:
                return total, entries, None
    return total, entries, (f"cannot read {errors[0].filename}" if errors else None)


def run_capped(cmd, cwd=None, timeout=None, text=False, env=None, cap=OUTPUT_CAP, watch=None):
    """subprocess.run(capture_output=True) with limits for untrusted runs: each stream keeps at most `cap` bytes and
    the run is killed once it prints more; with `watch` (the writable workspace copy) the run is also killed when that
    folder passes DISK_BUDGET bytes or DISK_ENTRIES entries. The whole process group is killed (a named container is
    then removed by the caller's cleanup). Raises subprocess.TimeoutExpired like subprocess.run."""
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, start_new_session=True)
    reason = []

    def kill():
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass

    def pump(stream, buf):
        while True:
            chunk = stream.read(65536)
            if not chunk:
                return
            room = cap - len(buf)
            buf += chunk[:max(room, 0)]
            if len(chunk) > room and not reason:
                reason.append(f"output over {cap} bytes")
                kill()

    bufs = (bytearray(), bytearray())
    pumps = [threading.Thread(target=pump, args=(s, b), daemon=True) for s, b in zip((proc.stdout, proc.stderr), bufs)]
    for t in pumps:
        t.start()
    deadline = time.monotonic() + timeout if timeout else None
    try:
        while True:
            try:
                proc.wait(timeout=1.0)
                break
            except subprocess.TimeoutExpired:
                pass
            if deadline and time.monotonic() > deadline:
                kill()
                proc.wait()
                raise subprocess.TimeoutExpired(cmd, timeout)
            if watch is not None and not reason:
                used, entries, problem = _tree_usage(watch)
                if problem or used > DISK_BUDGET or entries > DISK_ENTRIES:
                    reason.append(f"workspace over budget ({used} bytes, {entries} entries{', ' + problem if problem else ''})")
                    kill()
    finally:
        for t in pumps:
            t.join(timeout=5)
    out, err, code = bytes(bufs[0]), bytes(bufs[1]), proc.returncode
    if reason:
        err += f"\n[killed by the scorer: {reason[0]}]\n".encode()
        code = 125
    if text:
        out, err = out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
    return subprocess.CompletedProcess(cmd, code, out, err)

SANDBOX = {"image": None, "local": False, "chromium": None}
MAX_OUTPUT_BYTES = 64 * 1024 * 1024
LOCAL_CHROMES = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "chromium", "google-chrome"]


def add_args(ap):
    ap.add_argument("--image", default="localhost/bench-sandbox:2026-11-25")
    ap.add_argument("--unsafe-local", action="store_true", help="run candidate code on this machine (mock self-tests only)")
    ap.add_argument("--chromium", help="browser binary for the browser-parity check (default: chromium in the image)")


def configure(a):
    SANDBOX.update(image=a.image, local=a.unsafe_local, chromium=a.chromium)


def preflight(benchmark, out_path):
    """Fail closed: without podman or the sandbox image (and without --unsafe-local), write a zero score and exit 3."""
    if SANDBOX["local"]:
        return True
    problem = None
    if not shutil.which("podman"):
        problem = "podman not found"
    else:
        try:
            p = subprocess.run(["podman", "image", "exists", SANDBOX["image"]], capture_output=True, timeout=60)
            if p.returncode != 0:
                problem = f"sandbox image {SANDBOX['image']} not present"
        except (OSError, subprocess.TimeoutExpired) as error:
            problem = f"podman unusable ({error})"
    if not problem:
        return True
    report = {"benchmark": benchmark, "error": f"{problem}: refusing to run candidate code outside the sandbox "
              "image; score on an x86_64 host with the bench-sandbox image",
              "scripted_total_of_70": 0, "points": {}}
    text = json.dumps(report, indent=2)
    if out_path:
        Path(out_path).write_text(text + "\n")
    print(text)
    sys.exit(3)


def _skip_special(base_ignore):
    """copytree ignore: the usual patterns plus anything that is not a regular file, directory or symlink (FIFOs,
    sockets, devices), which a candidate could leave to crash or hang the copy. Symlinks are copied as links and
    removed by sanitize()/refused by safe_read."""
    def ignore(dirpath, names):
        skip = set(base_ignore(dirpath, names)) if base_ignore else set()
        for n in names:
            try:
                st = os.lstat(os.path.join(dirpath, n))
            except OSError:
                skip.add(n)
                continue
            if not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode) or stat.S_ISLNK(st.st_mode)):
                skip.add(n)
        return skip
    return ignore

def sanitize(ws):
    """After a candidate command has exited: remove anything in the workspace copy that is not a regular file or
    directory (symlinks, FIFOs, sockets, devices) and any file over MAX_OUTPUT_BYTES, without following links. Every
    later host-side read in a scorer then sees only ordinary files inside the copy, so a candidate cannot point the
    scorer at host files or hang it on a pipe. Returns the removed paths (reported, not silently dropped)."""
    removed = []
    for root, dirs, files in os.walk(ws, followlinks=False):
        for name in dirs + files:
            path = os.path.join(root, name)
            try:
                st = os.lstat(path)
            except OSError:
                continue
            bad = not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode)) or (stat.S_ISREG(st.st_mode) and st.st_size > MAX_OUTPUT_BYTES)
            if bad:
                try:
                    os.unlink(path) if not stat.S_ISDIR(st.st_mode) else shutil.rmtree(path)
                    removed.append(os.path.relpath(path, ws))
                except OSError:
                    pass
        dirs[:] = [d for d in dirs if os.path.isdir(os.path.join(root, d)) and not os.path.islink(os.path.join(root, d))]
    return removed


def copy_workspace(src, tmp):
    """Copy the candidate workspace (no FIFOs, sockets or devices) and clean the copy before anything reads it."""
    ws = Path(tmp) / "ws"
    shutil.copytree(src, ws, symlinks=True, ignore=_skip_special(shutil.ignore_patterns(".git", "node_modules", ".bench-out")))
    sanitize(ws)
    return ws


def _container(name, ws, indir, rw=True):
    return ["podman", "run", "--rm", "--name", name, "--network=none", "--userns=keep-id", "--memory=8g", "--cpus=4",
            "--pids-limit=512", "--cap-drop=ALL", "--security-opt=no-new-privileges", FSIZE_LIMIT,
            "-v", f"{ws}:/work:{'rw' if rw else 'ro'}", "-v", f"{indir}:/inputs:ro", "-w", "/work", SANDBOX["image"]]


def _cleanup(name):
    """Kill and remove a named container: a timeout kills only the podman client, not the container."""
    for verb in (["kill", name], ["rm", "-f", name]):
        try:
            subprocess.run(["podman", *verb], capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            pass


def run(ws, args, timeout, inp=None):
    """Run bench/run.sh in the sandbox. inp: one hidden input file, copied alone into a read-only folder.
    Paths in args are rewritten: the input becomes /inputs/<name>, outputs live inside the workspace copy."""
    name = f"bench-score-{uuid.uuid4().hex[:12]}"
    with tempfile.TemporaryDirectory(prefix="bench-in-") as indir:
        if inp is not None:
            shutil.copy(inp, Path(indir) / Path(inp).name)
        if SANDBOX["local"]:
            cmd = ["bash", "bench/run.sh", *[str(Path(indir) / Path(x).name) if inp and x == str(inp) else x for x in args]]
        else:
            cargs = ["/inputs/" + Path(x).name if inp and x == str(inp) else x.replace(str(ws), "/work") for x in args]
            cmd = _container(name, ws, indir) + ["bash", "bench/run.sh", *cargs]
        try:
            p = run_capped(cmd, cwd=ws, timeout=timeout, text=True, watch=ws)
            return p.returncode, (p.stdout + p.stderr)[-4000:]
        except subprocess.TimeoutExpired:
            return 124, f"timeout after {timeout}s"
        except OSError as error:  # no podman: refuse rather than fall back to unsandboxed
            return 127, f"cannot start the sandbox ({error}); score on an x86_64 host with the bench-sandbox image"
        finally:
            if not SANDBOX["local"]:
                _cleanup(name)
            sanitize(ws)  # after the container is gone: only regular files remain for host-side reads


def safe_read(ws, path, binary=False):
    """Read a candidate output only if it is a regular file inside ws reached without any symlink."""
    root = Path(ws).resolve()
    rel = Path(path).resolve(strict=False).relative_to(root) if Path(path).is_absolute() else Path(path)
    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise OSError(f"refusing symlink in candidate output path: {cur}")
    if not stat.S_ISREG(os.lstat(cur).st_mode):  # before open: a FIFO or device would block or misbehave
        raise OSError(f"not a regular file: {cur}")
    fd = os.open(cur, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_OUTPUT_BYTES:
            raise OSError(f"not a regular file under {MAX_OUTPUT_BYTES} bytes: {cur}")
        chunks, left = [], st.st_size
        while left > 0:
            b = os.read(fd, min(left, 1 << 20))
            if not b:
                break
            chunks.append(b)
            left -= len(b)
        data = b"".join(chunks)
    finally:
        os.close(fd)
    return data if binary else data.decode("utf-8", "replace")


def read_json(ws, path):
    try:
        return json.loads(safe_read(ws, path)), None
    except (OSError, ValueError) as e:
        return None, str(e)[:200]


def browser(ws, request, size, timeout=90):
    """Open dist/index.html#bench=<base64url(request JSON)> headless at size (w, h) and return the JSON the page
    writes into <pre id="bench-result">, or (None, reason). Runs inside the image unless --unsafe-local."""
    try:
        safe_read(ws, Path(ws) / "dist" / "index.html", binary=True)
    except (OSError, ValueError) as e:
        return None, f"dist/index.html unreadable: {e}"
    frag = base64.urlsafe_b64encode(json.dumps(request, separators=(",", ":")).encode()).decode().rstrip("=")
    flags = ["--headless=new", "--no-sandbox", "--disable-gpu", "--no-first-run", "--disable-extensions",
             f"--window-size={size[0]},{size[1]}", "--virtual-time-budget=30000", "--dump-dom"]
    name = f"bench-browser-{uuid.uuid4().hex[:12]}"
    with tempfile.TemporaryDirectory(prefix="bench-br-") as indir:
        if SANDBOX["local"]:
            exe = SANDBOX["chromium"] or next((c for c in LOCAL_CHROMES if shutil.which(c) or Path(c).exists()), None)
            if not exe:
                return None, "no local Chromium found"
            prof = Path(indir) / "profile"
            cmd = [exe, *flags, f"--user-data-dir={prof}", f"file://{Path(ws).resolve()}/dist/index.html#bench={frag}"]
        else:
            cmd = _container(name, ws, indir, rw=False) + [SANDBOX["chromium"] or "chromium", *flags,
                                                     "--user-data-dir=/tmp/profile", f"file:///work/dist/index.html#bench={frag}"]
        try:
            p = run_capped(cmd, timeout=timeout, text=True)
        except (subprocess.TimeoutExpired, OSError) as e:
            return None, f"browser failed: {e}"
        finally:
            if not SANDBOX["local"]:
                _cleanup(name)
    m = re.search(r'<pre[^>]*id="bench-result"[^>]*>(.*?)</pre>', p.stdout, re.S)
    if not m:
        return None, "no <pre id=\"bench-result\"> in the dumped DOM"
    try:
        return json.loads(html.unescape(m.group(1))), None
    except ValueError as e:
        return None, f"bench-result is not JSON: {e}"


def claims(ws):
    """The candidate's own bench/results.json, read from the workspace copy without following symlinks."""
    data, err = read_json(ws, Path(ws) / "bench" / "results.json")
    try:
        return {c.get("id"): c.get("status") for c in data.get("checks", [])}
    except AttributeError:
        return {"_error": f"bench/results.json missing or invalid ({err})"}


def finish(report, out_path):
    text = json.dumps(report, indent=2)
    if out_path:
        Path(out_path).write_text(text + "\n")
    print(text)
