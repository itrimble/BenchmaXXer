"""Shared sandbox runner for hidden scorers (evaluator-only; never copied into a candidate workspace).

Follows the pattern of benchmarks/godot-golf/evaluator/score.py run():
- candidate commands run inside the sandbox image with podman: --network=none, the workspace copy is the only
  writable mount, each hidden input is copied ALONE into a read-only /inputs folder, outputs are written inside the
  workspace copy (pass them as workspace-relative paths);
- no podman or no image -> fail closed: preflight() returns an error and the scorer reports 0 points;
- --unsafe-local runs bench/run.sh directly on this machine and exists only for mock self-tests;
- candidate outputs are read with safe_read(): regular files only, no symlinks, size-capped.

In args, the literal "{IN}" is replaced by the path of the single hidden input as the candidate sees it.
"""
import os
from pathlib import Path
import shutil
import stat
import subprocess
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

MAX_OUTPUT_BYTES = 64 * 1024 * 1024
DEFAULT_IMAGE = "localhost/bench-sandbox:2026-11-25"
SANDBOX = {"image": DEFAULT_IMAGE, "local": False}


def add_args(ap):
    ap.add_argument("--image", default=DEFAULT_IMAGE)
    ap.add_argument("--unsafe-local", action="store_true",
                    help="run candidate code directly on this machine (mock self-tests only)")


def configure(args):
    SANDBOX.update(image=args.image, local=args.unsafe_local)


def preflight():
    """Return None if candidate code can be run safely, else a message. Never falls back to running unsandboxed."""
    if SANDBOX["local"]:
        return None
    if shutil.which("podman") is None:
        return "podman not found: refusing to run candidate code outside the sandbox (score 0). " \
               "Score on an x86_64 host with the bench-sandbox image, or use --unsafe-local for mock self-tests only."
    try:
        p = subprocess.run(["podman", "image", "exists", SANDBOX["image"]], capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"podman unusable ({error}): refusing to score (score 0)"
    if p.returncode != 0:
        return f"sandbox image {SANDBOX['image']} not present: refusing to score (score 0)"
    return None


def fail_closed_report(benchmark, message, manual):
    return {"benchmark": benchmark, "error": message, "points": {}, "scripted_total": 0, "manual": manual,
            "note": "candidate code was not run; no points awarded"}


def run(ws, args, timeout, inp=None, memory="8g", cpus="4"):
    """Run `bash bench/run.sh *args` in the workspace copy ws. Returns (exit code, last 4000 chars of output)."""
    with tempfile.TemporaryDirectory(prefix="bench-in-") as indir:
        if inp is not None:
            shutil.copy(inp, Path(indir) / Path(inp).name)
        seen = str(Path(indir) / Path(inp).name) if SANDBOX["local"] and inp else ("/inputs/" + Path(inp).name if inp else "")
        cargs = [seen if a == "{IN}" else a for a in args]
        name = None
        if SANDBOX["local"]:
            cmd = ["bash", "bench/run.sh", *cargs]
        else:
            name = f"bench-score-{uuid.uuid4().hex[:12]}"
            cmd = ["podman", "run", "--rm", "--name", name, "--network=none", "--userns=keep-id", f"--memory={memory}",
                   f"--cpus={cpus}", "--pids-limit=512", "--cap-drop=ALL", "--security-opt=no-new-privileges", FSIZE_LIMIT,
                   "-v", f"{ws}:/work:rw", "-v", f"{indir}:/inputs:ro", "-w", "/work", SANDBOX["image"],
                   "bash", "bench/run.sh", *cargs]
        try:
            p = run_capped(cmd, cwd=ws, timeout=timeout, text=True, watch=ws)
            return p.returncode, (p.stdout + p.stderr)[-4000:]
        except subprocess.TimeoutExpired:
            return 124, f"timeout after {timeout}s"
        except OSError as error:
            return 127, f"cannot start the sandbox ({error})"
        finally:
            if name:
                for verb in (["kill", name], ["rm", "-f", name]):
                    try:
                        subprocess.run(["podman", *verb], capture_output=True, timeout=30)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
            sanitize(ws)  # after the container is gone: only regular files remain for host-side reads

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


def copy_workspace(src, dst):
    shutil.copytree(src, dst, symlinks=True, ignore=_skip_special(shutil.ignore_patterns(".git", ".godot", "node_modules")))
    sanitize(dst)


def check_regular(ws, path):
    """Raise OSError unless path is a regular file inside ws reached without any symlink (for files a host tool
    such as ffprobe will open)."""
    root = Path(ws).resolve()
    p = Path(path)
    rel = p.resolve(strict=False).relative_to(root) if p.is_absolute() else p
    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise OSError(f"refusing symlink in candidate path: {cur}")
    if not stat.S_ISREG(os.lstat(cur).st_mode):
        raise OSError(f"not a regular file: {cur}")
    return cur


def safe_read(ws, path, binary=False, limit=MAX_OUTPUT_BYTES):
    """Read a candidate output only if it is a regular file inside ws reached without any symlink."""
    root = Path(ws).resolve()
    p = Path(path)
    rel = p.resolve(strict=False).relative_to(root) if p.is_absolute() else p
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
        if not stat.S_ISREG(st.st_mode) or st.st_size > limit:
            raise OSError(f"not a regular file under {limit} bytes: {cur}")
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
