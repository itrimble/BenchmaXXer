"""Read-only view of a live run's workspace and model stream on a model host. Runs via `python3 - MODE RUN_ID [ARG]`.

    python3 - list RUN_ID             -> {"entries": [{"path", "type", "size", "mtime"}], "truncated": bool}
    python3 - read RUN_ID PATH_HEX    -> {"path", "size", "text" | null, "binary": bool, "truncated": bool}
    python3 - media RUN_ID PATH_HEX   -> {"path", "size", "b64"}  (allowlisted media extensions, 8 MiB cap)
    python3 - stream RUN_ID [OFFSET]  -> {"start", "next", "size", "lines", "reset", "missing", "behind"}

The workspace is ~/.cache/bench-runs/RUN_ID/work, written by the candidate, so everything in it is untrusted: a file
may be a symlink to ~/.ssh, a FIFO that blocks a reader, or a very large file. Every path component is opened with
O_NOFOLLOW relative to its parent's descriptor, the final file with O_NOFOLLOW | O_NONBLOCK and fstat must say it is
a regular file. Symlinks are listed (type "link") and never opened. Listings and reads are capped. PATH_HEX is the
UTF-8 path relative to work/, hex-encoded so no shell ever sees its characters. Nothing is written.
"""
import base64
import json
import os
import re
import stat
import sys

RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,150}$")
MAX_ENTRIES, MAX_DEPTH, MAX_BYTES = 3000, 12, 256 * 1024
STREAM_CHUNK, STREAM_TAIL = 128 * 1024, 64 * 1024
MEDIA_MAX = 8 * 1024 * 1024
MEDIA_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".wav", ".mp3", ".ogg", ".m4a", ".mp4", ".webm", ".pdf"}
NOT_EXPANDED = {".git", "node_modules", ".godot", "__pycache__", ".cache", ".venv", "venv", "target", "build-cache"}
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)


def fail(message):
    print(json.dumps({"error": message}))
    raise SystemExit(0)


def open_run_subdir(run_id, subdir):
    if not RUN_ID.match(run_id):
        fail("invalid run id")
    base = os.path.join(os.path.expanduser("~"), ".cache", "bench-runs")
    try:
        top = os.open(base, DIR_FLAGS)
    except OSError:
        fail("no live run folders on this host")
    try:
        run = os.open(run_id, DIR_FLAGS, dir_fd=top)
        try:
            return os.open(subdir, DIR_FLAGS, dir_fd=run)
        finally:
            os.close(run)
    except OSError:
        fail("this run has no live workspace on the host (not started yet, or cleaned up after the run)")
    finally:
        os.close(top)


def open_work(run_id):
    return open_run_subdir(run_id, "work")


def read_stream(run_id, offset=None):
    """Read whole JSONL lines from ~/.cache/bench-runs/<run_id>/tmp/model_stream.jsonl starting at byte offset."""
    if not RUN_ID.match(run_id):
        fail("invalid run id")
    base = os.path.join(os.path.expanduser("~"), ".cache", "bench-runs")
    try:
        top = os.open(base, DIR_FLAGS)
    except OSError:
        return {"start": 0, "next": 0, "size": 0, "lines": [], "reset": False, "missing": True, "behind": 0}
    try:
        run = os.open(run_id, DIR_FLAGS, dir_fd=top)
    except OSError:
        os.close(top)
        return {"start": 0, "next": 0, "size": 0, "lines": [], "reset": False, "missing": True, "behind": 0}
    try:
        tmp = os.open("tmp", DIR_FLAGS, dir_fd=run)
    except OSError:
        return {"start": 0, "next": 0, "size": 0, "lines": [], "reset": False, "missing": True, "behind": 0}
    finally:
        os.close(run)
        os.close(top)
    try:
        fd = os.open("model_stream.jsonl", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0), dir_fd=tmp)
    except OSError:
        return {"start": 0, "next": 0, "size": 0, "lines": [], "reset": False, "missing": True, "behind": 0}
    finally:
        os.close(tmp)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            fail("not a regular file")
        size = info.st_size
        reset = offset is not None and offset > size
        start = max(0, size - STREAM_TAIL) if offset is None or reset else offset
        if start and (offset is None or reset):
            os.lseek(fd, start - 1, os.SEEK_SET)
            before = os.read(fd, STREAM_CHUNK)
            nl = before.find(b"\n")
            start = start + nl if nl >= 0 else size
        os.lseek(fd, start, os.SEEK_SET)
        data = os.read(fd, STREAM_CHUNK)
        lines, nxt = [], start
        cut = data.rfind(b"\n")
        if cut >= 0:
            lines = [raw.decode("utf-8", "replace") for raw in data[:cut].split(b"\n") if raw]
            nxt = start + cut + 1
    finally:
        os.close(fd)
    return {"start": start, "next": nxt, "size": size, "lines": lines, "reset": reset, "missing": False, "behind": max(0, size - nxt)}


def kind(mode):
    if stat.S_ISDIR(mode):
        return "dir"
    if stat.S_ISREG(mode):
        return "file"
    if stat.S_ISLNK(mode):
        return "link"
    return "other"


def listing(work):
    entries, truncated = [], False

    def walk(fd, prefix, depth):
        nonlocal truncated
        try:
            items = sorted(os.scandir(fd), key=lambda e: e.name)
        except OSError:
            return
        for item in items:
            if len(entries) >= MAX_ENTRIES:
                truncated = True
                return
            try:
                info = item.stat(follow_symlinks=False)
            except OSError:
                continue
            path = prefix + item.name
            entry = {"path": path, "type": kind(info.st_mode), "size": info.st_size, "mtime": int(info.st_mtime)}
            entries.append(entry)
            if entry["type"] != "dir":
                continue
            if item.name in NOT_EXPANDED or depth >= MAX_DEPTH:
                entry["collapsed"] = True
                continue
            try:
                child = os.open(item.name, DIR_FLAGS, dir_fd=fd)
            except OSError:
                continue
            try:
                walk(child, path + "/", depth + 1)
            finally:
                os.close(child)

    walk(work, "", 0)
    return {"entries": entries, "truncated": truncated}


def open_regular(work, rel):
    """Open work/<rel> without following any symlink; return (fd, stat) for a regular file or fail()."""
    parts = rel.split("/")
    if not rel or len(rel) > 1024 or any(p in ("", ".", "..") or "\0" in p for p in parts):
        fail("invalid path")
    fd = os.dup(work)
    try:
        for part in parts[:-1]:
            try:
                nxt = os.open(part, DIR_FLAGS, dir_fd=fd)
            except OSError:
                fail("not a folder in this workspace (symlinks are not followed)")
            os.close(fd)
            fd = nxt
        try:
            handle = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0), dir_fd=fd)
        except OSError:
            fail("cannot open this entry (symlinks, sockets and missing files are not read)")
    finally:
        os.close(fd)
    info = os.fstat(handle)
    if not stat.S_ISREG(info.st_mode):
        os.close(handle)
        fail("not a regular file")
    return handle, info


def read_capped(handle, cap):
    data = b""
    while len(data) <= cap:
        chunk = os.read(handle, cap + 1 - len(data))
        if not chunk:
            break
        data += chunk
    return data


def read_media(work, rel):
    ext = os.path.splitext(rel)[1].lower()
    if ext not in MEDIA_EXTS:
        fail("not a previewable media type")
    handle, info = open_regular(work, rel)
    try:
        if info.st_size > MEDIA_MAX:
            fail("media file exceeds the 8 MiB live preview limit")
        data = read_capped(handle, MEDIA_MAX)
    finally:
        os.close(handle)
    if len(data) > MEDIA_MAX:
        fail("media file exceeds the 8 MiB live preview limit")
    return {"path": rel, "size": len(data), "b64": base64.b64encode(data).decode("ascii")}


def read_file(work, rel):
    handle, info = open_regular(work, rel)
    try:
        data = read_capped(handle, MAX_BYTES)
    finally:
        os.close(handle)
    truncated = len(data) > MAX_BYTES
    data = data[:MAX_BYTES]
    binary = b"\0" in data
    text = None
    if not binary:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as error:
            if truncated and error.start >= len(data) - 4:  # the cap cut a multi-byte character in half
                text = data[:error.start].decode("utf-8", "replace")
            else:
                binary = True
    return {"path": rel, "size": info.st_size, "text": text, "binary": binary, "truncated": truncated}


ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
COMFY_CACHE_DIR = re.compile(r"^bench-comfy-[a-z0-9][a-z0-9._-]{0,40}$")


def _active_comfy_log():
    """Find the active ComfyUI log under ~/.cache/bench-comfy-*/comfy.log (prefers running PID's fd/1, else newest)."""
    cache_root = os.path.realpath(os.path.join(os.path.expanduser("~"), ".cache"))
    best, best_m = None, -1.0
    # 1. Prefer the log currently opened by a running ComfyUI main.py process owned by this user
    my_uid = os.getuid()
    try:
        for name in os.listdir("/proc"):
            if not name.isdigit():
                continue
            pdir = "/proc/" + name
            try:
                if os.stat(pdir).st_uid != my_uid:
                    continue
                raw = open(pdir + "/cmdline", "rb").read(2048).decode("utf-8", "replace").lower()
            except OSError:
                continue
            if "main.py" not in raw or "8188" not in raw:
                continue
            for fd_name in ("1", "2"):
                try:
                    cand = os.path.realpath(f"{pdir}/fd/{fd_name}")
                except OSError:
                    continue
                if cand.startswith(cache_root + os.sep) and cand.endswith(".log"):
                    rel = os.path.relpath(cand, cache_root)
                    parts = rel.split(os.sep)
                    if len(parts) == 2 and COMFY_CACHE_DIR.match(parts[0]):
                        return cand, f"{parts[0]}/{parts[1]}"
    except OSError:
        pass
    # 2. Fallback: newest ~/.cache/bench-comfy-*/comfy.log
    try:
        for entry in os.scandir(cache_root):
            if not entry.is_dir(follow_symlinks=False) or not COMFY_CACHE_DIR.match(entry.name):
                continue
            cand = os.path.join(entry.path, "comfy.log")
            try:
                st = os.lstat(cand)
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode) and st.st_mtime > best_m:
                best, best_m = (cand, f"{entry.name}/comfy.log"), st.st_mtime
    except OSError:
        pass
    return best or (None, None)


def read_comfy_log(offset=None):
    """Read incremental ComfyUI log lines (splitting \\r tqdm bars and \\n) plus bench-fixtures/make.log summary."""
    log_path, log_rel = _active_comfy_log()
    fixture_lines = []
    cache_root = os.path.join(os.path.expanduser("~"), ".cache")
    make_log = os.path.join(cache_root, "bench-fixtures", "make.log")
    try:
        fd = os.open(make_log, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0))
        try:
            info = os.fstat(fd)
            if stat.S_ISREG(info.st_mode):
                if info.st_size > 16384:
                    os.lseek(fd, info.st_size - 16384, os.SEEK_SET)
                raw_f = os.read(fd, 16384).decode("utf-8", "replace")
                fixture_lines = [ANSI_RE.sub("", ln).strip() for ln in raw_f.splitlines() if ln.strip()][-80:]
        finally:
            os.close(fd)
    except OSError:
        pass
    if not log_path:
        return {"start": 0, "next": 0, "size": 0, "lines": [], "reset": False, "missing": True, "behind": 0,
                "log_rel": None, "fixture_lines": fixture_lines}
    try:
        fd = os.open(log_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0))
    except OSError:
        return {"start": 0, "next": 0, "size": 0, "lines": [], "reset": False, "missing": True, "behind": 0,
                "log_rel": log_rel, "fixture_lines": fixture_lines}
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            fail("not a regular file")
        size = info.st_size
        reset = offset is not None and offset > size
        start = max(0, size - STREAM_TAIL) if offset is None or reset else offset
        if start and (offset is None or reset):
            os.lseek(fd, start - 1, os.SEEK_SET)
            before = os.read(fd, STREAM_CHUNK)
            # Advance to the first newline/cr after start-1
            nl = before.find(b"\n")
            cr = before.find(b"\r")
            cands = [i for i in (nl, cr) if i >= 0]
            start = start + min(cands) if cands else size
        os.lseek(fd, start, os.SEEK_SET)
        data = os.read(fd, STREAM_CHUNK)
        nxt = start
        cut = max(data.rfind(b"\n"), data.rfind(b"\r"))
        raw_chunk = b""
        if cut >= 0:
            raw_chunk = data[:cut]
            nxt = start + cut + 1
        elif data and start + len(data) == size and len(data) < STREAM_CHUNK:
            # Flush final unterminated tqdm/info fragment if it already looks complete
            raw_chunk = data
            nxt = start + len(data)
    finally:
        os.close(fd)
    lines = []
    prev = None
    for part in re.split(r"[\r\n]+", raw_chunk.decode("utf-8", "replace")):
        cleaned = ANSI_RE.sub("", part).strip()
        if cleaned and cleaned != prev:
            lines.append(cleaned[:1000])
            prev = cleaned
    return {
        "start": start, "next": nxt, "size": size, "lines": lines, "reset": reset,
        "missing": False, "behind": max(0, size - nxt), "log_rel": log_rel,
        "fixture_lines": fixture_lines,
    }


def list_comfy_workspace():
    """List ~/.cache/bench-fixtures (under fixtures/) and ~/.cache/bench-comfy-* logs (under logs/), symlink-safe."""
    cache_root = os.path.join(os.path.expanduser("~"), ".cache")
    entries, truncated = [], False
    try:
        cfd = os.open(cache_root, DIR_FLAGS)
    except OSError:
        return {"entries": [], "truncated": False}
    try:
        # 1. fixtures/
        try:
            ffd = os.open("bench-fixtures", DIR_FLAGS, dir_fd=cfd)
        except OSError:
            ffd = None
        if ffd is not None:
            try:
                sub = listing(ffd)
                if sub["entries"]:
                    entries.append({"path": "fixtures", "type": "dir", "size": 0, "mtime": 0})
                    for e in sub["entries"]:
                        entries.append({**e, "path": "fixtures/" + e["path"]})
                    truncated = truncated or sub["truncated"]
            finally:
                os.close(ffd)
        # 2. logs/<bench-comfy-*>/<file>
        log_entries = []
        try:
            for item in sorted(os.scandir(cfd), key=lambda e: e.name):
                if not item.is_dir(follow_symlinks=False) or not COMFY_CACHE_DIR.match(item.name):
                    continue
                try:
                    ld = os.open(item.name, DIR_FLAGS, dir_fd=cfd)
                except OSError:
                    continue
                try:
                    log_entries.append({"path": f"logs/{item.name}", "type": "dir", "size": 0, "mtime": 0})
                    for f in sorted(os.scandir(ld), key=lambda e: e.name):
                        try:
                            st = f.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        log_entries.append({
                            "path": f"logs/{item.name}/{f.name}",
                            "type": kind(st.st_mode), "size": st.st_size, "mtime": int(st.st_mtime),
                        })
                finally:
                    os.close(ld)
        except OSError:
            pass
        if log_entries:
            entries.append({"path": "logs", "type": "dir", "size": 0, "mtime": 0})
            entries.extend(log_entries)
    finally:
        os.close(cfd)
    if len(entries) > MAX_ENTRIES:
        entries, truncated = entries[:MAX_ENTRIES], True
    return {"entries": entries, "truncated": truncated}


def open_comfy_root(rel):
    """Map virtual comfy path (`fixtures/<subpath>` or `logs/<bench-comfy-*>/<file>`) to (dir_fd, sub_rel)."""
    parts = rel.split("/")
    if not rel or len(rel) > 1024 or any(p in ("", ".", "..") or "\0" in p for p in parts):
        fail("invalid path")
    cache_root = os.path.join(os.path.expanduser("~"), ".cache")
    try:
        cfd = os.open(cache_root, DIR_FLAGS)
    except OSError:
        fail("no cache directory on host")
    try:
        if parts[0] == "fixtures" and len(parts) >= 2:
            try:
                return os.open("bench-fixtures", DIR_FLAGS, dir_fd=cfd), "/".join(parts[1:])
            except OSError:
                fail("no bench-fixtures folder on host")
        if parts[0] == "logs" and len(parts) == 3 and COMFY_CACHE_DIR.match(parts[1]):
            try:
                return os.open(parts[1], DIR_FLAGS, dir_fd=cfd), parts[2]
            except OSError:
                fail("no such comfy log folder on host")
        fail("path outside allowed ComfyUI folders")
    finally:
        os.close(cfd)


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        fail("usage: list|read|media|stream RUN_ID [ARG] | comfy-log [OFFSET] | comfy-list | comfy-read|comfy-media PATH_HEX")
    mode = args[0]
    if mode == "comfy-log":
        off = None
        if len(args) >= 2 and args[1] != "":
            if not args[1].isdigit():
                fail("invalid offset")
            off = int(args[1])
        print(json.dumps(read_comfy_log(off)))
    elif mode == "comfy-list":
        print(json.dumps(list_comfy_workspace()))
    elif mode in ("comfy-read", "comfy-media"):
        try:
            rel = bytes.fromhex(args[1] if len(args) > 1 else "").decode("utf-8")
        except ValueError:
            fail("invalid path")
        root_fd, sub_rel = open_comfy_root(rel)
        try:
            out = read_media(root_fd, sub_rel) if mode == "comfy-media" else read_file(root_fd, sub_rel)
            out["path"] = rel
            print(json.dumps(out))
        finally:
            os.close(root_fd)
    elif len(args) < 2 or mode not in ("list", "read", "media", "stream"):
        fail("usage: list RUN_ID | read|media RUN_ID PATH_HEX | stream RUN_ID [OFFSET]")
    elif mode == "stream":
        off = None
        if len(args) >= 3 and args[2] != "":
            if not args[2].isdigit():
                fail("invalid offset")
            off = int(args[2])
        print(json.dumps(read_stream(args[1], off)))
    elif mode == "list":
        work = open_work(args[1])
        print(json.dumps(listing(work)))
    else:
        work = open_work(args[1])
        try:
            rel = bytes.fromhex(args[2] if len(args) > 2 else "").decode("utf-8")
        except ValueError:
            fail("invalid path")
        print(json.dumps(read_media(work, rel) if mode == "media" else read_file(work, rel)))
