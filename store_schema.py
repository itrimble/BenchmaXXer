"""SQLite schema & atomic JSON writer for canonical ~/bench-data store."""
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading

DATA_DIR = Path(os.environ.get("BENCH_DATA_DIR") or (Path.home() / "bench-data")).expanduser()
_init_lock = threading.Lock()
_initialized_dbs = set()

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT NOT NULL,
    attempt INTEGER NOT NULL DEFAULT 1,
    benchmark TEXT,
    title TEXT,
    harness TEXT,
    model_raw TEXT,
    canonical_model TEXT,
    preset TEXT,
    host TEXT,
    engine_name TEXT,
    engine_backend TEXT,
    engine_commit TEXT,
    status TEXT,
    phase TEXT,
    started_at REAL,
    updated_at REAL,
    wall_s REAL,
    elapsed_s REAL,
    budget_s REAL,
    complete_s REAL,
    completed INTEGER,
    dnf_reason TEXT,
    podman_exit INTEGER,
    resumes_count INTEGER,
    continued_from TEXT,
    prompt_file_sha256 TEXT,
    assembled_prompt_sha256 TEXT,
    score_got REAL,
    score_of REAL,
    score_pct REAL,
    tokens_in INTEGER,
    tokens_out INTEGER,
    avg_gen_tps REAL,
    avg_prompt_tps REAL,
    median_ppt_w REAL,
    max_edge_c REAL,
    sealed INTEGER,
    has_workspace INTEGER,
    storage_dir TEXT,
    source_origin TEXT,
    PRIMARY KEY (run_id, attempt)
);
CREATE INDEX IF NOT EXISTS idx_runs_model_bench ON runs(canonical_model, benchmark);
CREATE INDEX IF NOT EXISTS idx_runs_updated ON runs(updated_at DESC);

CREATE TABLE IF NOT EXISTS run_telemetry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    host TEXT NOT NULL,
    ts REAL NOT NULL,
    ppt_w REAL,
    edge_c REAL,
    gtt_used_gib REAL,
    gtt_total_gib REAL,
    ram_used_gib REAL,
    ram_total_gib REAL,
    disk_free_gib REAL,
    disk_pct REAL,
    cpu_pct REAL,
    gen_tps REAL,
    prompt_tps REAL,
    kv_pct REAL,
    tb_rx_mbps REAL,
    tb_tx_mbps REAL,
    tb_rtt_us REAL
);
CREATE INDEX IF NOT EXISTS idx_tele_host_ts ON run_telemetry(host, ts DESC);
CREATE INDEX IF NOT EXISTS idx_tele_run_ts ON run_telemetry(run_id, ts ASC);

CREATE TABLE IF NOT EXISTS sweeps (
    sweep_id TEXT PRIMARY KEY,
    protocol TEXT,
    evidence_tier TEXT,
    host TEXT,
    model TEXT,
    canonical_model TEXT,
    engine TEXT,
    backend TEXT,
    decode_0k REAL,
    decode_8k REAL,
    decode_prose REAL,
    decode_drop_pct REAL,
    prefill_512 REAL,
    prefill_8k REAL,
    prefill_32k REAL,
    ttft_s REAL,
    power_w REAL,
    measured_date TEXT,
    source_label TEXT
);
CREATE INDEX IF NOT EXISTS idx_sweeps_model ON sweeps(canonical_model);

CREATE TABLE IF NOT EXISTS postmortems (
    run_id TEXT PRIMARY KEY,
    category TEXT,
    summary TEXT,
    lesson TEXT,
    action_item TEXT,
    source TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS captures (
    artifact_id TEXT PRIMARY KEY,
    kind TEXT,
    benchmark TEXT,
    host TEXT,
    selected_model TEXT,
    returned_model TEXT,
    engine_name TEXT,
    engine_backend TEXT,
    prompt_sha256 TEXT,
    prompt_per_second REAL,
    predicted_per_second REAL,
    prompt_n INTEGER,
    predicted_n INTEGER,
    ppt_w REAL,
    edge_c REAL,
    saved_at TEXT
);

CREATE TABLE IF NOT EXISTS routing_receipts (
    receipt_id TEXT PRIMARY KEY,
    benchmark TEXT,
    host TEXT,
    selected_model TEXT,
    returned_model TEXT,
    prompt_sha256 TEXT,
    saved_at TEXT
);

CREATE TABLE IF NOT EXISTS matrices (
    matrix_id TEXT PRIMARY KEY,
    total INTEGER,
    done INTEGER,
    failed INTEGER,
    updated REAL,
    spec_json TEXT
);
"""


def atomic_write_json(path, obj):
    """Write JSON atomically with unique mkstemp + fsync + os.replace (never collides across processes)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError(f"Refusing to write through symlink: {path}")
    data = (json.dumps(obj, indent=2) + "\n").encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def connect(data_dir=None):
    """Connect to lab.sqlite, running SCHEMA_SQL only once per database path per process."""
    base = Path(data_dir) if data_dir else DATA_DIR
    db_file = base / "lab.sqlite"
    key = str(db_file.resolve()) if db_file.exists() else str(db_file)
    need_init = key not in _initialized_dbs or not db_file.is_file()
    if need_init:
        base.mkdir(parents=True, exist_ok=True)
        for sub in ("runs", "artifacts", "receipts", "postmortems", "exports"):
            (base / sub).mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_file), timeout=15.0)
    conn.row_factory = sqlite3.Row
    if need_init:
        with _init_lock:
            conn.executescript(SCHEMA_SQL)
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', '1')")
            conn.commit()
            _initialized_dbs.add(str(db_file.resolve()))
    else:
        conn.execute("PRAGMA foreign_keys=ON")
    return conn
