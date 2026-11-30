"""Shared sandbox helpers for the media benchmarks' hidden scorers (evaluator-only; identical copy in each evaluator).

Follows benchmarks/godot-golf/evaluator/score.py: candidate commands run inside the sandbox image with podman
(--network=none, the workspace copy is the only writable mount, hidden inputs are copied alone into a read-only
/inputs folder, outputs are written inside the workspace copy). Analysis tools (ffmpeg, ffprobe, the candidate's
exported binaries) also run in the image, with the workspace mounted read-only. --unsafe-local runs everything on
this machine and exists only for mock self-tests. If podman is missing the scorer fails closed: run() returns 127
and the caller scores 0 for that step; nothing falls back to the host.
"""
import json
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

SANDBOX = {"image": None, "local": False}
MAX_OUTPUT_BYTES = 256 * 1024 * 1024
PODMAN_BASE = ["--network=none", "--userns=keep-id", "--memory=8g", "--cpus=4", "--pids-limit=512",
               "--cap-drop=ALL", "--security-opt=no-new-privileges", FSIZE_LIMIT]


def add_args(ap):
    ap.add_argument("workspace")
    ap.add_argument("--out")
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--image", default="localhost/bench-sandbox:2026-11-25")
    ap.add_argument("--unsafe-local", action="store_true", help="run candidate code on this machine (mock self-tests only)")


def configure(a):
    SANDBOX.update(image=a.image, local=a.unsafe_local)
    if not a.unsafe_local and shutil.which("podman") is None:
        return "podman not found: refusing to run candidate code outside the sandbox (score 0)"
    return None


def copy_workspace(src, tmp):
    ws = Path(tmp) / "ws"
    shutil.copytree(src, ws, symlinks=True, ignore=shutil.ignore_patterns(".git", ".godot", "node_modules", ".bench-out"))
    return ws


def check_path(ws, path):
    """Return a resolved path inside ws reached without symlinks, or raise OSError."""
    root = Path(ws).resolve()
    p = Path(path)
    rel = p.resolve(strict=False).relative_to(root) if p.is_absolute() else p
    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise OSError(f"refusing symlink in candidate output path: {cur}")
    return cur


def safe_read(ws, path, binary=False):
    cur = check_path(ws, path)
    if not stat.S_ISREG(os.lstat(cur).st_mode):  # before open: a FIFO or device would block or misbehave
        raise OSError(f"not a regular file: {cur}")
    fd = os.open(cur, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_OUTPUT_BYTES:
            raise OSError(f"not a regular file under {MAX_OUTPUT_BYTES} bytes: {cur}")
        chunks, left = [], st.st_size
        while left > 0:
            b = os.read(fd, min(left, 1 << 24))
            if not b:
                break
            chunks.append(b)
            left -= len(b)
        data = b"".join(chunks)
    finally:
        os.close(fd)
    return data if binary else data.decode("utf-8", "replace")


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


def safe_json(ws, path):
    try:
        return json.loads(safe_read(ws, path))
    except (OSError, ValueError):
        return None


def _stage_inputs(indir, inputs):
    for src in inputs or []:
        src = Path(src)
        (shutil.copytree if src.is_dir() else shutil.copy)(src, Path(indir) / src.name)


def _map_args(args, ws, inputs, indir):
    names = {str(Path(x)): Path(x).name for x in inputs or []}
    out = []
    for x in args:
        x = str(x)
        if x in names:
            out.append(str(Path(indir) / names[x]) if SANDBOX["local"] else "/inputs/" + names[x])
        else:
            out.append(x if SANDBOX["local"] else x.replace(str(ws), "/work"))
    return out


def _podman_cmd(name, ws, indir, ws_mode, argv, extra=()):
    return ["podman", "run", "--rm", "--name", name, *PODMAN_BASE, *extra,
            "-v", f"{ws}:/work:{ws_mode}", "-v", f"{indir}:/inputs:ro", "-w", "/work", SANDBOX["image"], *argv]


def _cleanup(name):
    for verb in (["kill", name], ["rm", "-f", name]):
        try:
            subprocess.run(["podman", *verb], capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            pass


def run(ws, args, timeout, inputs=None, raw=False):
    """Run `bash bench/run.sh ARGS` for the candidate (raw=True: run ARGS itself, e.g. an exported binary, with the
    workspace writable). Returns (exit code, tail of output)."""
    with tempfile.TemporaryDirectory(prefix="bench-in-") as indir:
        _stage_inputs(indir, inputs)
        cargs = _map_args(args, ws, inputs, indir)
        name = f"bench-score-{uuid.uuid4().hex[:12]}"
        argv = cargs if raw else ["bash", "bench/run.sh", *cargs]
        cmd = argv if SANDBOX["local"] else _podman_cmd(name, ws, indir, "rw", argv)
        try:
            p = run_capped(cmd, cwd=ws, timeout=timeout, watch=ws)
            return p.returncode, (p.stdout + p.stderr)[-4000:].decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            return 124, f"timeout after {timeout}s"
        except OSError as error:
            return 127, f"cannot start the sandbox ({error}); score on an x86_64 host with the bench-sandbox image"
        finally:
            if not SANDBOX["local"]:
                _cleanup(name)
            sanitize(ws)  # after the container is gone: only regular files remain for host-side reads


class Background:
    """bench/run.sh started in the background (for interruption tests). kill_pid() signals a process inside it."""

    def __init__(self, ws, args, inputs=None):
        self.ws = ws
        self.indir = tempfile.mkdtemp(prefix="bench-in-")
        _stage_inputs(self.indir, inputs)
        cargs = _map_args(args, ws, inputs, self.indir)
        self.name = f"bench-score-{uuid.uuid4().hex[:12]}"
        cmd = ["bash", "bench/run.sh", *cargs] if SANDBOX["local"] else \
            _podman_cmd(self.name, ws, self.indir, "rw", ["bash", "bench/run.sh", *cargs])
        self.proc = subprocess.Popen(cmd, cwd=ws, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     start_new_session=True)

    def kill_pid(self, pid):
        pid = int(pid)
        if pid <= 1:
            return False
        if SANDBOX["local"]:
            try:
                os.kill(pid, 9)
                return True
            except OSError:
                return False
        p = subprocess.run(["podman", "exec", self.name, "kill", "-9", str(pid)], capture_output=True, timeout=30)
        return p.returncode == 0

    def kill_all(self):
        if SANDBOX["local"]:
            try:
                os.killpg(self.proc.pid, 9)
            except OSError:
                pass
        else:
            _cleanup(self.name)
        try:
            self.proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            pass

    def wait(self, timeout):
        try:
            return self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.kill_all()
            return 124
        finally:
            if not SANDBOX["local"]:
                _cleanup(self.name)
            shutil.rmtree(self.indir, ignore_errors=True)
            sanitize(self.ws)


def tool(ws, argv, timeout=300, inputs=None):
    """Run an analysis tool (ffmpeg, ffprobe, an exported binary) with the workspace read-only.
    Paths under ws are rewritten to /work. Returns (code, stdout bytes, stderr text)."""
    with tempfile.TemporaryDirectory(prefix="bench-tool-") as indir:
        _stage_inputs(indir, inputs)
        cargs = _map_args(argv, ws, inputs, indir)
        name = f"bench-tool-{uuid.uuid4().hex[:12]}"
        cmd = cargs if SANDBOX["local"] else _podman_cmd(name, ws, indir, "ro", cargs)
        try:
            p = run_capped(cmd, timeout=timeout, cap=256 * 1024 * 1024)
            return p.returncode, p.stdout, p.stderr.decode("utf-8", "replace")[-4000:]
        except subprocess.TimeoutExpired:
            return 124, b"", "timeout"
        except OSError as error:
            return 127, b"", f"cannot start the sandbox ({error})"
        finally:
            if not SANDBOX["local"]:
                _cleanup(name)


def ffprobe(ws, path):
    code, out, _ = tool(ws, ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    try:
        return json.loads(out) if code == 0 else None
    except ValueError:
        return None


def claims(workspace):
    try:
        return {c.get("id"): c.get("status") for c in json.loads(safe_read(workspace, Path(workspace) / "bench" / "results.json")).get("checks", [])}
    except (OSError, ValueError, AttributeError):
        return {"_error": "bench/results.json missing or invalid"}


def finish(report, observed, workspace, out):
    cl = claims(workspace)
    report["self_report"] = cl
    report["unreproduced_claims"] = [k for k, v in observed.items() if cl.get(k) == "pass" and not v]
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if out:
        Path(out).write_text(text + "\n")
    print(text)
