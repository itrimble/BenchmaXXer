#!/usr/bin/env python3
"""wt_logsum.py NAME RUNS_DIR: summarise a Halogen run's startup + serve logs into RUNS_DIR/NAME.logsum.json and one
ledger line (kind "halogen_log"): host memory left at start, compaction stalls reserving the pool, lookup-table read
times, GPU-queue eviction time, and per-request drafting (commit per round, t/s) from the serve_api lines.
Also: wt_logsum.py fail NAME RUNS_DIR STAGE DETAIL   (a failed attempt's ledger line, kind "failure")."""
import json, os, re, statistics, sys, time


def fail(name, d, stage, detail):
    with open(os.path.join(d, "ledger.jsonl"), "a") as f:
        f.write(json.dumps({"name": name, "kind": "failure", "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                            "stage": stage, "detail": detail[:500], "ok": False}) + "\n")


def main(name, d):
    st = open(os.path.join(d, name + ".startup.log"), errors="replace").read() if os.path.exists(os.path.join(d, name + ".startup.log")) else ""
    sv = open(os.path.join(d, name + ".serve.log"), errors="replace").read() if os.path.exists(os.path.join(d, name + ".serve.log")) else st
    out = {"name": name, "kind": "halogen_log"}
    m = re.search(r"host memory left for everything else: (\d+) contiguous 2 MiB blocks \(([\d.]+) GiB", sv)
    if m:
        out["host_left_blocks"], out["host_left_gib"] = int(m.group(1)), float(m.group(2))
    m = re.search(r"KV pool reserved: .*?(\d+) compaction stalls during that step \((\d+) failed\)", sv)
    if m:
        out["pool_compaction_stalls"], out["pool_compaction_failed"] = int(m.group(1)), int(m.group(2))
    m = re.search(r"WARNING ([\d.]+) GiB of host RAM is in use before this server starts", sv)
    if m:
        out["ram_in_use_before_gib"] = float(m.group(1))
    m = re.search(r"kv pool: (\d+) positions", sv)
    if m:
        out["pool_positions"] = int(m.group(1))
    out["lookup_table_reads_s"] = [float(x) for x in re.findall(r"lookup table: .*? took ([\d.]+) s", sv)]
    ev = [float(x) for x in re.findall(r"GPU queues evicted ([\d.]+) ms", sv)]
    out["gpu_queues_evicted_ms_total"], out["gpu_queues_evicted_events"] = round(sum(ev), 1), len(ev)
    reqs = re.findall(r"serve_api: (\w+) (\d+) tok in ([\d.]+)s = ([\d.]+) t/s \| (?:(\d+) rounds, commit ([\d.]+)/round)?", sv)
    commits = [float(r[5]) for r in reqs if r[5]]
    out["requests"] = len(reqs)
    out["commit_per_round_med"] = round(statistics.median(commits), 2) if commits else None
    out["drafters_seen"] = sorted({r[0] for r in reqs})
    m = re.search(r"startup \[\s*([\d.]+) s\] model ready", sv)
    if m:
        out["engine_ready_s"] = float(m.group(1))
    json.dump(out, open(os.path.join(d, name + ".logsum.json"), "w"), indent=1)
    with open(os.path.join(d, "ledger.jsonl"), "a") as f:
        f.write(json.dumps(out) + "\n")
    print(json.dumps(out))


if __name__ == "__main__":
    if sys.argv[1] == "fail":
        fail(*sys.argv[2:6])
    else:
        main(sys.argv[1], sys.argv[2])
