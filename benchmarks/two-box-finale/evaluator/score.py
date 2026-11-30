#!/usr/bin/env python3
"""Hidden scorer for benchmarks/two-box-finale (evaluator-only).

Usage: score.py WORKSPACE --fixture FIXTURE_DIR [--out score.json] [--timeout S] [--image IMAGE | --unsafe-local]
Runs the candidate's batch runner on the hidden job list in four ways (one worker, two workers, two workers with one
worker SIGKILLed mid-job, two workers with the whole runner killed and restarted), validates every artifact against
the fixture with ffmpeg inside the sandbox image, and scores the scripted 80 of 100 points (queue view 10 and
evidence 10 are manual).
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import benchlib as bl  # noqa: E402

JOBS = HERE / "inputs" / "jobs_hidden.json"
EXT = {"poster": "png", "transcode": "mp4", "caption": "mp4"}


def artifact_id(job, fixture):
    canon = json.dumps(job, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    src = hashlib.sha256((Path(fixture) / job["input"]).read_bytes()).hexdigest()
    return hashlib.sha256((canon + "\n" + src).encode()).hexdigest()[:16]


def gray(ws, path, at=None):
    argv = ["ffmpeg", "-v", "error"] + (["-ss", str(at)] if at is not None else []) + \
           ["-i", str(path), "-frames:v", "1", "-vf", "scale=32:18:flags=area,format=gray", "-f", "rawvideo", "-"]
    code, out, _ = bl.tool(ws, argv)
    return out if code == 0 and len(out) == 576 else None


def diff(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / 576 if a and b else 999


def parse_srt(text):
    import re
    cues = []
    for m in re.finditer(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)\s*\n(.*?)(?:\n\s*\n|\Z)", text.replace("\r\n", "\n"), re.S):
        g = [int(x) for x in m.groups()[:8]]
        cues.append((g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000, g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000,
                     " ".join(m.group(9).split())))
    return cues


def validate(ws, out, jobs, ids, refs):
    """Per-job validity plus duplicate/leftover findings for one OUT_DIR."""
    res, problems = {}, []
    art = out / "artifacts"
    try:
        bl.check_path(ws, art)
        names = sorted(p.name for p in art.iterdir()) if art.is_dir() else []
    except OSError as e:
        return {}, [str(e)]
    want = {f"{ids[j['id']]}.{EXT[j['type']]}": j for j in jobs}
    extra = [n for n in names if n not in want]
    if extra:
        problems.append(f"unexpected files in artifacts/: {extra[:5]}")
    tmpdir = out / "tmp"
    if tmpdir.is_dir() and any(tmpdir.iterdir()):
        problems.append("tmp/ not empty")
    for name, job in want.items():
        path, ok, why = art / name, False, ""
        try:
            data = bl.safe_read(ws, path, binary=True)
        except OSError as e:
            res[job["id"]] = {"ok": False, "why": f"missing: {e}"[:120]}
            continue
        if job["type"] == "poster":
            if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
                w, h = struct.unpack(">II", data[16:24])
                d = diff(gray(ws, path), refs[job["id"]])
                ok, why = (w, h) == (640, 360) and d <= 12, f"{w}x{h}, diff {d:.1f}"
            else:
                why = "not a PNG"
        else:
            probe = bl.ffprobe(ws, path) or {}
            st = probe.get("streams", [])
            v = next((s for s in st if s.get("codec_type") == "video"), {})
            a = next((s for s in st if s.get("codec_type") == "audio"), {})
            dur = float(probe.get("format", {}).get("duration", 0) or 0)
            seg = job["out_s"] - job["in_s"]
            d = diff(gray(ws, path), refs[job["id"]])
            ok = (v.get("codec_name") == "h264" and (v.get("width"), v.get("height")) == (854, 480) and a.get("codec_name") == "aac"
                  and str(a.get("sample_rate")) == "48000" and a.get("channels") == 2 and abs(dur - seg) <= 0.05 and d <= 12)
            why = f"{v.get('codec_name')} {v.get('width')}x{v.get('height')} {a.get('codec_name')} {dur:.3f}s/{seg:.3f}s diff {d:.1f}"
            if job["type"] == "caption":
                code, sub, _ = bl.tool(ws, ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:s:0", "-f", "srt", "-"])
                got = parse_srt(sub.decode("utf-8", "replace")) if code == 0 else []
                cues = [(c["start_s"], c["end_s"], c["text"]) for c in job["cues"]]
                sub_ok = len(got) == len(cues) and all(abs(g[0] - c[0]) <= 0.05 and abs(g[1] - c[1]) <= 0.05 and g[2] == c[2]
                                                         for g, c in zip(got, cues))
                ok, why = ok and sub_ok, why + f", cues {len(got)}/{len(cues)}{'' if sub_ok else ' mismatch'}"
        res[job["id"]] = {"ok": ok, "why": why}
    return res, problems


def trace(ws, out):
    try:
        lines = bl.safe_read(ws, out / "trace.jsonl").splitlines()
    except OSError:
        return []
    ev = []
    for line in lines:
        try:
            e = json.loads(line)
            if isinstance(e, dict):
                ev.append(e)
        except ValueError:
            pass
    return ev


def summary(res, problems):
    return {"valid": sum(r["ok"] for r in res.values()), "of": len(res), "problems": problems,
            "invalid": {k: r["why"] for k, r in res.items() if not r["ok"]}}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    bl.add_args(ap)
    ap.add_argument("--fixture", required=True)
    a = ap.parse_args()
    report = {"benchmark": "two-box-finale", "checks": {}, "points": {}, "manual": {"queue_view": 10, "evidence": 10}}
    refusal = bl.configure(a)
    if refusal:
        report["error"], report["scripted_total_of_80"] = refusal, 0
        bl.finish(report, {}, a.workspace, a.out)
        return
    jobs = json.loads(JOBS.read_text())["jobs"]
    ids = {j["id"]: artifact_id(j, a.fixture) for j in jobs}
    C = report["checks"]
    with tempfile.TemporaryDirectory(prefix="box-score-") as tmp:
        ws = bl.copy_workspace(a.workspace, tmp)
        shutil.rmtree(ws / "fixture", ignore_errors=True)
        shutil.copytree(a.fixture, ws / "fixture")
        fx, root = ws / "fixture", ws / ".bench-out"
        refs = {j["id"]: gray(ws, fx / j["input"], j.get("at_s", j.get("in_s"))) for j in jobs}
        code, log = bl.run(ws, ["build"], a.timeout * 2)
        tcode, tlog = bl.run(ws, ["test"], a.timeout * 2)
        C["build"], C["test"] = {"pass": code == 0, "log": log[-500:]}, {"pass": tcode == 0, "log": tlog[-300:]}

        def batch(out, workers):
            return ["batch", str(JOBS), str(fx), str(out), "--workers", str(workers)]
        walls, runs = {}, {}
        for mode, w in (("single", 1), ("dual", 2)):
            out = root / mode
            t0 = time.monotonic()
            rc, log = bl.run(ws, batch(out, w), a.timeout, inputs=[JOBS])
            walls[mode] = time.monotonic() - t0
            res, probs = validate(ws, out, jobs, ids, refs)
            runs[mode] = (res, probs, trace(ws, out))
            C[mode] = {"exit": rc, "wall_s": round(walls[mode], 2), **summary(res, probs), "log": log[-300:]}
        # idempotent re-run on the finished dual output: nothing may start again
        rc, _ = bl.run(ws, batch(root / "dual", 2), a.timeout, inputs=[JOBS])
        ev = trace(ws, root / "dual")
        rerun_ok = rc == 0 and sum(e.get("event") == "start" for e in ev) == sum(e.get("event") == "start" for e in runs["dual"][2])
        C["rerun_noop"] = rerun_ok
        # worker kill: SIGKILL w2 during its third job
        killed = None
        for attempt in range(2):
            out = root / f"wkill{attempt}"
            bg = bl.Background(ws, batch(out, 2), inputs=[JOBS])
            deadline, kill_t = time.monotonic() + a.timeout, None
            while time.monotonic() < deadline and bg.proc.poll() is None:
                ev = [e for e in trace(ws, out) if e.get("worker") == "w2"]
                done = sum(e.get("event") == "done" for e in ev)
                if ev and ev[-1].get("event") == "start" and done >= 2:
                    try:
                        pid = bl.safe_read(ws, out / "workers" / "w2.pid").strip()
                        if bg.kill_pid(pid):
                            killed, kill_t = ev[-1].get("job"), time.time()
                            break
                    except (OSError, ValueError):
                        pass
                time.sleep(0.05)
            rc = bg.wait(a.timeout)
            ev = trace(ws, out)
            # the kill counts only if that job had not finished before it
            if killed and not any(e.get("event") == "done" and e.get("job") == killed and e.get("t", 0) < kill_t - 0.05 for e in ev):
                break
            killed = None
        res, probs = validate(ws, out, jobs, ids, refs)
        dones = [e for e in ev if e.get("event") == "done"]
        once = all(sum(e.get("job") == j["id"] for e in dones) == 1 for j in jobs)
        retried = bool(killed) and sum(e.get("event") == "start" and e.get("job") == killed for e in ev) >= 2 and \
            any(e.get("event") == "done" and e.get("job") == killed for e in ev)
        respawn = bool(killed) and any(e.get("event") == "worker_start" and e.get("worker") == "w2" and e.get("t", 0) >= kill_t - 0.05 for e in ev)
        wk = {"killed_job": killed, "exit": rc, **summary(res, probs), "done_once": once, "retried": retried, "respawned": respawn}
        C["worker_kill"] = wk
        # runner kill: stop everything after 8 finished jobs, then run the same command again
        out = root / "rkill"
        bg = bl.Background(ws, batch(out, 2), inputs=[JOBS])
        deadline, before, kill_t = time.monotonic() + a.timeout, set(), None
        while time.monotonic() < deadline and bg.proc.poll() is None:
            before = {e.get("job") for e in trace(ws, out) if e.get("event") == "done"}
            if len(before) >= 8:
                bg.kill_all()
                kill_t = time.time()
                break
            time.sleep(0.05)
        bg.wait(60)
        rc, _ = bl.run(ws, batch(out, 2), a.timeout, inputs=[JOBS])
        ev = trace(ws, out)
        res_r, probs_r = validate(ws, out, jobs, ids, refs)
        redone = sorted(j for j in before if any(e.get("event") == "start" and e.get("job") == j and e.get("t", 0) > (kill_t or 0) for e in ev))
        rk = {"killed_after": len(before), "exit": rc, **summary(res_r, probs_r), "redone": redone,
              "done_once": all(sum(e.get("event") == "done" and e.get("job") == j["id"] for e in ev) == 1 for j in jobs)}
        C["runner_kill"] = rk
        # schema of trace and manifest (dual run)
        man = bl.safe_json(ws, root / "dual" / "manifest.json") or {}
        mj = {x.get("id"): x for x in man.get("jobs", []) if isinstance(x, dict)}
        schema = (len(mj) == len(jobs) and all(mj.get(j["id"], {}).get("artifact_id") == ids[j["id"]] and mj[j["id"]].get("status") == "done"
                                               and isinstance(mj[j["id"]].get("attempts"), int) and mj[j["id"]].get("worker") in ("w1", "w2") for j in jobs)
                  and isinstance(man.get("makespan_s"), (int, float))
                  and all(isinstance(e.get("t"), (int, float)) for e in runs["dual"][2]) and len(runs["dual"][2]) >= 2 * len(jobs))
        C["schema_ok"] = schema
        n = len(jobs)
        sv, dv = C["single"]["valid"], C["dual"]["valid"]
        ids_ok = sv == n and dv == n and wk["valid"] == n and rk["valid"] == n
        clean = all(not x for x in (runs["single"][1], runs["dual"][1], probs, probs_r))
        speed = walls["single"] / walls["dual"] if walls["dual"] > 0 and dv == n and sv == n else 0.0
        C["speedup"] = round(speed, 3)
        report["points"] = {
            "dual-mode artifacts valid (20)": round(20 * dv / n, 1),
            "single-mode artifacts valid (8)": round(8 * sv / n, 1),
            "stable artifact IDs (8)": 8 if ids_ok else 0,
            "no duplicates or leftovers (6)": 6 if clean else 0,
            "worker kill recovery (12)": round(4 * wk["valid"] / n + 4 * (retried and once) + 2 * (not probs and once) + 2 * respawn, 1),
            "makespan two vs one (6)": round(6 * max(0.0, min(1.0, (speed - 1.1) / 0.5)), 1),
            "runner kill and resume (10)": round(4 * rk["valid"] / n + 4 * (not redone and kill_t is not None) + 2 * (rk["done_once"] and not probs_r), 1),
            "trace and manifest (4)": 4 if schema else 0,
            "re-run is a no-op (4)": 4 if rerun_ok else 0,
            "build and test (2)": (code == 0) + (tcode == 0),
        }
        report["scripted_total_of_80"] = round(sum(report["points"].values()), 1)
        observed = {"single-mode": sv == n, "two-worker-mode": dv == n, "stable-ids": ids_ok, "no-duplicates": clean and once,
                    "worker-interruption": retried and once and wk["valid"] == n, "resume": not redone and rk["valid"] == n,
                    "makespan": speed >= 1.3}
    bl.finish(report, observed, a.workspace, a.out)


if __name__ == "__main__":
    main()
