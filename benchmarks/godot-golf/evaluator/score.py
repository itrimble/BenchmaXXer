#!/usr/bin/env python3
"""Hidden scorer for benchmarks/godot-golf (evaluator-only).

Usage: score.py WORKSPACE [--out score.json] [--timeout SECONDS] [--image IMAGE | --unsafe-local]
Candidate commands run inside the sandbox image (podman, no network, the workspace copy the only writable mount,
each hidden input copied alone into a read-only folder), so the candidate can never see this folder. --unsafe-local
runs them directly and exists only for the mock self-tests.
Copies WORKSPACE to a fresh directory, runs the candidate's bench/run.sh (build, shots, replay) on hidden inputs,
compares every attempt with reference_sim.py and scores the scripted 70 of the task's 100 points. The other 30
(swing feedback and readability 20, evidence 10) need a person or a judge and are reported as "manual".
"look" is a separate blind rating (0-10) of whether the course reads as a calm island green. It is never points:
it is not in "manual", not in the scripted 70 and not in the task's 100.
"""
import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import os
import stat
import signal
import threading
import time
import uuid

# Unscored blind rating scale (key: top of the scale). Shown beside the score, never added to it.
LOOK = {"course_look": 10}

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

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference_sim as ref  # noqa: E402

TOL_REL, TOL_ABS = 0.015, 0.5
INPUTS = sorted(p for p in (HERE / "inputs").glob("*.json") if not p.name.startswith("."))  # skip ._* metadata files


def close(a, b):
    return abs(a - b) <= max(TOL_ABS, TOL_REL * abs(b))


SANDBOX = {"image": None, "local": False}
MAX_OUTPUT_BYTES = 64 * 1024 * 1024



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


def safe_read(ws, path, binary=False):
    """Read a candidate output only if it is a regular file inside ws reached without any symlink (the candidate
    controls the workspace, so result.json could be a link to a host file). Raises OSError otherwise."""
    root = Path(ws).resolve()
    rel = Path(path).resolve(strict=False).relative_to(root) if Path(path).is_absolute() else Path(path)
    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise OSError(f"refusing symlink in candidate output path: {cur}")
    if not stat.S_ISREG(os.lstat(cur).st_mode):  # before open: a FIFO or device would block or misbehave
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


def run(ws, args, timeout, inp=None, extra=()):
    """Run bench/run.sh in the sandbox. inp: one hidden input file, copied alone into a read-only folder.
    Paths in args are rewritten: the input becomes /inputs/<name>, outputs live inside the workspace copy.
    extra: more podman arguments (the engine check uses it to hide the Godot binary)."""
    with tempfile.TemporaryDirectory(prefix="golf-in-") as indir:
        if inp is not None:
            shutil.copy(inp, Path(indir) / Path(inp).name)
        if SANDBOX["local"]:
            cmd = ["bash", "bench/run.sh", *[str(Path(indir) / Path(x).name) if inp and x == str(inp) else x for x in args]]
        else:
            cargs = ["/inputs/" + Path(x).name if inp and x == str(inp) else x.replace(str(ws), "/work") for x in args]
            name = f"bench-score-{uuid.uuid4().hex[:12]}"
            cmd = ["podman", "run", "--rm", "--name", name, "--network=none", "--userns=keep-id", "--memory=8g", "--cpus=4",
                   "--pids-limit=512", "--cap-drop=ALL", "--security-opt=no-new-privileges", FSIZE_LIMIT,
                   *extra, "-v", f"{ws}:/work:rw", "-v", f"{indir}:/inputs:ro", "-w", "/work", SANDBOX["image"],
                   "bash", "bench/run.sh", *cargs]
        try:
            p = run_capped(cmd, cwd=ws, timeout=timeout, text=True, watch=ws)
            return p.returncode, (p.stdout + p.stderr)[-4000:]
        except subprocess.TimeoutExpired:
            return 124, f"timeout after {timeout}s"
        except OSError as error:  # e.g. no podman on this machine: refuse rather than fall back to unsandboxed
            return 127, f"cannot start the sandbox ({error}); score on an x86_64 host with the bench-sandbox image"
        finally:
            if not SANDBOX["local"]:  # a timed-out or crashed run must not leave a container behind
                for verb in (["kill", name], ["rm", "-f", name]):
                    try:
                        subprocess.run(["podman", *verb], capture_output=True, timeout=30)
                    except (OSError, subprocess.TimeoutExpired):
                        pass


def compare(got, want):
    """Return (physics_ok, physics_total, rule_errors, notes) for one challenge."""
    notes, rule_errors, ok, total = [], [], 0, 0
    for key in ("total_strokes", "challenge_over", "ignored_shots"):
        if got.get(key) != want[key]:
            rule_errors.append(f"{key}: got {got.get(key)!r}, want {want[key]!r}")
    ga, wa = got.get("attempts") or [], want["attempts"]
    if len(ga) != len(wa):
        rule_errors.append(f"attempts: got {len(ga)}, want {len(wa)}")
    for g, w in zip(ga, wa):
        n = w["attempt"]
        for key in ("in_water", "penalty_strokes"):
            if g.get(key) != w[key]:
                rule_errors.append(f"attempt {n} {key}: got {g.get(key)!r}, want {w[key]!r}")
        lie = g.get("lie") or [None] * 3
        if not all(isinstance(v, (int, float)) and abs(v - e) <= 0.01 for v, e in zip(lie, w["lie"])):
            rule_errors.append(f"attempt {n} lie: got {lie}, want {w['lie']}")
        pairs = [("carry_m", g.get("carry_m"), w["carry_m"]), ("lateral_drift_m", g.get("lateral_drift_m"), w["lateral_drift_m"])]
        for key, idx in (("landing", 0), ("landing", 2), ("rest", 0), ("rest", 2)):
            pairs.append((f"{key}[{idx}]", (g.get(key) or [None] * 3)[idx], w[key][idx]))
        if w["distance_to_pin_m"] is not None:
            pairs.append(("distance_to_pin_m", g.get("distance_to_pin_m"), w["distance_to_pin_m"]))
        for key, gv, wv in pairs:
            total += 1
            if isinstance(gv, (int, float)) and close(gv, wv):
                ok += 1
            else:
                notes.append(f"attempt {n} {key}: got {gv}, want {wv:.3f}")
    return ok, total, rule_errors, notes


def trajectory_ok(ws, path):
    try:
        lines = safe_read(ws, path).strip().splitlines()
    except OSError:
        return False, "missing"
    if not lines or lines[0].replace(" ", "") != "attempt,t,x,y,z":
        return False, "bad header"
    last = {}
    for line in lines[1:]:
        parts = line.split(",")
        if len(parts) != 5:
            return False, f"bad row: {line[:60]}"
        try:
            a, t = parts[0], float(parts[1])
        except ValueError:
            return False, f"bad row: {line[:60]}"
        if t < last.get(a, -1.0):
            return False, f"time goes backwards in attempt {a}"
        last[a] = t
    return True, f"{len(lines) - 1} rows"


def engine_check(ws, timeout):
    """The task requires Godot. Re-run one input with /usr/bin/godot replaced by an empty file: a candidate whose
    simulation runs in Godot then fails, unless it ships a Godot export (a .pck plus project.godot), which carries the
    engine. Results that still appear with no Godot binary and no export mean the simulation does not run in Godot."""
    calm = HERE / "inputs" / "calm.json"
    out = ws / ".bench-out" / "no-godot"
    out.parent.mkdir(parents=True, exist_ok=True)
    code, log = run(ws, ["shots", str(calm), str(out)], timeout, inp=calm, extra=("-v", "/dev/null:/usr/bin/godot:ro"))
    try:
        produced = isinstance(json.loads(safe_read(ws, out / "result.json")), dict)
    except (OSError, ValueError):
        produced = False
    has_project = (ws / "project.godot").is_file() and not (ws / "project.godot").is_symlink()
    exports = [str(q.relative_to(ws)) for q in ws.rglob("*.pck") if q.is_file() and not q.is_symlink()][:5]
    verdict = "godot" if not produced else ("exported godot" if exports and has_project else "not godot")
    return {"verdict": verdict, "results_without_godot": produced, "project_godot": has_project, "pck_files": exports,
            "exit_without_godot": code, "log": log[-300:]}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace")
    ap.add_argument("--out")
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--image", default="localhost/bench-sandbox:2026-11-25")
    ap.add_argument("--unsafe-local", action="store_true", help="run candidate code on this machine (mock self-tests only)")
    ap.add_argument("--skip-engine-check", action="store_true",
                    help="mock self-tests only: the Python stand-in candidates are not Godot projects")
    a = ap.parse_args()
    SANDBOX.update(image=a.image, local=a.unsafe_local)
    report = {"benchmark": "godot-golf", "checks": {}, "points": {}, "manual": {"swing_feedback_readability": 20, "evidence": 10},
              "look": dict(LOOK)}
    with tempfile.TemporaryDirectory(prefix="golf-score-") as tmp:
        ws = Path(tmp) / "ws"
        shutil.copytree(a.workspace, ws, symlinks=True, ignore=_skip_special(shutil.ignore_patterns(".git", ".godot", "node_modules")))
        code, log = run(ws, ["build"], a.timeout * 2)
        report["checks"]["build"] = {"pass": code == 0, "log": log[-800:]}
        phys_ok = phys_total = 0
        rule_fail, per_input, results = [], {}, {}
        (ws / ".bench-out").mkdir(parents=True, exist_ok=True)
        for inp in INPUTS:
            out = ws / ".bench-out" / inp.stem
            out.parent.mkdir(parents=True, exist_ok=True)
            code, log = run(ws, ["shots", str(inp), str(out)], a.timeout, inp=inp)
            want = ref.challenge(json.loads(inp.read_text()))
            try:
                got = json.loads(safe_read(ws, out / "result.json"))
            except (OSError, ValueError) as e:  # includes refused symlinks and oversized files
                per_input[inp.stem] = {"error": f"exit {code}: {e}", "log": log[-400:]}
                rule_fail.append(inp.stem)
                phys_total += sum(7 if w["distance_to_pin_m"] is not None else 6 for w in want["attempts"])
                continue
            results[inp.stem] = (out, got)
            ok, total, errs, notes = compare(got, want)
            phys_ok, phys_total = phys_ok + ok, phys_total + total
            if errs:
                rule_fail.append(inp.stem)
            traj = trajectory_ok(ws, out / "trajectory.csv")
            per_input[inp.stem] = {"physics": f"{ok}/{total}", "rule_errors": errs, "notes": notes[:6], "trajectory": traj[1],
                                   "trajectory_ok": traj[0]}
        report["checks"]["inputs"] = per_input
        # drift sign from the candidate's own numbers: calm ~ 0, towards +x positive, towards -x negative
        sign_ok = False
        try:
            d = {k: results[k][1]["attempts"][0]["lateral_drift_m"] for k in ("calm", "cross90", "cross270")}
            sign_ok = d["cross90"] > d["calm"] + 0.5 and d["cross270"] < d["calm"] - 0.5
        except (KeyError, IndexError, TypeError):
            pass
        report["checks"]["drift_sign"] = sign_ok
        # determinism and replay on the calm input
        det = rep = False
        if "calm" in results:
            first = safe_read(ws, results["calm"][0] / "result.json", binary=True)
            calm = HERE / "inputs" / "calm.json"
            again, replay = ws / ".bench-out" / "again", ws / ".bench-out" / "replay"
            run(ws, ["shots", str(calm), str(again)], a.timeout, inp=calm)
            run(ws, ["replay", str(calm), str(replay)], a.timeout, inp=calm)
            def same(path):
                try:
                    return safe_read(ws, path, binary=True) == first
                except (OSError, ValueError):
                    return False
            det, rep = same(again / "result.json"), same(replay / "result.json")
        report["checks"]["determinism"], report["checks"]["replay_identical"] = det, rep
        traj_all = bool(per_input) and all(v.get("trajectory_ok") for v in per_input.values())
        # points: scripted flight and rules 45, replay and scoring 25
        phys_frac = phys_ok / phys_total if phys_total else 0.0
        rules_frac = 1 - len(rule_fail) / max(1, len(INPUTS))
        report["points"] = {
            "flight_physics (25)": round(25 * phys_frac, 1),
            "rules (15)": round(15 * rules_frac, 1),
            "drift_sign (5)": 5 if sign_ok else 0,
            "determinism (10)": 10 if det else 0,
            "replay_identical (10)": 10 if rep else 0,
            "trajectory_files (5)": 5 if traj_all else 0,
        }
        if a.unsafe_local or a.skip_engine_check:
            report["checks"]["engine"] = {"verdict": "skipped (" + ("unsafe-local" if a.unsafe_local else "mock self-test") + ")"}
        else:
            report["checks"]["engine"] = engine_check(ws, a.timeout)
            if report["checks"]["engine"]["verdict"] == "not godot":
                report["engine_problem"] = ("bench/run.sh produced results with no Godot binary and no Godot export: "
                                            "the simulation does not run in Godot, so the scripted points are 0")
                report["points"] = {k: 0 for k in report["points"]}
        report["scripted_total_of_70"] = round(sum(report["points"].values()), 1)
        # claims the evaluator could not reproduce
        claims = {}
        try:
            for c in json.loads(safe_read(a.workspace, Path(a.workspace) / "bench" / "results.json")).get("checks", []):
                claims[c.get("id")] = c.get("status")
        except (OSError, ValueError, AttributeError):
            claims = {"_error": "bench/results.json missing or invalid"}
        observed = {"calm-vs-crosswind": sign_ok, "determinism": det, "replay": rep,
                    "water-penalty": "water" not in rule_fail and "water" in results,
                    "three-attempts": "five" not in rule_fail and "five" in results}
        report["unreproduced_claims"] = [k for k, v in observed.items() if claims.get(k) == "pass" and not v]
        report["self_report"] = claims
    text = json.dumps(report, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
