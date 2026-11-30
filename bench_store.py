"""Canonical Local AI Lab data store outside git worktrees (~/bench-data + SQLite WAL index).

Key properties:
- Single canonical root (`BENCH_DATA_DIR`, default ~/bench-data) outside git worktrees.
- Schema initialized once per DB via store_schema.connect() (zero schema churn on 5 s telemetry writes).
- Per-run auto-indexing via index_run(run_dir, attempt=N) preserving immutable attempts.
- Dated snapshot backups to NAS using rsync --link-dest (retains 14 snapshots; never uses --delete to wipe history).
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading

import store_schema
from store_schema import DATA_DIR, atomic_write_json, connect

ROOT = Path(__file__).resolve().parent
DB_PATH = DATA_DIR / "lab.sqlite"
NAS_BACKUP_ROOT = Path("/Volumes/nas/backups/bench-data")
MAX_SNAPSHOTS = 14

_db_lock = threading.Lock()
_last_tele_write = {}  # host -> ts


def canonical_model_id(raw):
    s = str(raw or "").strip()
    return s[6:].lower() if s.startswith("local/") else s.lower()


def _prompt_hashes_by_benchmark():
    out = {}
    suite_path = ROOT / "suite.json"
    if not suite_path.is_file():
        return out
    try:
        entries = json.loads(suite_path.read_text()).get("benchmarks") or []
    except (OSError, ValueError):
        return out
    for e in entries:
        bid, rel = e.get("id"), e.get("prompt")
        if bid and rel and (ROOT / rel).is_file():
            out[bid] = hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
    return out


def init_db(data_dir=None):
    with _db_lock:
        conn = connect(data_dir)
        conn.close()
    return (Path(data_dir) if data_dir else DATA_DIR) / "lab.sqlite"


def _copy_if_missing_or_newer(src_file, dst_file):
    if not src_file.is_file() or src_file.is_symlink():
        return
    dst_file.parent.mkdir(parents=True, exist_ok=True)
    if dst_file.exists():
        try:
            if dst_file.stat().st_size == src_file.stat().st_size and dst_file.stat().st_mtime >= src_file.stat().st_mtime:
                return
        except OSError:
            pass
    shutil.copy2(src_file, dst_file)


def _discover_run_sources():
    candidates = [
        DATA_DIR / "runs",
        ROOT / "runs",
        ROOT / ".claude" / "worktrees" / "run-clean" / "runs",
        Path.home() / "projects" / "aibenchmarksuite" / "runs",
        Path.home() / "projects" / "aibenchmarksuite" / ".claude" / "worktrees" / "run-clean" / "runs",
    ]
    seen = []
    for p in candidates:
        rp = p.resolve() if p.exists() else p
        if rp.is_dir() and rp not in seen:
            seen.append(rp)
    return seen


def upsert_postmortem(pm, data_dir=None):
    if not isinstance(pm, dict) or not pm.get("run_id"):
        return
    with _db_lock:
        conn = connect(data_dir)
        try:
            conn.execute(
                """INSERT OR REPLACE INTO postmortems(run_id, category, summary, lesson, action_item, source, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (pm["run_id"], pm.get("category"), pm.get("summary"), pm.get("lesson") or "",
                 pm.get("action_item") or pm.get("recommendation") or "", pm.get("source") or "auto",
                 pm.get("updated_at") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")),
            )
            conn.commit()
        finally:
            conn.close()


def record_telemetry_point(host, point, active_run_id=None, data_dir=None, min_interval_s=5.0):
    ts = point.get("t")
    if not isinstance(ts, (int, float)):
        return False
    prev = _last_tele_write.get(host, 0.0)
    if ts - prev < min_interval_s:
        return False
    _last_tele_write[host] = ts
    srvs = point.get("srv") or []
    gen_tps = next((s.get("g") for s in srvs if isinstance(s.get("g"), (int, float)) and s["g"] > 0), None)
    pp_tps = next((s.get("p") for s in srvs if isinstance(s.get("p"), (int, float)) and s["p"] > 0), None)
    kv_pct = next((s.get("kv") for s in srvs if isinstance(s.get("kv"), (int, float))), None)
    with _db_lock:
        conn = connect(data_dir)
        try:
            conn.execute(
                """INSERT INTO run_telemetry(run_id, host, ts, ppt_w, edge_c, gtt_used_gib, gtt_total_gib,
                   ram_used_gib, ram_total_gib, disk_free_gib, disk_pct, cpu_pct, gen_tps, prompt_tps,
                   kv_pct, tb_rx_mbps, tb_tx_mbps, tb_rtt_us)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (active_run_id, host, ts, point.get("ppt"), point.get("edge"), point.get("gtt_used"), point.get("gtt_total"),
                 point.get("mem_used"), point.get("mem_total"), point.get("disk_free"), point.get("disk_pct"),
                 point.get("cpu"), gen_tps, pp_tps, kv_pct, point.get("tb_rx"), point.get("tb_tx"), point.get("tb_rtt_us")),
            )
            conn.execute("DELETE FROM run_telemetry WHERE run_id IS NULL AND ts < ?", (ts - 7 * 86400,))
            conn.commit()
        finally:
            conn.close()
    return True


def _index_one_run(conn, run_path, attempt, prompt_hashes, storage_dir=None, source_origin=None):
    import postmortem
    import runs_view

    st = runs_view.read_json(run_path / "state.json") or {}
    rc = runs_view.read_json(run_path / "receipt.json") or {}
    sc = runs_view.read_json(run_path / "score.json") or {}
    if not st and not rc:
        return False
    rid = rc.get("run_id") or st.get("run_id") or run_path.name
    timing = rc.get("timing") or {}
    sc_sum = rc.get("score_summary") or st.get("score") or {}
    got, of = sc_sum.get("scripted"), sc_sum.get("of")
    if (got is None or of is None) and sc:
        derived = runs_view.score_summary_from(sc) or {}
        got, of = derived.get("scripted"), derived.get("of")
    pct = round(100.0 * got / of, 2) if isinstance(got, (int, float)) and isinstance(of, (int, float)) and of > 0 else None
    resumes = timing.get("resumes")
    resumes_cnt = len(resumes) if isinstance(resumes, list) else (resumes if isinstance(resumes, int) else st.get("resumes"))
    model_obj = rc.get("model") if isinstance(rc.get("model"), dict) else {}
    eng = model_obj.get("engine") if isinstance(model_obj.get("engine"), dict) else {}
    bench_id = st.get("benchmark") or rc.get("benchmark")
    model_raw = str(st.get("model") or model_obj.get("id") or "")
    preset = model_raw[6:] if model_raw.startswith("local/") else None
    cont = st.get("continued_from") or ((rc.get("continued_from") or {}).get("run_id") if isinstance(rc.get("continued_from"), dict) else None)
    status = runs_view.liveness(st) if st else ("failed" if rc.get("error") else "done")
    sealed = runs_view._verify_seal(run_path)

    speed = rc.get("speed") if isinstance(rc.get("speed"), dict) else {}
    trow = conn.execute(
        """SELECT AVG(CASE WHEN gen_tps > 0 THEN gen_tps END),
                  AVG(CASE WHEN prompt_tps > 0 THEN prompt_tps END),
                  AVG(ppt_w), MAX(edge_c)
           FROM run_telemetry WHERE run_id = ?""",
        (rid,),
    ).fetchone()
    avg_gen = speed.get("gen_tps_median")
    if avg_gen is None and trow and trow[0] is not None:
        avg_gen = round(trow[0], 2)
    avg_pp = speed.get("prompt_tps_median")
    if avg_pp is None and trow and trow[1] is not None:
        avg_pp = round(trow[1], 2)
    med_ppt = round(trow[2], 1) if trow and trow[2] is not None else None
    max_edge = round(trow[3], 1) if trow and trow[3] is not None else None

    conn.execute(
        """INSERT OR REPLACE INTO runs(
            run_id, attempt, benchmark, title, harness, model_raw, canonical_model, preset, host,
            engine_name, engine_backend, engine_commit, status, phase, started_at, updated_at,
            wall_s, elapsed_s, budget_s, complete_s, completed, dnf_reason, podman_exit,
            resumes_count, continued_from, prompt_file_sha256, assembled_prompt_sha256,
            score_got, score_of, score_pct, tokens_in, tokens_out, avg_gen_tps, avg_prompt_tps,
            median_ppt_w, max_edge_c, sealed, has_workspace, storage_dir, source_origin
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            rid, int(attempt), bench_id, bench_id, st.get("harness") or (rc.get("harness") or {}).get("name"),
            model_raw, canonical_model_id(model_raw), preset, st.get("host") or rc.get("host"),
            eng.get("name"), eng.get("backend"), eng.get("commit"), status, st.get("phase") or status,
            st.get("started") or rc.get("started"), st.get("updated") or rc.get("ended"),
            timing.get("wall_s") or st.get("wall_s"), st.get("elapsed_s"),
            timing.get("budget_s") or st.get("budget_s"), timing.get("complete_s") or st.get("complete_s"),
            1 if timing.get("completed") else 0, timing.get("dnf_reason"), rc.get("podman_exit"),
            resumes_cnt, cont, prompt_hashes.get(bench_id), (rc.get("prompt") or {}).get("sha256"),
            got, of, pct, (rc.get("tokens") or {}).get("in") or st.get("tokens_in"),
            (rc.get("tokens") or {}).get("out") or st.get("tokens_out"),
            avg_gen, avg_pp, med_ppt, max_edge,
            1 if sealed is True else (0 if sealed is False else None),
            1 if (run_path / "workspace.tar.gz").is_file() else 0,
            str(storage_dir or run_path), str(source_origin or run_path.parent),
        ),
    )
    pm = postmortem.diagnose_run(run_path, status, state=st, receipt=rc, score=sc)
    if pm:
        conn.execute(
            """INSERT OR REPLACE INTO postmortems(run_id, category, summary, lesson, action_item, source, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (rid, pm.get("category"), pm.get("summary"), pm.get("lesson") or "",
             pm.get("action_item") or pm.get("recommendation") or "", pm.get("source") or "auto",
             pm.get("updated_at") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")),
        )
    return True


def index_run(run_dir, attempt=1, data_dir=None):
    """Index a single completed or failed run folder immediately into lab.sqlite (called by runner/session.py)."""
    run_path = Path(run_dir)
    prompt_hashes = _prompt_hashes_by_benchmark()
    with _db_lock:
        conn = connect(data_dir)
        try:
            ok = _index_one_run(conn, run_path, attempt, prompt_hashes)
            conn.commit()
            return ok
        finally:
            conn.close()


def migrate_all(statuses=None, data_dir=None, copy_files=True):
    import lab_intel
    import runs_view

    base = Path(data_dir) if data_dir else DATA_DIR
    prompt_hashes = _prompt_hashes_by_benchmark()
    counts = {"runs": 0, "matrices": 0, "receipts": 0, "captures": 0, "sweeps": 0, "postmortems": 0}

    with _db_lock:
        conn = connect(base)
        try:
            seen_runs = {}
            for src_dir in _discover_run_sources():
                for item in sorted(src_dir.iterdir()):
                    if item.is_symlink():
                        continue
                    if item.is_file() and item.name.startswith("matrix-") and item.suffix == ".json":
                        data = runs_view.read_json(item)
                        if data and data.get("id"):
                            if copy_files and src_dir != base / "runs":
                                _copy_if_missing_or_newer(item, base / "runs" / item.name)
                            conn.execute(
                                "INSERT OR REPLACE INTO matrices(matrix_id, total, done, failed, updated, spec_json) VALUES (?, ?, ?, ?, ?, ?)",
                                (data["id"], data.get("total"), data.get("done"), data.get("failed"), data.get("updated"), json.dumps(data)),
                            )
                            counts["matrices"] += 1
                    elif item.is_dir() and runs_view.RUN_ID.match(item.name) and not item.name.startswith("matrix-") and item.name != "play":
                        st = runs_view.read_json(item / "state.json")
                        if not st:
                            continue
                        rid = item.name
                        prev = seen_runs.get(rid)
                        if prev is None or (st.get("updated") or 0) > (prev[1].get("updated") or 0):
                            seen_runs[rid] = (item, st, str(src_dir))

            for rid, (src_path, _, src_origin) in seen_runs.items():
                dest_dir = base / "runs" / rid
                if copy_files and src_path.resolve() != dest_dir.resolve():
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    for fname in ("state.json", "receipt.json", "score.json", "score.log", "transcript.jsonl",
                                  "workspace.tar.gz", "network.log", "model_stream.jsonl", "SEALED.sha256"):
                        _copy_if_missing_or_newer(src_path / fname, dest_dir / fname)
                if _index_one_run(conn, src_path, 1, prompt_hashes, dest_dir if copy_files else src_path, src_origin):
                    counts["runs"] += 1
                    counts["postmortems"] += 1

            for art_dir in (ROOT / "artifacts", Path.home() / "projects" / "aibenchmarksuite" / "artifacts"):
                if not art_dir.is_dir():
                    continue
                for p in sorted(art_dir.glob("*.json")):
                    if p.is_symlink():
                        continue
                    try:
                        rec = json.loads(p.read_text())
                    except (OSError, ValueError):
                        continue
                    if not isinstance(rec, dict) or not rec.get("id"):
                        continue
                    if copy_files:
                        _copy_if_missing_or_newer(p, base / "artifacts" / p.name)
                    eng = rec.get("engine") if isinstance(rec.get("engine"), dict) else {}
                    conn.execute(
                        """INSERT OR REPLACE INTO captures(
                            artifact_id, kind, benchmark, host, selected_model, returned_model,
                            engine_name, engine_backend, prompt_sha256, prompt_per_second,
                            predicted_per_second, prompt_n, predicted_n, ppt_w, edge_c, saved_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (rec["id"], rec.get("kind"), rec.get("benchmark"), rec.get("host"),
                         rec.get("selected_model"), rec.get("returned_model"), eng.get("name"), eng.get("backend"),
                         rec.get("prompt_sha256"), rec.get("prompt_per_second"), rec.get("predicted_per_second"),
                         rec.get("prompt_n"), rec.get("predicted_n"), rec.get("ppt_w"), rec.get("edge_c"), rec.get("saved_at")),
                    )
                    counts["captures"] += 1

            for rc_dir in (ROOT / "receipts", Path.home() / "projects" / "aibenchmarksuite" / "receipts"):
                if not rc_dir.is_dir():
                    continue
                for p in sorted(rc_dir.glob("*.json")):
                    if p.is_symlink():
                        continue
                    try:
                        rec = json.loads(p.read_text())
                    except (OSError, ValueError):
                        continue
                    if not isinstance(rec, dict) or not rec.get("id"):
                        continue
                    if copy_files:
                        _copy_if_missing_or_newer(p, base / "receipts" / p.name)
                    conn.execute(
                        "INSERT OR REPLACE INTO routing_receipts(receipt_id, benchmark, host, selected_model, returned_model, prompt_sha256, saved_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (rec["id"], rec.get("benchmark"), rec.get("host"), rec.get("selected_model"),
                         rec.get("returned_model"), rec.get("prompt_sha256"), rec.get("saved_at")),
                    )
                    counts["receipts"] += 1

            for s in lab_intel.load_sweep_benchmarks(statuses or []):
                conn.execute(
                    """INSERT OR REPLACE INTO sweeps(
                        sweep_id, protocol, evidence_tier, host, model, canonical_model, engine, backend,
                        decode_0k, decode_8k, decode_prose, decode_drop_pct, prefill_512, prefill_8k,
                        prefill_32k, ttft_s, power_w, measured_date, source_label
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (s["id"], s.get("protocol"), s.get("evidence"), s.get("host"), s.get("model"),
                     canonical_model_id(s.get("model")), s.get("engine"), s.get("backend"),
                     s.get("decode_0k"), s.get("decode_8k"), s.get("decode_prose"), s.get("decode_drop_pct"),
                     s.get("prefill_512"), s.get("prefill_8k"), s.get("prefill_32k"),
                     s.get("ttft_s"), s.get("power_w"), s.get("date"), s.get("source_label")),
                )
                counts["sweeps"] += 1

            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('last_sync_at', ?)",
                         (datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),))
            conn.commit()
        finally:
            conn.close()
    return {"ok": True, "data_dir": str(base), "db_path": str(base / "lab.sqlite"), "counts": counts}


def query_joined(model=None, benchmark=None, engine=None, limit=200, data_dir=None, offset=0):
    limit, offset = int(limit), int(offset)
    if not 1 <= limit <= 201 or not 0 <= offset <= 100000:
        raise ValueError("Invalid history page.")
    with _db_lock:
        conn = connect(data_dir)
        try:
            where, params = [], []
            if model:
                where.append("(r.canonical_model LIKE ? OR r.preset LIKE ?)")
                params.extend([f"%{model.lower()}%", f"%{model.lower()}%"])
            if benchmark:
                where.append("r.benchmark = ?")
                params.append(benchmark)
            if engine:
                where.append("LOWER(COALESCE(r.engine_name, '')) LIKE ?")
                params.append(f"%{engine.lower()}%")
            clause = ("WHERE " + " AND ".join(where)) if where else ""
            rows = conn.execute(
                f"""SELECT r.*, p.category AS pm_category, p.summary AS pm_summary,
                           p.lesson AS pm_lesson, p.action_item AS pm_action, p.source AS pm_source
                    FROM runs r
                    LEFT JOIN postmortems p ON p.run_id = r.run_id
                    {clause}
                    ORDER BY COALESCE(r.score_pct, -1) DESC, COALESCE(r.updated_at, 0) DESC, r.run_id ASC, r.attempt ASC
                    LIMIT ? OFFSET ?""",
                (*params, limit, offset),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def run_telemetry(run_id, data_dir=None, max_points=600):
    """Return time-ordered, evenly sampled stored points for the exact run ID."""
    if not isinstance(run_id, str) or not run_id or len(run_id) > 151:
        raise ValueError("Invalid run ID.")
    if not 2 <= max_points <= 2000:
        raise ValueError("Invalid telemetry limit.")
    with _db_lock:
        conn = connect(data_dir)
        try:
            count = conn.execute("SELECT COUNT(*) FROM run_telemetry WHERE run_id = ?", (run_id,)).fetchone()[0]
            step = max(1, (count + max_points - 2) // (max_points - 1))
            rows = conn.execute("""SELECT host, ts, ppt_w, edge_c, gtt_used_gib, gtt_total_gib,
                ram_used_gib, ram_total_gib, cpu_pct FROM (
                  SELECT *, ROW_NUMBER() OVER (ORDER BY ts, id) AS n
                  FROM run_telemetry WHERE run_id = ?
                ) WHERE (n - 1) % ? = 0 OR n = ? ORDER BY ts, id""", (run_id, step, count)).fetchall()
            return {"total": count, "points": [dict(row) for row in rows]}
        finally:
            conn.close()


def summary_stats(data_dir=None):
    base = Path(data_dir) if data_dir else DATA_DIR
    db = base / "lab.sqlite"
    if not db.is_file():
        return {"initialized": False, "data_dir": str(base)}
    with _db_lock:
        conn = connect(base)
        try:
            c = lambda q: conn.execute(q).fetchone()[0]
            meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
            return {
                "initialized": True, "data_dir": str(base), "db_kb": round(db.stat().st_size / 1024.0, 1),
                "runs": c("SELECT COUNT(*) FROM runs"), "scored_runs": c("SELECT COUNT(*) FROM runs WHERE score_got IS NOT NULL"),
                "telemetry_points": c("SELECT COUNT(*) FROM run_telemetry"), "sweeps": c("SELECT COUNT(*) FROM sweeps"),
                "captures": c("SELECT COUNT(*) FROM captures"), "receipts": c("SELECT COUNT(*) FROM routing_receipts"),
                "postmortems": c("SELECT COUNT(*) FROM postmortems"),
                "last_sync_at": meta.get("last_sync_at"), "last_nas_backup": meta.get("last_nas_backup"),
            }
        finally:
            conn.close()


def backup_to_nas(dry_run=False, data_dir=None, backup_root=None):
    """Create a dated immutable snapshot using rsync --link-dest (never --delete of backup history; keeps newest 14)."""
    base = Path(data_dir) if data_dir else DATA_DIR
    root = Path(backup_root) if backup_root else NAS_BACKUP_ROOT
    if backup_root is None and not Path("/Volumes/nas").is_dir():
        raise OSError("/Volumes/nas is not mounted on this Mac.")
    snaps_dir = root / "snapshots"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%SZ")
    target = snaps_dir / stamp
    existing = sorted([p for p in snaps_dir.iterdir() if p.is_dir()], key=lambda p: p.name) if snaps_dir.is_dir() else []
    link_dest = ["--link-dest", str(existing[-1])] if existing else []

    if dry_run:
        return {"ok": True, "dry_run": True, "target": str(target), "link_dest": str(existing[-1]) if existing else None}

    snaps_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(["rsync", "-a", *link_dest, f"{base}/", f"{target}/"], capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip()[-400:])

    # Prune oldest snapshots beyond MAX_SNAPSHOTS (never touches the brand-new snapshot)
    all_snaps = sorted([p for p in snaps_dir.iterdir() if p.is_dir()], key=lambda p: p.name)
    for old in all_snaps[:-MAX_SNAPSHOTS]:
        shutil.rmtree(old, ignore_errors=True)

    with _db_lock:
        conn = connect(base)
        try:
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('last_nas_backup', ?)",
                         (datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),))
            conn.commit()
        finally:
            conn.close()
    return {"ok": True, "dry_run": False, "target": str(target), "snapshots_kept": min(len(all_snaps), MAX_SNAPSHOTS)}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Canonical ~/bench-data + SQLite WAL store for Local AI Lab.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    sub.add_parser("stats")
    p_q = sub.add_parser("query")
    p_q.add_argument("--model")
    p_q.add_argument("--benchmark")
    p_q.add_argument("--engine")
    p_b = sub.add_parser("backup-nas")
    p_b.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.cmd == "migrate":
        print(json.dumps(migrate_all(), indent=2))
    elif args.cmd == "stats":
        print(json.dumps(summary_stats(), indent=2))
    elif args.cmd == "query":
        print(json.dumps(query_joined(args.model, args.benchmark, args.engine), indent=2))
    elif args.cmd == "backup-nas":
        print(json.dumps(backup_to_nas(dry_run=args.dry_run), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
