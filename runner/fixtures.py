"""Fixture registry, deterministic tree hashing, frozen-fixture verification, and workspace staging.

Benchmark fixture classes (all 25 benchmarks in suite.json):
- Self-contained (17 tasks): start with an empty work/ folder; spec() returns None.
- Repo snapshots (2 tasks: comfy-golf, gameplay-qa): original code already in benchmarks/<id>/fixture/,
  staged into work/ root (dest="") and also copied into eval/benchmarks/<id>/fixture/ for score.py.
- Frozen generated fixtures (3 tasks: ad-in-a-minute, two-box-finale, noisy-subtitles): generated once via
  make_fixture.py, kept frozen in ~/bench-data/fixtures/<id>/ (or benchmarks/<id>/fixture/; whichever verifies), verified
  against benchmarks/<id>/fixture.lock.json before every run, staged into work/fixture/ (dest="fixture"),
  and passed to score.py via --fixture.
  noisy-subtitles freezes the evaluator's whole tree (public and hidden clips, truth.json); "stage_subdir" copies
  only public/candidate into work/fixture, and the scorer gets the whole tree from eval/, which is never mounted.
- Image benches (comfyui-game-trailer, comfyui-damage-states): frozen bf16 fixtures in the controller cache, verified
  against benchmarks/<id>/fixture.lock.json by image_lock_problems() (blocked until 28 Nov)
  fail closed before acquiring any GPU lock. last-train-below-trailer ships its fixture in the repo (staged by
  session.fixture_payload) and may be run singly; runner/schedule.py still keeps it out of every suite.

Tree hash format (locale-independent POSIX byte order on "./<relpath>"):
  cd FIXTURE_DIR && find . -type f ! -path '*/__pycache__/*' ! -name '.DS_Store' | LC_ALL=C sort \\
      | xargs shasum -a 256 | shasum -a 256
"""
import hashlib
import json
import os
import shlex
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Benchmarks with committed or frozen fixtures that the runner stages before the harness starts.
SPECS = {
    "comfy-golf": {
        "kind": "repo",
        "source": "benchmarks/comfy-golf/fixture",
        "dest": "",
        "scorer_flag": False,
    },
    "gameplay-qa": {
        "kind": "repo",
        "source": "benchmarks/gameplay-qa/fixture",
        "dest": "",
        "scorer_flag": False,
    },
    "ad-in-a-minute": {
        "kind": "frozen",
        "lock": "benchmarks/ad-in-a-minute/fixture.lock.json",
        "dest": "fixture",
        "scorer_flag": True,
    },
    "two-box-finale": {
        "kind": "frozen",
        "lock": "benchmarks/two-box-finale/fixture.lock.json",
        "dest": "fixture",
        "scorer_flag": True,
    },
    # Kokoro speech (make_speech.py on a host, 28 Nov) + make_fixture.py. The candidate sees public/candidate only.
    "noisy-subtitles": {
        "kind": "frozen",
        "lock": "benchmarks/noisy-subtitles/fixture.lock.json",
        "dest": "fixture",
        "stage_subdir": "public/candidate",
        "scorer_flag": True,
    },
    # Prompt v4 only: the CC0 course kit (Kenney Minigolf + Nature, Poly Haven sky and grass). A v3 golf run is the
    # control and starts from an empty work/ folder, so this is never staged for it.
    "godot-golf": {
        "kind": "frozen",
        "lock": "benchmarks/godot-golf/fixture.v4.lock.json",
        "data_name": "godot-golf-v4",
        "dest": "fixture",
        "scorer_flag": False,
        "min_prompt_version": 4,
    },
}

# Benchmarks whose required fixture or scorer inputs are not frozen yet: refuse before launching.
# (comfyui-game-trailer and comfyui-damage-states were here until their bf16 fixtures were reviewed and frozen on
# 28 Nov; they now verify against benchmarks/<id>/fixture.lock.json, see image_lock_problems.)
BLOCKED = {}

# The two ComfyUI image benches keep their fixtures in the controller's cache (runner/session.fixture_cache), not in
# bench-data: fixture/ (candidate + scorer copy) and, for damage-states, hidden/. Their lock lists every file's SHA-256.
IMAGE_LOCKED = ("comfyui-game-trailer", "comfyui-damage-states")


def image_lock_path(bench):
    return Path(__file__).resolve().parents[1] / "benchmarks" / bench / "fixture.lock.json"


def image_tree_files(base):
    """{posix path under base: sha256} for every file of an image bench's cache folder (fixture/, hidden/)."""
    out = {}
    for sub in ("fixture", "hidden"):
        root = Path(base) / sub
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if path.is_symlink():
                raise ValueError(f"refusing symlink in fixture inputs: {path.name}")
            if path.is_file() and path.name not in SKIP_NAMES:
                out[path.relative_to(base).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def image_lock_problems(bench, base):
    """Problems with an image bench's cached fixture against its lock: a missing, changed or unexpected file, or no lock.
    Empty when every file matches. The scorer reads these files, so a changed one would change scores silently."""
    if bench not in IMAGE_LOCKED:
        return []
    lock = image_lock_path(bench)
    if not lock.is_file():
        return [f"{bench}: no fixture lock {lock.name}; freeze the reviewed fixture first"]
    want = json.loads(lock.read_text()).get("files") or {}
    try:
        have = image_tree_files(base)
    except ValueError as error:
        return [str(error)]
    problems = [f"{bench}: {name} is missing from {base}" for name in sorted(set(want) - set(have))]
    problems += [f"{bench}: {name} differs from the frozen fixture" for name in sorted(set(want) & set(have))
                 if want[name] != have[name]]
    problems += [f"{bench}: {name} is not part of the frozen fixture" for name in sorted(set(have) - set(want))]
    return problems


SKIP_NAMES = {".DS_Store"}


def fixtures_root():
    """Directory holding frozen generated binary fixtures (default ~/bench-data/fixtures)."""
    if os.environ.get("BENCH_FIXTURES_DIR"):
        return Path(os.environ["BENCH_FIXTURES_DIR"]).expanduser()
    base = Path(os.environ.get("BENCH_DATA_DIR") or (Path.home() / "bench-data")).expanduser()
    return base / "fixtures"


def iter_files(root_dir):
    """Sorted regular non-symlink files under root_dir in POSIX byte order of './<posix-relpath>'."""
    root_dir = Path(root_dir)
    found = []
    for p in root_dir.rglob("*"):
        if p.is_symlink() or not p.is_file():
            continue
        if "__pycache__" in p.parts or p.name in SKIP_NAMES:
            continue
        found.append(p)
    found.sort(key=lambda p: "./" + p.relative_to(root_dir).as_posix())
    return found


def tree_sha256(root_dir):
    """Deterministic tree SHA-256 (POSIX path order) and per-file metadata list."""
    root_dir = Path(root_dir)
    lines = []
    entries = []
    for p in iter_files(root_dir):
        rel = p.relative_to(root_dir).as_posix()
        data = p.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        lines.append(f"{digest}  ./{rel}\n")
        entries.append({"path": rel, "sha256": digest, "bytes": len(data)})
    tree_hash = hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()
    return tree_hash, entries


def spec_for(bench):
    return SPECS.get(bench)


def blocked_reason(bench):
    return BLOCKED.get(bench)


def _verify_lock(bench, fixture_dir, lock_path):
    if not lock_path.is_file():
        raise RuntimeError(f"{bench}: missing frozen fixture lock {lock_path.name}")
    lock = json.loads(lock_path.read_text())
    want_tree = lock.get("tree_sha256")
    want_files = lock.get("files") or {}
    got_tree, entries = tree_sha256(fixture_dir)
    got_map = {e["path"]: e["sha256"] for e in entries}
    missing = sorted(set(want_files) - set(got_map))
    extra = sorted(set(got_map) - set(want_files))
    mismatched = sorted(k for k, v in want_files.items() if k in got_map and got_map[k] != v.get("sha256"))
    if missing or extra or mismatched or (want_tree and got_tree != want_tree):
        parts = []
        if missing:
            parts.append(f"missing={missing[:4]}")
        if extra:
            parts.append(f"extra={extra[:4]}")
        if mismatched:
            parts.append(f"changed={mismatched[:4]}")
        if want_tree and got_tree != want_tree:
            parts.append(f"tree_sha256={got_tree[:12]} != {want_tree[:12]}")
        raise RuntimeError(f"{bench}: frozen fixture verification failed ({', '.join(parts)})")
    return got_tree, entries, lock


def plate_problems(bench, root=None):
    """Reference plates named in benchmarks/<bench>/fixture/references/plates.json that are missing or changed.

    last-train-below-trailer ships its fixture in the repo, but its six plates are Qwen-Image output under a
    non-commercial research licence and are left out of the public repository. Without this check the run would
    start with the plates silently missing; with it, preflight refuses before any GPU lock. To supply your own, put
    the files beside plates.json and update each entry's sha256 and bytes.
    """
    base = Path(root) if root is not None else Path(__file__).resolve().parents[1]
    manifest = base / "benchmarks" / bench / "fixture" / "references" / "plates.json"
    if not manifest.is_file():
        return []
    out = []
    for plate in json.loads(manifest.read_text()).get("plates") or []:
        path = manifest.parent / plate["file"]
        if not path.is_file():
            out.append(f"{bench}: missing reference plate references/{plate['file']}")
        elif plate.get("sha256") and hashlib.sha256(path.read_bytes()).hexdigest() != plate["sha256"]:
            out.append(f"{bench}: references/{plate['file']} does not match the sha256 in plates.json")
    return out


def resolve(bench, root=None, prompt_version=None):
    """Resolve and validate the fixture for `bench` at `prompt_version` (None means runner.prompt.PROMPT_VERSION).

    Returns None when `bench` starts from an empty workspace, including a fixture that belongs to a later prompt
    version than this run's (golf's v4 kit is never staged for a v3 run).
    Raises RuntimeError when `bench` is blocked or its required fixture is missing / fails verification.
    """
    reason = blocked_reason(bench)
    if reason:
        raise RuntimeError(f"{bench}: {reason}")
    sp = spec_for(bench)
    if sp is None:
        return None
    if sp.get("min_prompt_version"):
        from runner.prompt import PROMPT_VERSION
        if (PROMPT_VERSION if prompt_version is None else prompt_version) < sp["min_prompt_version"]:
            return None
    base = Path(root) if root is not None else ROOT
    kind = sp["kind"]
    if kind == "repo":
        fdir = base / sp["source"]
        if not fdir.is_dir():
            raise RuntimeError(f"{bench}: fixture folder missing ({sp['source']})")
        tree_hash, entries = tree_sha256(fdir)
        if not entries:
            raise RuntimeError(f"{bench}: fixture folder is empty ({sp['source']})")
        sums_file = fdir / "SHA256SUMS"
        sums_text = sums_file.read_text().strip() if sums_file.is_file() else None
        return {
            "benchmark": bench,
            "kind": kind,
            "dir": fdir,
            "source": sp["source"],
            "dest": sp["dest"],
            "scorer_flag": bool(sp["scorer_flag"]),
            "sha256": tree_hash,
            "file_count": len(entries),
            "total_bytes": sum(e["bytes"] for e in entries),
            "sha256sums": sums_text,
            "verified": True,
        }
    if kind == "frozen":
        lock_path = base / sp["lock"]
        repo_dir = base / "benchmarks" / bench / "fixture"
        data_dir = fixtures_root() / sp.get("data_name", bench)
        # The repo may hold only the small committed part of a frozen fixture (ad-in-a-minute keeps logo.png and
        # shotlist.json there, the videos live in ~/bench-data/fixtures), so a folder existing is not enough:
        # use the first copy that verifies against the lock, bench-data first.
        candidates = [d for d in (data_dir, repo_dir) if d.is_dir()]
        if not candidates:
            raise RuntimeError(
                f"{bench}: frozen fixture not found at {data_dir} (or benchmarks/{bench}/fixture); "
                f"generate once with benchmarks/{bench}/evaluator/make_fixture.py and verify against {sp['lock']}"
            )
        failures = []
        for fdir in candidates:
            try:
                tree_hash, entries, lock = _verify_lock(bench, fdir, lock_path)
                break
            except RuntimeError as exc:
                failures.append(f"{fdir}: {exc}")
        else:
            raise RuntimeError("; ".join(failures))
        sums_file = fdir / "SHA256SUMS"
        sums_text = sums_file.read_text().strip() if sums_file.is_file() else lock.get("sha256sums")
        return {
            "benchmark": bench,
            "kind": kind,
            "dir": fdir,
            "source": sp["lock"],
            "dest": sp["dest"],
            "stage_subdir": sp.get("stage_subdir") or "",
            "scorer_flag": bool(sp["scorer_flag"]),
            "sha256": tree_hash,
            "file_count": len(entries),
            "total_bytes": sum(e["bytes"] for e in entries),
            "sha256sums": sums_text,
            "verified": True,
        }
    raise RuntimeError(f"{bench}: unknown fixture kind {kind!r}")


def eval_files(resolved):
    """Map of {remote_relpath: local_Path} to push the pristine fixture into eval/benchmarks/<id>/fixture/."""
    if not resolved:
        return {}
    bench = resolved["benchmark"]
    fdir = Path(resolved["dir"])
    out = {}
    for p in iter_files(fdir):
        rel = p.relative_to(fdir).as_posix()
        out[f"eval/benchmarks/{bench}/fixture/{rel}"] = p
    return out


def remote_eval_dir(resolved, remote_dir):
    return f"{remote_dir}/eval/benchmarks/{resolved['benchmark']}/fixture"


def _safe_rel(rel, what):
    if rel and (".." in Path(rel).parts or Path(rel).is_absolute()):
        raise ValueError(f"unsafe fixture {what} {rel!r}")
    return rel


def remote_copy_cmd(resolved, remote_dir):
    """Host shell command to copy the pristine fixture (or its stage_subdir) from eval/ into work/ (or work/<dest>/)."""
    src = remote_eval_dir(resolved, remote_dir)
    sub = _safe_rel(resolved.get("stage_subdir") or "", "stage_subdir")
    if sub:
        src = f"{src}/{shlex.quote(sub)}"
    dest = resolved.get("dest") or ""
    if dest:
        if ".." in Path(dest).parts or Path(dest).is_absolute():
            raise ValueError(f"unsafe fixture dest {dest!r}")
        target = f"{remote_dir}/work/{shlex.quote(dest)}"
        return f"mkdir -p {target} && cp -a {src}/. {target}/"
    return f"cp -a {src}/. {remote_dir}/work/"


def stage_local(resolved, work_dir):
    """Copy the resolved fixture tree into local work_dir (or work_dir/<dest>/), preserving permissions."""
    if not resolved:
        return
    fdir = Path(resolved["dir"])
    sub = _safe_rel(resolved.get("stage_subdir") or "", "stage_subdir")
    if sub:
        fdir = fdir / sub
    dest = resolved.get("dest") or ""
    target = Path(work_dir) / dest if dest else Path(work_dir)
    target.mkdir(parents=True, exist_ok=True)
    for p in iter_files(fdir):
        rel = p.relative_to(fdir)
        out = target / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, out)


def receipt_entry(resolved, staged=True, note=None):
    """Receipt metadata for the staged fixture (never exposes absolute host paths)."""
    if not resolved:
        return None
    entry = {
        "kind": resolved["kind"],
        "source": resolved["source"],
        "dest": resolved["dest"] or ".",
        "sha256": resolved["sha256"],
        "hash_order": "posix-path",
        "file_count": resolved["file_count"],
        "total_bytes": resolved["total_bytes"],
        "verified": bool(resolved["verified"]),
        "staged": bool(staged),
    }
    if resolved.get("stage_subdir"):
        entry["staged_subdir"] = resolved["stage_subdir"]
    if resolved.get("sha256sums"):
        entry["sha256sums"] = resolved["sha256sums"].splitlines()
    if note:
        entry["note"] = note
    return entry


def status(root=None):
    """Summary of fixture readiness across all benchmarks in suite.json."""
    base = Path(root) if root is not None else ROOT
    suite = json.loads((base / "suite.json").read_text())["benchmarks"]
    out = {}
    for item in suite:
        bid = item["id"]
        if bid in BLOCKED:
            out[bid] = {"state": "blocked", "reason": BLOCKED[bid]}
        elif bid not in SPECS:
            out[bid] = {"state": "empty"}
        else:
            try:
                res = resolve(bid, root=base)
                out[bid] = {"state": "ready", "kind": res["kind"], "dest": res["dest"] or ".",
                            "sha256": res["sha256"], "file_count": res["file_count"], "total_bytes": res["total_bytes"]}
            except RuntimeError as error:
                out[bid] = {"state": "missing", "reason": str(error)}
    return out
