"""The prompt a candidate receives, and its SHA-256.

Every benchmarks/<id>/evaluator/README.md says: the runner concatenates, in this order,
  1. benchmarks/<id>/task.md
  2. the environment profile of the sandbox image used (environments/linux-sandbox.md for the podman image)
  3. contract/output-contract.md
and records the SHA-256 of exactly these bytes. The concatenation is of the raw file bytes with nothing inserted
between them (each file already ends with a newline), hashed the same way bench.py hashes a prompt file:
hashlib.sha256(<bytes>).hexdigest(). The bytes hashed are the bytes sent; nothing re-encodes them in between.
"""
import hashlib
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent
PROMPT_VERSION = 3  # v3 (2026-11-27): live v2 lessons (software rendering, no-sound-card, Godot parse check, path resolution, clean re-test) + full 25-task audit fixes
BENCH_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")
PROFILES = {
    "linux-sandbox": "environments/linux-sandbox.md",
    "comfyui-host": "environments/comfyui-host.md",
    "comfyui-video-host": "environments/comfyui-video-host.md",
}
CONTRACT = "contract/output-contract.md"
# Prompt versions a run may ask for. v3 is the frozen text above. v4 is v3 plus one benchmark's own addendum
# (benchmarks/<id>/task.v4.md: supplied assets, judged by eye, no scripted points), placed right after task.md, so
# every v3 prompt keeps its bytes and only benchmarks with an addendum have a v4.
VERSIONS = (3, 4)
ADDENDUM = {4: "task.v4.md"}


def check_version(bench_id, version=None):
    """The prompt version for a run (None means PROMPT_VERSION). Fails closed: an unknown version, or v4 on a
    benchmark without its addendum, is an error, never a silent fallback to v3."""
    v = PROMPT_VERSION if version is None else version
    if not isinstance(v, int) or isinstance(v, bool) or v not in VERSIONS:
        raise ValueError(f"prompt version must be one of {VERSIONS}, not {version!r}")
    if v in ADDENDUM and not (check_benchmark(bench_id) / ADDENDUM[v]).is_file():
        raise ValueError(f"{bench_id} has no prompt v{v} (benchmarks/{bench_id}/{ADDENDUM[v]} does not exist)")
    return v


def budget_note(budget_s):
    """The time-budget section appended to every v2 prompt. Its bytes depend only on the budget, so runs with the same
    budget share prompt bytes; the absolute deadline goes in per segment (resume.deadline_note), because a duration is
    wrong after a restart and a model cannot feel elapsed time."""
    if not isinstance(budget_s, (int, float)) or isinstance(budget_s, bool) or budget_s <= 0:
        return ""
    secs = int(budget_s)
    label = f"{round(secs / 60)} minutes" if secs >= 120 else f"{secs} seconds"
    return (
        f"\n## Time budget\n\n"
        f"You have {label} of wall-clock time in total; restarts do not reset it. The runner states the deadline in UTC "
        f"after this prompt (check the time with `date -u`). Stub every `bench/run.sh` subcommand early (within the first "
        f"10 minutes of a long budget) and keep `bench/results.json` and `bench/REPORT.md` current as you go: work is "
        f"scored as it stands at the deadline.\n"
    )


def check_benchmark(bench_id):
    if not isinstance(bench_id, str) or not BENCH_ID.match(bench_id):
        raise ValueError(f"invalid benchmark id {bench_id!r}")
    folder = ROOT / "benchmarks" / bench_id
    if not (folder / "task.md").is_file() or not (folder / "evaluator" / "score.py").is_file():
        raise ValueError(f"benchmarks/{bench_id} has no task.md or evaluator/score.py")
    return folder


def profile_for(bench_id):
    """The environment profile a benchmark's evaluator README names.

    linux-sandbox is the default. The video name is checked first so a file
    called comfyui-video-host is not read as the image profile.
    """
    readme = check_benchmark(bench_id) / "evaluator" / "README.md"
    text = readme.read_text() if readme.is_file() else ""
    if "environments/comfyui-video-host.md" in text:
        return "comfyui-video-host"
    if "environments/comfyui-host.md" in text:
        return "comfyui-host"
    return "linux-sandbox"


def assemble(bench_id, profile=None, version=None):
    """Return (prompt_bytes, sha256_hex, parts) where parts lists the files concatenated, in order. `version` None or
    3 is the v3 prompt, byte for byte; 4 adds the benchmark's task.v4.md after task.md."""
    folder = check_benchmark(bench_id)
    v = check_version(bench_id, version)
    profile = profile or profile_for(bench_id)
    parts = [folder / "task.md", *([folder / ADDENDUM[v]] if v in ADDENDUM else []), ROOT / PROFILES[profile], ROOT / CONTRACT]
    data = b"".join(p.read_bytes() for p in parts)
    return data, hashlib.sha256(data).hexdigest(), [str(p.relative_to(ROOT)) for p in parts]
