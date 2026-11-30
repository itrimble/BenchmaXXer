import hashlib, json, os, signal, subprocess, sys, time
from pathlib import Path
BUG = (Path(__file__).parent / "BUG").exists()
EXT = {"poster": "png", "transcode": "mp4", "caption": "mp4"}

def aid(job, fx):
    canon = json.dumps(job, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    src = hashlib.sha256((fx / job["input"]).read_bytes()).hexdigest()
    return hashlib.sha256((canon + "\n" + src).encode()).hexdigest()[:16]

def main():
    jobs_p, fx, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    nw = int(sys.argv[sys.argv.index("--workers") + 1])
    jobs = json.loads(jobs_p.read_text())["jobs"]
    for d in ("artifacts", "tmp", "workers"): (out / d).mkdir(parents=True, exist_ok=True)
    for f in (out / "tmp").iterdir(): f.unlink()
    tr = open(out / "trace.jsonl", "a")
    def log(**e):
        e["t"] = time.time(); tr.write(json.dumps(e) + "\n"); tr.flush()
    t0 = time.time()
    state = {}
    queue = []
    for j in jobs:
        a = aid(j, fx); path = out / "artifacts" / f"{a}.{EXT[j['type']]}"
        state[j["id"]] = {"job": j, "aid": a, "path": path, "attempts": 0, "worker": None, "status": "pending"}
        if path.exists() and not BUG:
            state[j["id"]]["status"] = "done"; log(event="skip", job=j["id"], artifact=a)
        else:
            queue.append(j["id"])
    cost = lambda i: (state[i]["job"].get("out_s", 0) - state[i]["job"].get("in_s", 0)) or 0.3
    queue.sort(key=cost, reverse=True)
    workers = {}
    def spawn(name, cpu):
        p = subprocess.Popen([sys.executable, str(Path(__file__).parent / "worker.py"), name, str(cpu), str(fx), str(out)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        workers[name] = {"p": p, "job": None, "cpu": cpu}
        log(event="worker_start", worker=name)
    for k in range(nw): spawn(f"w{k+1}", k)
    import selectors
    while queue or any(w["job"] for w in workers.values()):
        for name, w in list(workers.items()):
            if w["p"].poll() is not None:
                log(event="worker_exit", worker=name, code=w["p"].returncode)
                child = out / "workers" / f"{name}.child"
                if child.exists():
                    try: os.kill(int(child.read_text()), signal.SIGKILL)
                    except (OSError, ValueError): pass
                time.sleep(0.2)
                for f in (out / "tmp").glob(f"*.{name}.*"): f.unlink()
                if w["job"]:
                    jid = w["job"]; log(event="fail", job=jid, worker=name, attempt=state[jid]["attempts"])
                    if state[jid]["attempts"] < 3 and not BUG:
                        queue.insert(0, jid); log(event="retry", job=jid)
                    else:
                        state[jid]["status"] = "failed"
                spawn(name, w["cpu"])
            elif w["job"] is None and queue:
                jid = queue.pop(0); s = state[jid]; s["attempts"] += 1
                w["job"] = jid
                log(event="start", job=jid, worker=name, attempt=s["attempts"], artifact=s["aid"])
                w["p"].stdin.write(json.dumps({"job": s["job"], "aid": s["aid"], "attempt": s["attempts"], "dest": str(s["path"])}) + "\n")
        sel = selectors.DefaultSelector()
        for name, w in workers.items():
            if w["job"]: sel.register(w["p"].stdout, selectors.EVENT_READ, name)
        for key, _ in sel.select(timeout=0.2):
            name = key.data; w = workers[name]
            line = w["p"].stdout.readline()
            if not line: continue
            r = json.loads(line); jid = w["job"]; w["job"] = None
            if r["ok"]:
                state[jid].update(status="done", worker=name); log(event="done", job=jid, worker=name, attempt=state[jid]["attempts"], artifact=state[jid]["aid"])
            else:
                log(event="fail", job=jid, worker=name, attempt=state[jid]["attempts"], error=r.get("error", "")[:200])
                if state[jid]["attempts"] < 3: queue.append(jid)
                else: state[jid]["status"] = "failed"
        sel.close()
    for w in workers.values():
        w["p"].stdin.close(); w["p"].wait()
    man = {"workers": nw, "makespan_s": round(time.time() - t0, 3), "jobs": [{"id": i, "artifact_id": s["aid"], "path": str(s["path"].relative_to(out)), "status": s["status"], "attempts": s["attempts"], "worker": s["worker"] or "w1"} for i, s in state.items()]}
    (out / "manifest.json").write_text(json.dumps(man, indent=1))
    sys.exit(0 if all(s["status"] == "done" for s in state.values()) else 1)

main()
