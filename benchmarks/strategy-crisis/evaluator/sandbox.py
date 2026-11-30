"""Sandboxed command runner shared by the story-track scorers (evaluator-only; identical copy in each evaluator).

Candidate code runs inside the sandbox image with podman: no network, the workspace copy is the only writable mount,
and each hidden input is copied alone into a read-only /inputs folder. Output paths are relative to the workspace
copy. If podman is missing the scorer fails closed (score 0, clear message); it never falls back to the host.
--unsafe-local runs candidate code directly on this machine and exists only for the mock self-tests.
"""
import json
import os
from pathlib import Path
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

DEFAULT_IMAGE = "localhost/bench-sandbox:2026-11-25"
COPY_IGNORE = shutil.ignore_patterns(".git", ".godot", "node_modules", ".bench-out")
MAX_FILE_BYTES = 64 * 1024 * 1024


def sanitize(ws):
    """After a candidate command has exited: remove anything in the workspace copy that is not a regular file or
    directory (symlinks, FIFOs, sockets, devices) and any file over MAX_FILE_BYTES, without following links. Every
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
            bad = not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode)) or (stat.S_ISREG(st.st_mode) and st.st_size > MAX_FILE_BYTES)
            if bad:
                try:
                    os.unlink(path) if not stat.S_ISDIR(st.st_mode) else shutil.rmtree(path)
                    removed.append(os.path.relpath(path, ws))
                except OSError:
                    pass
        dirs[:] = [d for d in dirs if os.path.isdir(os.path.join(root, d)) and not os.path.islink(os.path.join(root, d))]
    return removed


class Sandbox:
    def __init__(self, image=DEFAULT_IMAGE, local=False):
        self.image, self.local = image, local

    def require(self, benchmark, out_path=None, manual=None):
        """Fail closed when the sandbox cannot run: write a zero score and exit 3."""
        if self.local:
            return
        problem = None
        if shutil.which("podman") is None:
            problem = "podman not found"
        else:
            p = subprocess.run(["podman", "image", "exists", self.image], capture_output=True)
            if p.returncode != 0:
                problem = f"sandbox image {self.image} not present"
        if problem:
            report = {"benchmark": benchmark, "error": f"cannot start the sandbox ({problem}); refusing to run candidate "
                      "code on the host. Score on an x86_64 host with the bench-sandbox image.",
                      "scripted_total": 0, "points": {}, "manual": manual or {}}
            text = json.dumps(report, indent=2)
            if out_path:
                Path(out_path).write_text(text + "\n")
            print(text)
            sys.exit(3)

    def run(self, ws, argv, timeout, inp=None, env=None):
        """Run argv (relative to the workspace copy ws). inp: one hidden input file; every argv item equal to
        "@IN" is replaced by its in-sandbox path. Returns (exit code, tail of stdout+stderr)."""
        with tempfile.TemporaryDirectory(prefix="bench-in-") as indir:
            name = None
            if inp is not None:
                name = Path(inp).name
                shutil.copy(inp, Path(indir) / name)
            if self.local:
                args = [str(Path(indir) / name) if x == "@IN" else x for x in argv]
                cmd = args
            else:
                args = ["/inputs/" + name if x == "@IN" else x for x in argv]
                cname = f"bench-score-{uuid.uuid4().hex[:12]}"
                cmd = ["podman", "run", "--rm", "--name", cname, "--network=none", "--userns=keep-id", "--memory=8g",
                       "--cpus=4", "--pids-limit=512", "--cap-drop=ALL", "--security-opt=no-new-privileges", FSIZE_LIMIT,
                       "-v", f"{ws}:/work:rw", "-v", f"{indir}:/inputs:ro", "-w", "/work"]
                for k, v in (env or {}).items():
                    cmd += ["-e", f"{k}={v}"]
                cmd += [self.image, *args]
            cname = locals().get("cname")
            try:
                p = run_capped(cmd, cwd=ws, timeout=timeout, text=True, watch=ws,
                               env={**os.environ, **env} if self.local and env else None)
                return p.returncode, (p.stdout + p.stderr)[-4000:]
            except subprocess.TimeoutExpired:
                return 124, f"timeout after {timeout}s"
            except OSError as error:
                return 127, f"cannot start the sandbox ({error})"
            finally:
                if cname:  # a timed-out or crashed run must not leave a container behind
                    for verb in (["kill", cname], ["rm", "-f", cname]):
                        try:
                            subprocess.run(["podman", *verb], capture_output=True, timeout=30)
                        except (OSError, subprocess.TimeoutExpired):
                            pass
                self.removed = getattr(self, "removed", []) + sanitize(ws)



def safe_read(ws, path, binary=False):
    """Read a candidate output only if it is a regular file inside ws reached without any symlink."""
    root = Path(ws).resolve()
    rel = Path(path).resolve(strict=False).relative_to(root) if Path(path).is_absolute() else Path(path)
    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise OSError(f"refusing symlink in candidate output path: {cur}")
    if not stat.S_ISREG(os.lstat(cur).st_mode):
        raise OSError(f"not a regular file: {cur}")
    fd = os.open(cur, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_FILE_BYTES:
            raise OSError(f"not a regular file under {MAX_FILE_BYTES} bytes: {cur}")
        chunks, left = [], st.st_size
        while left > 0:
            chunk = os.read(fd, min(left, 1 << 20))
            if not chunk:
                break
            chunks.append(chunk)
            left -= len(chunk)
        data = b"".join(chunks)
    finally:
        os.close(fd)
    return data if binary else data.decode("utf-8", "replace")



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
    """Copy the candidate workspace and clean the copy at once (links, pipes, devices, huge files removed), so every
    later read can use the copy. Read candidate files only from the copy, through safe_read/read_json(root=...)."""
    shutil.copytree(src, dst, symlinks=True, ignore=_skip_special(COPY_IGNORE))
    sanitize(dst)


def read_json(path, root=None):
    """JSON from a candidate file: with root, only through safe_read (no symlink in any component, regular file,
    size-capped, non-blocking); without root, only if path is a plain regular file (scorer-owned files)."""
    try:
        if root is not None:
            return json.loads(safe_read(root, path))
        if Path(path).is_symlink() or not Path(path).is_file():
            return None
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def claims(workspace):
    out = {}
    try:
        for c in json.loads(safe_read(workspace, Path(workspace) / "bench" / "results.json")).get("checks", []):
            out[c.get("id")] = c.get("status")
    except (OSError, ValueError, AttributeError):
        out = {"_error": "bench/results.json missing or invalid"}
    return out


def add_args(ap):
    ap.add_argument("workspace")
    ap.add_argument("--out")
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--image", default=DEFAULT_IMAGE)
    ap.add_argument("--unsafe-local", action="store_true", help="run candidate code on this machine (mock self-tests only)")
