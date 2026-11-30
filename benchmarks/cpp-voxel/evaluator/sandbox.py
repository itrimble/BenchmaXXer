"""Sandboxed runner shared by the C++ benchmark scorers (evaluator-only; identical copy in each evaluator folder).

Follows the pattern of benchmarks/godot-golf/evaluator/score.py: candidate commands run inside the sandbox image via
podman with no network, the workspace copy as the only writable mount and each hidden input copied alone into a
read-only /inputs folder. Outputs are written inside the workspace copy. --unsafe-local runs the commands directly
on this machine and exists only for mock self-tests. Without podman the scorer fails closed (score 0).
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

SANDBOX = {"image": None, "local": False}
MAX_OUTPUT_BYTES = 64 * 1024 * 1024
DEFAULT_IMAGE = "localhost/bench-sandbox:2026-11-25"


def add_args(ap):
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--image", default=DEFAULT_IMAGE)
    ap.add_argument("--unsafe-local", action="store_true", help="run candidate code on this machine (mock self-tests only)")


def configure(a):
    """Returns an error string when the sandbox cannot be used (the caller must then score 0), else None."""
    SANDBOX.update(image=a.image, local=a.unsafe_local)
    if not a.unsafe_local and shutil.which("podman") is None:
        return "podman not found: refusing to run candidate code outside the sandbox image; score is 0"
    return None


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


def copy_workspace(src, tmp):
    ws = Path(tmp) / "ws"
    shutil.copytree(src, ws, symlinks=True, ignore=_skip_special(shutil.ignore_patterns(".git", "build", "node_modules", ".bench-out")))
    return ws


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
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_OUTPUT_BYTES:
            raise OSError(f"not a regular file under {MAX_OUTPUT_BYTES} bytes: {cur}")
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


def try_read(ws, path, binary=False):
    try:
        return safe_read(ws, path, binary)
    except (OSError, ValueError):
        return None


def run(ws, args, timeout, inp=None, no_display=False):
    """Run bench/run.sh in the sandbox. inp: one hidden input file, copied alone into a read-only folder.
    Paths in args are rewritten: the input becomes /inputs/<name>, paths inside ws become /work/..."""
    ws = Path(ws)
    name = None
    with tempfile.TemporaryDirectory(prefix="bench-in-") as indir:
        if inp is not None:
            shutil.copy(inp, Path(indir) / Path(inp).name)
        pre = ["env", "-u", "DISPLAY"] if no_display else []
        if SANDBOX["local"]:
            cmd = [*pre, "bash", "bench/run.sh",
                   *[str(Path(indir) / Path(x).name) if inp is not None and x == str(inp) else x for x in args]]
        else:
            cargs = ["/inputs/" + Path(x).name if inp is not None and x == str(inp) else x.replace(str(ws), "/work")
                     for x in args]
            name = f"bench-score-{uuid.uuid4().hex[:12]}"
            cmd = ["podman", "run", "--rm", "--name", name, "--network=none", "--userns=keep-id", "--memory=8g",
                   "--cpus=4", "--pids-limit=512", "--cap-drop=ALL", "--security-opt=no-new-privileges", FSIZE_LIMIT,
                   "-v", f"{ws}:/work:rw", "-v", f"{indir}:/inputs:ro", "-w", "/work", SANDBOX["image"],
                   *pre, "bash", "bench/run.sh", *cargs]
        try:
            p = run_capped(cmd, cwd=ws, timeout=timeout, text=True, watch=ws)
            return p.returncode, (p.stdout + p.stderr)[-4000:]
        except subprocess.TimeoutExpired:
            return 124, f"timeout after {timeout}s"
        except OSError as error:
            return 127, f"cannot start the sandbox ({error}); score on an x86_64 host with the bench-sandbox image"
        finally:
            if name:
                for verb in (["kill", name], ["rm", "-f", name]):
                    try:
                        subprocess.run(["podman", *verb], capture_output=True, timeout=30)
                    except (OSError, subprocess.TimeoutExpired):
                        pass


def self_report(ws):
    """Candidate's bench/results.json from the workspace copy, as {id: status}."""
    text = try_read(ws, Path(ws) / "bench" / "results.json")
    if text is None:
        return {"_error": "bench/results.json missing or unreadable"}
    try:
        return {c.get("id"): c.get("status") for c in json_loads(text).get("checks", [])}
    except (ValueError, AttributeError, TypeError):
        return {"_error": "bench/results.json invalid"}


def json_loads(text):
    import json
    return json.loads(text)


def fail_closed_report(benchmark, message, scripted_max, manual):
    return {"benchmark": benchmark, "error": message, "points": {}, f"scripted_total_of_{scripted_max}": 0,
            "manual": manual}
