#!/usr/bin/env python3
"""Safely rescore finished runs' saved workspace.tar.gz archives on a podman host after a grader fix.

Refuses by default when the target host's GPU lock is held or free RAM < 16 GiB, so it never collides with
a running benchmark or StrixFold two-box session. Always keeps timestamped backups of the prior score.json
and receipt.json before writing the rescored result, and re-indexes ~/bench-data/lab.sqlite.

Usage:
  python3 scripts/rescore_runs.py --host strix1 RUN_ID [RUN_ID ...] [--runs-dir ~/bench-data/runs] [--dry-run]
"""
import argparse
import json
import shlex
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import fleet  # noqa: E402
from runner import fixtures as fixturelib  # noqa: E402
from runner.hostexec import Host  # noqa: E402
from runner.session import IMAGE, repo_commit, summarize_score  # noqa: E402
from runner.state import write_json_atomic  # noqa: E402

MIN_FREE_RAM_GIB = 16.0


def check_host_ready(host_name, allow_busy=False):
    st = fleet.probe(host_name)
    if st.get("error") and not st.get("online", True):
        raise RuntimeError(f"{host_name} offline: {st['error']}")
    if allow_busy:
        return st
    lock = st.get("gpu_lock") or {}
    if lock.get("held"):
        raise RuntimeError(f"{host_name} GPU lock held by {lock.get('owner') or 'another job'}; wait until idle")
    ram_total = st.get("ram_total_gib") or 0
    ram_used = st.get("ram_used_gib") or 0
    ram_free = max(0.0, ram_total - ram_used)
    if ram_total and ram_free < MIN_FREE_RAM_GIB:
        raise RuntimeError(f"{host_name} has only {ram_free:.1f} GiB free RAM (need >= {MIN_FREE_RAM_GIB:.0f} GiB)")
    return st


def rescore_one(run_dir, host, image=IMAGE, dry_run=False):
    run_dir = Path(run_dir)
    state = json.loads((run_dir / "state.json").read_text())
    receipt = json.loads((run_dir / "receipt.json").read_text())
    tar_path = run_dir / (receipt.get("workspace_tar") or "workspace.tar.gz")
    if not tar_path.is_file():
        raise RuntimeError(f"{run_dir.name}: missing {tar_path.name}")
    bench = state["benchmark"]
    old_summary = receipt.get("score_summary") or state.get("score")
    fx = fixturelib.resolve(bench)
    if dry_run:
        return {"run_id": run_dir.name, "benchmark": bench, "old": old_summary, "dry_run": True}

    remote = f'"$HOME/.cache/bench-rescore/{run_dir.name}"'
    ev_dir = ROOT / "benchmarks" / bench / "evaluator"
    files = {}
    for p in list(ev_dir.rglob("*")) + list((ROOT / "tools").rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            files[f"eval/{p.relative_to(ROOT)}"] = p
    if fx:
        files.update(fixturelib.eval_files(fx))
    files["workspace.tar.gz"] = tar_path

    try:
        host.run(f"rm -rf {remote} && mkdir -p {remote}/work {remote}/tmp")
        host.push(files, remote, timeout=600)
        host.run(f"tar -xzf {remote}/workspace.tar.gz -C {remote}/work", timeout=300)
        ev = f"{remote}/eval/benchmarks/{bench}/evaluator/score.py"
        fx_arg = f"--fixture {fixturelib.remote_eval_dir(fx, remote)} " if (fx and fx.get("scorer_flag")) else ""
        out = host.run(
            f"cd {remote}/eval && TMPDIR={remote}/tmp python3 {ev} {remote}/work {fx_arg}"
            f"--out {remote}/score.json --image {shlex.quote(image)} > {remote}/tmp/score.log 2>&1; "
            f"echo EXIT $?; cat {remote}/score.json 2>/dev/null",
            timeout=4 * 3600, check=False,
        )
        text = out.stdout.decode("utf-8", "replace")
        head, _, body = text.partition("\n")
        score_log = host.text(f"tail -c 65536 {remote}/tmp/score.log 2>/dev/null || true", check=False)
        try:
            score = json.loads(body)
        except ValueError as exc:
            raise RuntimeError(f"scorer failed ({head}): {score_log[-1000:]}") from exc
    finally:
        host.run(f"rm -rf {remote}", check=False, timeout=120)

    stamp = time.strftime("%Y%m%d-%H%M%S")
    if (run_dir / "score.json").is_file():
        shutil.copy2(run_dir / "score.json", run_dir / f"score.before-rescore-{stamp}.json")
    shutil.copy2(run_dir / "receipt.json", run_dir / f"receipt.before-rescore-{stamp}.json")
    if score_log:
        (run_dir / "score.log").write_text(score_log)
    write_json_atomic(run_dir / "score.json", score)
    summary = summarize_score(score)
    receipt.update(
        score=score, score_summary=summary,
        rescored_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        rescore_runner=repo_commit(),
    )
    # The workspace is the original run's; only the grader changed. Keep the earlier result beside the new one.
    receipt.setdefault("rescores", []).append({
        "at": receipt["rescored_at"], "grader_commit": receipt["rescore_runner"], "previous": old_summary,
        "new": summary, "backup": f"score.before-rescore-{stamp}.json",
        "note": "same workspace and prompt; rescored with a fixed grader"})
    write_json_atomic(run_dir / "receipt.json", receipt)
    state["score"] = summary
    write_json_atomic(run_dir / "state.json", state)
    try:
        import bench_store
        bench_store.index_run(run_dir)
    except Exception:
        pass
    return {"run_id": run_dir.name, "benchmark": bench, "old": old_summary, "new": summary}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_ids", nargs="+", help="Run IDs under --runs-dir to rescore")
    ap.add_argument("--host", required=True, help="Idle x86_64 podman host (e.g. strix1 or strix2)")
    ap.add_argument("--runs-dir", default=str(Path.home() / "bench-data" / "runs"))
    ap.add_argument("--image", default=IMAGE)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--allow-busy", action="store_true", help="Skip GPU lock / free RAM safety check")
    args = ap.parse_args(argv)
    if not args.dry_run:
        check_host_ready(args.host, allow_busy=args.allow_busy)
    host = Host(args.host)
    for rid in args.run_ids:
        res = rescore_one(Path(args.runs_dir) / rid, host, image=args.image, dry_run=args.dry_run)
        print(json.dumps(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
