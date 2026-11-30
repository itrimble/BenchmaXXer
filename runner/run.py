#!/usr/bin/env python3
"""Run one benchmark with one agent harness and one model in the sandbox, score it, and leave a receipt.

  python3 runner/run.py --bench godot-golf --harness claude --model opus --host strix2 [--repeat N] [--budget 3h]
  python3 runner/run.py --matrix matrix.json [--retry-failed]
  python3 runner/run.py --suite --harness pi --model local/PRESET --host strix2 --budget 30m
  python3 runner/run.py --bench godot-golf --harness mock --model mock/good --unsafe-local   # plumbing test, no podman

Per run (runner/session.py): wait for the host's GPU lock (runner/state.py documents it) -> refuse if another model
is loading -> fresh empty workspace on the host -> sandbox container (sandbox/Containerfile image) with only that
harness's login -> the harness works non-interactively for at most --budget seconds -> workspace and transcript copied
out -> benchmarks/<id>/evaluator/score.py on the host (its own podman sandbox, no network) -> runs/<run-id>/receipt.json.
Progress: runs/<run-id>/state.json, and runs/matrix-<id>.json in matrix mode (contract in runner/state.py).

Budget: --budget (matrix "budget_s" or "budget") takes 30m, 1h, 3h, 4h, 6h, 8h, 12h, plain seconds or forms like 90m
and 2h30m; 60 s to 48 h. Finishing early is normal. Smart resume (runner/resume.py): when the agent loops, stalls
(no workspace change for --stall, default 20m) or exits without finishing (non-zero exit, crash, context overflow),
the runner restarts the harness in the same workspace with the original prompt plus a short note, up to
--max-resumes (default 3) times inside the same budget. A clean exit 0, a timeout and a provider quota stop are
final. --no-resume keeps a strict one shot (detections are only recorded). Matrix: "resume": false or
{"max_resumes": 2, "stall": "30m", "loop_repeats": 12, ...}.

Models: a provider model id as the harness expects it (claude: opus; codex: gpt-5.5; opencode: zai-coding-plan/<m>;
dsh: deepseek-pro; mcode: minimax/MiniMax-M3; grok: grok-build; antigravity: per `agy models`), or local/<preset> for a
llama-server preset that is already running on --host (the runner never loads or unloads models). pi: local/<preset> only.

Network while the harness works: the container has --network=none. The only way out is the per-run egress gate
(runner/egress.py) through Unix sockets: TLS CONNECT to that harness's provider host names only, or a raw forward to
the one llama-server port of a local model. A comfy run whose model is on the other host dials that
host's 127.0.0.1 port with ssh -W (--model-host, or the schedule's single llm place). Never the host
network, never a listen port, never the host's home directory.
Scoring runs with --network=none (score.py's own podman invocation).

Web search (runner/search.py; default off = the offline track): --search, or matrix "search": true / {"provider":
"exa"|"brave"|"serper", "max_searches": 40, "max_fetches": 80, "shared_cache": false, "replay_from": "runs/<id>",
"replay_only": false}. The gate then also serves search.sock (runner/searchgate.py, host keys, per-run caps, every
query and URL in network.log), the harness gets the websearch MCP server (web_search, web_fetch) in gated mode, the
prompt gets a short search note, and run ids get "-search". Only adapters wired for it accept it (opencode, mock).

Matrix file:
  {"id": "golf-a", "benchmarks": ["godot-golf"], "harnesses": ["claude", "opencode"],
   "models": {"claude": ["opus"], "opencode": ["zai-coding-plan/glm-5.1", {"model": "local/qwen-coder", "host": "strix1"}]},
   "repeats": 3, "host": "strix2", "budget_s": 3600}
  "models" may also be a plain list used for every harness. Cells run sequentially per host (hosts in parallel), in
  repeat order with every second repeat reversed. Run ids are <id>-<bench>-<harness>-<model>-r<n>; a cell whose
  receipt exists is skipped (with --retry-failed, cells whose receipt records an error are run again).

Continue from a saved workspace (runner/continuation.py): a NEW run whose /work starts as a copy of a paused run's
~/.cache/bench-paused/<run-id>/work on the same host, with the original prompt plus a continuation note.
  python3 runner/run.py --bench godot-golf --harness opencode --model local/flash-next --host strix2 \\
      --continue-from golf-local-pilot3-godot-golf-opencode-local-flash-next-r1 [--budget 2h] [--prior-runs-dir DIR]
  Matrix model entry: {"model": "local/flash-next", "host": "strix2", "continue_from": "<run-id>", "budget": "2h"}
  Budget: --budget given (matrix: the entry's own "budget") wins; otherwise the paused run's budget_s minus its
  elapsed_s from its state.json (never below 10 minutes); otherwise --budget's default or the matrix budget. The
  paused state.json is looked up in --runs-dir, runs/ and every --prior-runs-dir (matrix "prior_runs_dirs"). Run ids
  get "-cont" (<id>-<bench>-<harness>-<model>-cont-r<n> in a matrix).

Suite batch: --suite reads benchmark ids from suite.json, in that order, and runs them as one matrix for one
harness and one model. scripts/suite-batch.sh is the same command with its own SSH control socket
(~/.ssh/bench-cm-suite unless BENCH_SSH_CONTROL is already set), so it does not take the lab page's master.
The batch holds the host GPU lock from the first cell until the last cell on that host finishes, or until this
process exits. The lab recorder sees the lock and does not load, unload, or smoke between tasks. The runner
still never loads or unloads a model: local/<preset> must already be serving on --host. A cell whose receipt
already exists is skipped, so starting the same command again continues the batch. --retry-failed reruns a
cell whose receipt records an error. One cell failing is recorded; the next benchmark starts. --suite-id
(default "suite") is part of every run id. Runs land in this checkout's runs/ unless --runs-dir is set.

Schedule (runner/schedule.py): --schedule fair keeps catalog order on one llm host and reverses even repeats.
--schedule sweep deals text benchmarks across every --place host=llm and puts ComfyUI benchmarks on host=comfy.
One cell runs at a time on a host. Two hosts run at once. The plan does not load, unload, or probe.
  python3 runner/run.py --schedule sweep --harness pi --model local/PRESET \\
      --place strix2=llm --place strix1=comfy --budget 15m --suite-id overnight-15m
  python3 runner/run.py --schedule submit --suite-id overnight-15m --bench kanban-board \\
      --harness pi --model local/PRESET --place strix2=llm
Submit only writes runs/queue-<id>/pending/<run-id>.json and exits. It does not take the GPU lock. The running
plan claims that file between cells, after the cell already on the clock finishes. A second runner on a host
this plan holds still waits on the flock. --only filters the plan. --pair keeps a single queue on --serve.
"""
import argparse
import json
import os
import re
import secrets
import sys
import signal
import subprocess
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from runner.hostexec import ROOT, GpuLock, Host, fleet  # noqa: E402
from runner import session  # noqa: E402
from runner import continuation, prompt as promptlib, resume, search as searchlib  # noqa: E402
from runner.resume import ResumePolicy, parse_budget  # noqa: E402
from runner.session import IMAGE, RUN_ID, Run  # noqa: E402
from runner.state import MatrixState  # noqa: E402
from runner import schedule as sched  # noqa: E402

RUNS = ROOT / "runs"
MODE_POLL_S = 30
REFUSAL_RETRIES = 5   # preflight refusals of one cell before it counts as failed


def regular_mode(host):
    """True when scripts/machine-mode.py marked the host for regular coding. An unreachable host reads as not
    regular: the cell's own probe then reports it."""
    try:
        return fleet.host_mode(host) == "regular"
    except (OSError, subprocess.TimeoutExpired):
        return False


def slug(text):
    return re.sub(r"[^A-Za-z0-9.-]+", "-", text).strip("-")[:48]


def prior_runs_dirs(args):
    """Where a paused run's state.json is looked for: --runs-dir, runs/, then each --prior-runs-dir."""
    return [args.runs_dir, str(RUNS), *(getattr(args, "prior_runs_dir", None) or [])]


def plan_continuation(args, bench, host, run_id, continue_from, budget=None, prompt_version=None):
    """The continuation plan (runner/continuation.py), validated before any run folder is written. `budget` is a
    matrix entry's own budget; on the command line an explicitly given --budget counts as explicit."""
    explicit = budget if budget is not None else (args.budget_label if getattr(args, "budget_explicit", False) else None)
    warn = lambda text: print(f"warning: {text}", file=sys.stderr, flush=True)  # noqa: E731
    return continuation.plan(continue_from, run_id, bench, "local" if args.unsafe_local else host,
                             prior_runs_dirs(args), explicit, args.budget_label, warn=warn,
                             prompt_version=promptlib.check_version(bench, prompt_version))


def bench_budget(bench):
    """A benchmark's own default budget from suite.json ("budget": "4h"), or None for the runner's 3600 s."""
    for item in json.loads((ROOT / "suite.json").read_text()).get("benchmarks", []):
        if item.get("id") == bench and item.get("budget"):
            return parse_budget(item["budget"])
    return None


def make_run(args, bench, harness, model, host, run_id, on_change=None, continue_from=None, budget=None,
             gpu_lock=None, model_host=None, prompt_version=None):
    if args.probe:
        os.environ["BENCH_MOCK_PROBE"] = "1"
    seconds, label, cont = args.budget, args.budget_label, None
    if budget is None and not getattr(args, "budget_explicit", False) and not getattr(args, "matrix_budget", False):
        own = bench_budget(bench)   # e.g. the trailer's 4 h: an explicit or matrix budget still wins
        if own:
            seconds, label = own
    if continue_from:
        cont = plan_continuation(args, bench, host, run_id, continue_from, budget, prompt_version)
        seconds, label = cont["budget_s"], cont["budget_label"]
    kw = {"on_change": on_change, "budget_label": label, "policy": args.policy, "search": args.search_cfg,
          "continue_from": cont, "model_host": model_host, "prompt_version": prompt_version}
    if args.unsafe_local:
        from runner.localmock import LocalMockRun
        return LocalMockRun(bench, harness, model, "local", seconds, run_id, args.runs_dir, **kw)
    return Run(bench, harness, model, host, seconds, run_id, args.runs_dir, image=args.image,
               keep_remote=args.keep_remote, gpu_lock=gpu_lock, **kw)


def report(receipt):
    s = receipt.get("score_summary") or {}
    t = receipt.get("tokens") or {}
    print(f"{receipt['run_id']}: {'FAILED ' + receipt['error'] if receipt.get('error') else 'done'}; "
          f"exit={receipt.get('exit_status')} timed_out={receipt.get('timed_out')} wall={receipt.get('wall_s')}s "
          f"tokens={t.get('in')}/{t.get('out')} score={s.get('scripted')}/{s.get('of')} "
          f"resumes={len((receipt.get('timing') or {}).get('resumes') or [])} "
          f"dnf={(receipt.get('timing') or {}).get('dnf_reason')}", flush=True)


def single(args):
    for name in ("bench", "harness", "model"):
        if not getattr(args, name):
            sys.exit(f"--{name} is required (or use --matrix)")
    if not args.host and not args.unsafe_local:
        sys.exit("--host is required")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    tag = secrets.token_hex(2)
    failed = 0
    cont = args.continue_from
    for n in range(1, args.repeat + 1):
        run_id = (f"{stamp}-{args.bench}-{args.harness}-{slug(args.model)}-{tag}{searchlib.suffix(args.search_cfg)}"
                  + version_suffix(args.prompt_version) + ("-cont" if cont else "") + (f"-r{n}" if args.repeat > 1 else ""))
        try:
            run = make_run(args, args.bench, args.harness, args.model, args.host, run_id, continue_from=cont,
                           model_host=args.model_host, prompt_version=args.prompt_version)
        except ValueError as error:
            sys.exit(f"--continue-from: {error}" if cont else str(error))
        receipt = run.execute()
        report(receipt)
        failed += bool(receipt.get("error"))
    return 1 if failed else 0


def version_suffix(prompt_version):
    """"-p4" for a v4 run, "" for v3: v3 run ids stay as they were, and a v4 cell never shares an id (and so never
    gets skipped as done) with its v3 control."""
    return f"-p{prompt_version}" if prompt_version not in (None, promptlib.PROMPT_VERSION) else ""


def matrix_cells(spec):
    if "cells" in spec:
        if spec.get("prompt_version") not in (None, promptlib.PROMPT_VERSION):
            raise ValueError("prompt_version is not supported for scheduled cells yet; use a matrix")
        return sched.bind_cells(spec)
    pv = spec.get("prompt_version")
    benches, harnesses, models = spec["benchmarks"], spec["harnesses"], spec["models"]
    tail = searchlib.suffix(searchlib.parse(spec.get("search")))
    base = []
    for bench in benches:
        for harness in harnesses:
            entries = models.get(harness, []) if isinstance(models, dict) else models
            for entry in entries:
                entry = {"model": entry} if isinstance(entry, str) else dict(entry)
                cont, budget = entry.get("continue_from"), entry.get("budget")
                if cont is not None:
                    continuation.check_id(cont)
                elif budget is not None:
                    raise ValueError(f"a model entry's own \"budget\" is only for continue_from entries ({entry})")
                if budget is not None:
                    parse_budget(budget)
                promptlib.check_version(bench, pv)   # v4 on a benchmark without task.v4.md fails here, before any run
                base.append((bench, harness, entry["model"], entry.get("host") or spec.get("host"), cont, budget))
    cells, seen = [], set()
    for r in range(1, int(spec.get("repeats", 1)) + 1):
        for bench, harness, model, host, cont, budget in (base if r % 2 else list(reversed(base))):
            if not host:
                raise ValueError(f"no host for {harness} {model}")
            rid = f"{spec['id']}-{bench}-{harness}-{slug(model)}{tail}{version_suffix(pv)}{'-cont' if cont else ''}-r{r}"
            if rid in seen or rid == cont:
                raise ValueError(f"two cells (or a cell and its paused run) would share the run id {rid}")
            seen.add(rid)
            cells.append({"run_id": rid, "benchmark": bench,
                          "harness": harness, "model": model, "host": host, "repeat": r, "phase": "queued",
                          "elapsed_s": 0, "tokens_in": None, "tokens_out": None, "score": None, "error": None,
                          "skipped": False, "resumes": 0, "continued_from": cont, "continue_budget": budget,
                          "prompt_version": pv})
    return cells


def apply_matrix_options(args, spec):
    """Matrix "budget_s"/"budget" (seconds or a label), "resume" (false, or a dict of resume options) and "search"
    (true/false or a dict, runner/search.py) override the command line. "prior_runs_dirs" adds folders where a
    continue_from entry's paused state.json is looked for. In a matrix only an entry's own "budget" is explicit for a
    continuation; the matrix or command-line budget is its fallback."""
    args.budget_explicit = False
    if getattr(args, "prompt_version", None) is not None and "prompt_version" not in spec:
        spec["prompt_version"] = args.prompt_version
    dirs = spec.get("prior_runs_dirs") or []
    if not isinstance(dirs, list) or not all(isinstance(d, str) for d in dirs):
        raise ValueError("prior_runs_dirs must be a list of folder paths")
    args.prior_runs_dir = list(getattr(args, "prior_runs_dir", None) or []) + dirs
    if "search" in spec:
        args.search_cfg = searchlib.parse(spec["search"])
    budget = spec.get("budget_s") or spec.get("budget")
    args.matrix_budget = bool(budget)
    if budget:
        args.budget, args.budget_label = parse_budget(budget)
    if "resume" in spec or "max_resumes" in spec:
        opts = dict(args.resume_opts)
        extra = spec.get("resume", True)
        opts.update(extra if isinstance(extra, dict) else {"resume": bool(extra)})
        if "max_resumes" in spec:
            opts["max_resumes"] = spec["max_resumes"]
        args.policy = ResumePolicy.from_options(opts)


def suite_spec(harness, model, host, suite_id="suite", repeats=1, budget=None):
    """One matrix covering every benchmark in suite.json, in catalog order."""
    catalog = json.loads((ROOT / "suite.json").read_text())["benchmarks"]
    ids = [item["id"] for item in catalog]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("suite.json benchmark ids are empty or repeated")
    spec = {"id": suite_id, "benchmarks": ids, "harnesses": [harness], "models": [model],
            "host": host, "repeats": repeats}
    if budget:
        spec["budget"] = budget
    return spec


def suite(args):
    if not args.harness or not args.model:
        sys.exit("--suite needs --harness and --model")
    if not args.host and not args.unsafe_local:
        sys.exit("--suite needs --host (the model must already be running there)")
    try:
        spec = suite_spec(args.harness, args.model, args.host or "local", args.suite_id, args.repeat,
                          args.budget_label if args.budget_explicit else None)
    except ValueError as error:
        sys.exit(f"--suite: {error}")
    path = Path(args.runs_dir) / f"suite-{spec['id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(spec, indent=2) + "\n")
    args.matrix = str(path)
    args.hold_lock = True
    print(f"suite {spec['id']}: {len(spec['benchmarks'])} benchmarks, {args.harness} {args.model} "
          f"on {args.host or 'local'}. The GPU lock stays held until this batch finishes. "
          f"Receipts already in {args.runs_dir} are skipped.", flush=True)
    return matrix(args)


def matrix(args):
    spec = json.loads(Path(args.matrix).read_text())
    if not RUN_ID.match(str(spec.get("id", ""))):
        sys.exit("matrix needs an id of letters, digits, '.', '_' or '-'")
    try:
        apply_matrix_options(args, spec)
        cells = matrix_cells(spec)
    except ValueError as error:
        sys.exit(f"matrix: {error}")
    for cell in cells:
        receipt = Path(args.runs_dir) / cell["run_id"] / "receipt.json"
        if receipt.exists():
            old = json.loads(receipt.read_text())
            if not (args.retry_failed and old.get("error")):
                cell.update(skipped=True, phase="failed" if old.get("error") else "done", error=old.get("error"),
                            score=old.get("score_summary"), resumes=len((old.get("timing") or {}).get("resumes") or []))
    queue = sched.resolve_queue(args.runs_dir, spec)
    if queue:
        sched.recover_interrupted(queue, args.runs_dir)
    ms = MatrixState(Path(args.runs_dir) / f"matrix-{spec['id']}.json", spec["id"], args.matrix, cells)
    failures = []
    known = {cell["run_id"] for cell in cells}
    known_lock = threading.Lock()
    suffix = ""
    if spec.get("search"):
        suffix = searchlib.suffix(searchlib.parse(spec.get("search")))

    def run_cell(cell, host, lock):
        rid = cell["run_id"]
        try:
            run = make_run(args, cell["benchmark"], cell["harness"], cell["model"], host, rid,
                           on_change=lambda snap, rid=rid: ms.cell_update(rid, snap),
                           continue_from=cell.get("continued_from"), budget=cell.get("continue_budget"),
                           gpu_lock=lock, model_host=cell.get("model_host"), prompt_version=cell.get("prompt_version"))
            receipt = run.execute()
        except Exception as error:  # e.g. invalid ids: record it on the cell and go on
            receipt = {"run_id": rid, "error": f"{type(error).__name__}: {error}"}
            ms.cell_update(rid, phase="failed", error=receipt["error"])
        if receipt.get("refused_regular"):   # marked regular after until_bench: the worker waits and retries
            return receipt
        report(receipt)
        if receipt.get("error"):
            failures.append(rid)
        return receipt

    def worker(host):
        planned = [cell for cell in cells if cell["host"] == host and not cell["skipped"]]
        cursor = {"n": 0}

        def take():
            while True:
                if resume.STOP.is_set():   # operator stop: no new cells
                    return None
                index = cursor["n"]
                if index < len(planned):
                    cursor["n"] = index + 1
                    return planned[index]
                if not queue:
                    return None
                with known_lock:
                    claimed = sched.claim_next(queue, host, args.runs_dir, known,
                                               spec.get("allow_blocked", False), suffix, spec["id"])
                if claimed is None:
                    return None
                if ms.add_cell(claimed):
                    return claimed
                sched.reject_claimed(queue, claimed["run_id"], "duplicate run id")

        def until_bench(cell):
            """Wait while the host is marked regular (Ian is coding there); False on an operator stop."""
            said = False
            while not args.unsafe_local and regular_mode(host):
                if resume.STOP.is_set():
                    return False
                if not said:
                    print(f"matrix {spec['id']}: waiting: {session.regular_mode_text(host)}", flush=True)
                    ms.cell_update(cell["run_id"], reason=f"waiting: {host} is marked for regular coding")
                    said = True
                time.sleep(MODE_POLL_S)
            return True

        def acquire(cell):
            """One flock for the whole queue (None without --hold-lock); False on an operator stop."""
            if not (getattr(args, "hold_lock", False) and not args.unsafe_local and not strixfold_cell(cell, host)):
                return None
            lock = GpuLock(Host(host), f"matrix-{spec['id']}")
            while (held := lock.try_acquire()) is not True:
                if resume.STOP.is_set():
                    return False
                print(f"matrix {spec['id']}: waiting for the GPU lock on {host}: {held}", flush=True)
                ms.cell_update(cell["run_id"], reason=f"waiting for the GPU lock on {host}: {held}")
                time.sleep(10)
            return lock

        refusals = {}
        cell = take()
        if cell is None or not until_bench(cell):
            return
        # Releasing the lock between queues lets the lab recorder load, unload, or smoke.
        lock = acquire(cell)
        if lock is False:
            return
        try:
            while cell is not None:
                if not args.unsafe_local and regular_mode(host):
                    if lock:   # do not hold the GPU lock while Ian codes on the box
                        lock.release()
                        lock = None
                    if not until_bench(cell):
                        return
                    lock = acquire(cell)
                    if lock is False:
                        lock = None
                        return
                receipt = run_cell(cell, host, lock) or {}
                if receipt.get("refused_regular"):
                    refusals[cell["run_id"]] = refusals.get(cell["run_id"], 0) + 1
                    if refusals[cell["run_id"]] < REFUSAL_RETRIES:
                        time.sleep(MODE_POLL_S)
                        continue   # same cell: the check at the top of the loop waits for the bench mark
                    report(receipt)   # the probe keeps saying regular while the mark reads otherwise: give up
                    failures.append(cell["run_id"])
                cell = take()
        finally:
            if lock:
                lock.release()

    hosts = {cell["host"] for cell in cells}
    if queue:
        hosts |= sched.pending_hosts(queue)
    threads = [threading.Thread(target=worker, args=(host,)) for host in sorted(hosts)]
    for thread in threads:
        thread.start()
    for thread in threads:
        while thread.is_alive():   # join with a timeout so SIGINT/SIGTERM reach the handler in this thread
            thread.join(0.5)
    ms.write()
    left = sched.pending_names(queue) if queue else []
    if left:
        print(f"matrix {spec['id']}: {len(left)} queued job(s) still waiting: {', '.join(left)}", flush=True)
    print(f"matrix {spec['id']}: {ms.data['done']}/{ms.data['total']} done, {len(failures)} failed this time")
    return 1 if failures or left else 0


def strixfold_cell(cell, host):
    """True when a cell's local model is StrixFold on this host: its `up` already holds the lab lock on both boxes, so
    the queue must not wait for it (each cell checks that both locks are StrixFold's before it starts)."""
    model = str(cell.get("model") or "")
    if not model.startswith("local/"):
        return False
    import strixfold
    from runner.hostexec import fleet as _fleet
    try:
        return strixfold.is_strixfold(_fleet.find(_fleet.probe(host), model[6:]))
    except ValueError:
        return False


def scheduled(args):
    """Build a plan, hold the GPU lock, and run it. Submit is handled before this, and does not run anything."""
    if args.host:
        sys.exit("--schedule uses --place host=llm or host=comfy, not --host")
    if not args.harness or not args.model:
        sys.exit("--schedule needs --harness and --model")
    if not args.place:
        sys.exit("--schedule needs --place host=llm or host=comfy")
    try:
        spec = sched.schedule(args.schedule, args.suite_id, args.harness, args.model, args.place,
                              repeats=args.repeat, budget=args.budget_label,
                              only=args.only, pair=args.pair, serve=args.serve, allow_blocked=args.allow_blocked,
                              search=args.search_cfg)
    except ValueError as error:
        sys.exit(f"--schedule: {error}")
    path = sched.write_spec(spec, args.runs_dir)
    args.matrix = str(path)
    args.hold_lock = True
    places = ", ".join(f"{host}={occupant}" for host, occupant in spec["places"].items())
    print(f"schedule {spec['id']}: {spec['mode']}, {len(spec['cells'])} cells ({places}). "
          f"The GPU lock stays held until each host's queue finishes. "
          f"Receipts already in {args.runs_dir} are skipped. "
          f"Submit another benchmark with --schedule submit --suite-id {spec['id']}.", flush=True)
    return matrix(args)


def submit_job(args):
    """Write one queue file and exit. This does not take the GPU lock or start a sandbox."""
    if args.only or args.pair or args.allow_blocked or args.serve or args.host:
        sys.exit("--schedule submit uses --bench, --harness, --model, --suite-id and one --place")
    if not args.bench or not args.harness or not args.model or len(args.place) != 1:
        sys.exit("--schedule submit needs --bench, --harness, --model and one --place host=llm or host=comfy")
    try:
        host, occupant = sched.parse_place(args.place[0])
        path = sched.submit(args.runs_dir, args.suite_id, args.bench, args.harness, args.model, host, occupant,
                            args.repeat)
    except ValueError as error:
        sys.exit(f"--schedule submit: {error}")
    print(f"queued {path.name} for {args.suite_id}. The running plan claims it between cells.", flush=True)
    return 0


def install_stop_handlers():
    """First SIGINT/SIGTERM: stop cleanly (the running segment's container is killed, its workspace collected and a
    receipt written with dnf "stopped by the operator", no new cells start, GPU locks are released). A second one
    exits at once, as before."""
    def handler(signum, frame):
        if resume.STOP.is_set():
            signal.signal(signal.SIGINT, signal.default_int_handler)
            raise KeyboardInterrupt
        resume.STOP.set()
        print(f"runner: {signal.Signals(signum).name}: stopping cleanly (send it again to exit at once)", flush=True)
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, handler)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bench")
    ap.add_argument("--harness")
    ap.add_argument("--model")
    ap.add_argument("--host")
    ap.add_argument("--prompt-version", type=int, choices=(3, 4),
                    help="3 (default) is the frozen v3 prompt; 4 adds the benchmark's task.v4.md and stages its v4 "
                         "fixture (golf's asset kit). Run ids of v4 runs end in -p4.")
    ap.add_argument("--model-host", help="llm host for one comfy run whose model is not on --host; "
                    "egress dials 127.0.0.1 there with ssh -W. A schedule uses its own llm place")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--budget", help="harness wall-clock budget: seconds or 30m, 1h, 3h, 4h, 6h, 8h, "
                    "12h, 2h30m ... (default 3600; with --continue-from: what the paused run had left, min 10m)")
    ap.add_argument("--continue-from", metavar="RUN_ID", help="start /work as a copy of the paused run's "
                    "~/.cache/bench-paused/<RUN_ID>/work on the same host, with a continuation note")
    ap.add_argument("--prior-runs-dir", action="append", default=[], metavar="DIR",
                    help="also look here for the paused run's state.json (repeatable)")
    ap.add_argument("--no-resume", action="store_true", help="strict one shot: never restart a stuck harness")
    ap.add_argument("--max-resumes", type=int, help="restarts allowed per run (default 3)")
    ap.add_argument("--stall", help="no workspace change for this long counts as stalled (default 20m; 40m for local/<preset> models)")
    ap.add_argument("--stall-check", help="how often the workspace is fingerprinted (default 60s)")
    ap.add_argument("--loop-repeats", type=int, help="loop: times a block of events repeats in a row (default 12)")
    ap.add_argument("--loop-period", type=int, help="loop: longest repeating block, in events (default 6)")
    ap.add_argument("--loop-span", help="loop: the repetition must last at least this long (default 60s)")
    ap.add_argument("--min-segment", help="do not resume with less budget left than this (default 120s)")
    ap.add_argument("--matrix")
    ap.add_argument("--suite", action="store_true",
                    help="run every benchmark in suite.json, in catalog order, as one batch")
    ap.add_argument("--suite-id", default="suite",
                    help="id for a --suite batch (default suite); it is part of each run id")
    ap.add_argument("--hold-lock", action="store_true",
                    help="hold each host's GPU lock until that host's cells finish (on for --suite and --schedule)")
    ap.add_argument("--schedule", choices=("fair", "sweep", "submit"),
                    help="fair: one llm host, catalog order. sweep: deal text across llm hosts, comfy on comfy hosts. "
                         "submit: queue one benchmark for a running plan and exit")
    ap.add_argument("--place", action="append", default=[], metavar="HOST=llm|comfy",
                    help="where a schedule may run (repeatable). A host is llm or comfy, not both")
    ap.add_argument("--only", help="comma-separated benchmark ids to include in --schedule fair or sweep")
    ap.add_argument("--pair", action="store_true",
                    help="the model already occupies both GPUs; one queue, on --serve")
    ap.add_argument("--serve", help="llm host that serves a --pair model; the only host that receives cells")
    ap.add_argument("--allow-blocked", action="store_true",
                    help="include last-train-below-trailer; it is omitted unless this is set")
    ap.add_argument("--retry-failed", action="store_true")
    ap.add_argument("--image", default=IMAGE)
    ap.add_argument("--runs-dir", default=str(RUNS))
    ap.add_argument("--keep-remote", action="store_true", help="keep ~/.cache/bench-runs/<run-id> on the host")
    ap.add_argument("--probe", action="store_true", help="mock harness: also check the sandbox network from inside")
    ap.add_argument("--unsafe-local", action="store_true", help="mock harness only, no container (plumbing test)")
    ap.add_argument("--search", action="store_true", help="give the model web search (runner/search.py); default off")
    ap.add_argument("--search-provider", choices=searchlib.PROVIDERS, help="default exa")
    ap.add_argument("--search-max-searches", type=int, help="per-run cap (default 40)")
    ap.add_argument("--search-max-fetches", type=int, help="per-run cap on page reads (default 80)")
    ap.add_argument("--search-shared-cache", action="store_true", help="also use ~/.cache/bench-search-cache on the host")
    ap.add_argument("--search-replay-from", help="a run folder whose search-cache.tar.gz seeds this run's cache")
    ap.add_argument("--search-replay-only", action="store_true", help="never call a provider: cache answers only")
    args = ap.parse_args()
    install_stop_handlers()
    if args.repeat < 1:
        sys.exit("--repeat must be >= 1")
    args.resume_opts = {k: v for k, v in (("no_resume", args.no_resume or None), ("max_resumes", args.max_resumes),
                                          ("stall", args.stall), ("stall_check", args.stall_check),
                                          ("loop_repeats", args.loop_repeats), ("loop_max_period", args.loop_period),
                                          ("loop_span", args.loop_span), ("min_segment", args.min_segment))
                        if v is not None}
    try:
        args.search_cfg = searchlib.from_args(args)
    except ValueError as error:
        sys.exit(f"--search: {error}")
    modes = [name for name, flag in (("suite", args.suite), ("matrix", args.matrix), ("schedule", args.schedule)) if flag]
    if len(modes) > 1:
        sys.exit("use only one of --suite, --matrix, --schedule")
    if args.prompt_version is not None and args.schedule:
        sys.exit("--prompt-version is for a single run, a --matrix or a --suite; schedules run the v3 prompt")
    if args.model_host and modes:
        sys.exit("--model-host is for a single run; a schedule dials the plan's one llm host")
    if args.model_host:
        try:
            args.model_host = fleet.check_name(args.model_host, "host")
        except ValueError as error:
            sys.exit(str(error))
    else:
        args.model_host = None
    if args.suite or args.schedule in ("fair", "sweep"):
        args.hold_lock = True
    if args.continue_from is not None:
        if args.matrix or args.suite or args.schedule:
            sys.exit("--continue-from is for a single run; in a matrix use a model entry's \"continue_from\"")
        try:
            continuation.check_id(args.continue_from)
        except ValueError as error:
            sys.exit(f"--continue-from: {error}")
    args.budget_explicit = args.budget is not None
    try:
        args.budget, args.budget_label = parse_budget(args.budget if args.budget is not None else "3600")
        args.policy = ResumePolicy.from_options(args.resume_opts)
    except ValueError as error:
        sys.exit(f"--budget must be between 60 and 172800 seconds (or a label like 3h), and resume options valid: "
                 f"{error}")
    if args.schedule == "submit":
        return submit_job(args)
    if args.schedule:
        return scheduled(args)
    if args.suite:
        return suite(args)
    return matrix(args) if args.matrix else single(args)


if __name__ == "__main__":
    sys.exit(main())
