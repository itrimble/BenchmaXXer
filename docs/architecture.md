# Architecture

BenchmaXXer has one **controller** (a laptop or desktop) and one or more **model hosts** (Linux boxes with a GPU).
Everything talks over SSH. Nothing listens on any address except 127.0.0.1, and no port is opened between machines.

```mermaid
flowchart LR
  subgraph controller["Controller (e.g. a Mac)"]
    web["Dashboard<br/>bench.py web :8765"]
    runner["Runner<br/>runner/run.py"]
    router["Lab router<br/>:18150"]
    store[("~/bench-data<br/>runs, receipts, SQLite index")]
  end
  subgraph host["Model host (e.g. strix1)"]
    probe["probe_host.py<br/>(piped over SSH)"]
    models["Model servers on 127.0.0.1<br/>llama.cpp 18083-18099 · Halogen 18102 · vLLM 18130"]
    lock{{"GPU lock"}}
    subgraph sandbox["podman sandbox, --network=none"]
      agent["Agent CLI<br/>(Claude Code, Codex, opencode, pi …)"]
    end
    gate["Egress gate<br/>runner/egress.py"]
    scorer["Scorer sandbox<br/>no network"]
  end
  web -- "ssh: probe, telemetry, load/unload" --> probe
  runner -- "ssh: stage, start, copy out" --> sandbox
  runner -- "takes" --> lock
  agent -- "Unix socket" --> gate
  gate -- "one loopback port" --> models
  gate -- "TLS to the agent's provider only" --> internet(("provider API"))
  runner -- "workspace" --> scorer
  scorer -- "score.json" --> runner
  runner -- "receipt.json" --> store
  web -- "reads" --> store
  router -- "ssh -W 127.0.0.1:PORT" --> models
```

*The controller drives each host over SSH. The agent's sandbox has no network interface; the only way out is the
egress gate, which allows exactly one model port and the agent's own provider.*

## The pieces

### Dashboard: `bench.py`, `index.html`, `assets/`

`bench.py web` is a standard-library HTTP server on 127.0.0.1, and the page is plain HTML, CSS and JavaScript with no
build step. `bench.py tui` is the same model library in a terminal, and needs `gum`.

- **Host state:** `fleet.py` holds one shared SSH connection per host. It pipes
  [`probe_host.py`](../probe_host.py) into the host's own `python3`, which reports models, memory, sensors and
  servers. The probe must stay standard library only, because it runs on whatever Python the host has.
- **Telemetry:** `telemetry.py` samples each host every few seconds and keeps a 10-minute ring buffer.
- **Read-only mode:** `--watch-only` refuses every POST. It's the mode to run beside a live lab, or to leave open on
  a second screen.

### Runner: `runner/`

| file | job |
|---|---|
| `run.py` | command line, matrices and suites |
| `session.py` | one run: preflight, GPU lock, staging, sandbox, copy-out, scoring, receipt |
| `fixtures.py` | what each task starts with, and the hashes that prove it |
| `egress.py` | the network gate (below) |
| `resume.py`, `watch.py` | loop, stall and crash detection, and smart resume |
| `harnesses/` | one adapter per agent CLI: how to start it non-interactively, which login it needs, where its provider lives |
| `schedule.py` | how a suite is spread across hosts |

### The sandbox and the egress gate

The agent runs in a podman container with `--network=none`: no interfaces, no DNS, no route. Its only way out is a
set of Unix sockets bind-mounted from the host, served by [`runner/egress.py`](../runner/egress.py):

- **`proxy.sock`:** an HTTPS proxy that admits only the agent's own provider. A name that resolves to a private or
  loopback address is refused, so the allowlist can't be turned against the LAN.
- **`model.sock`:** a raw forward to exactly one loopback port, the model server the run asked for.
- **`comfy.sock`:** a forward to ComfyUI on 127.0.0.1:8188, for the image tasks only.

Scoring happens afterwards in a second container that has no network at all.

### GPU lock and machine modes

A host runs one GPU job at a time: a benchmark, a tuning run or a model load. The lock is a file in
`$XDG_RUNTIME_DIR` (see `runner/state.py`), and the runner, the dashboard and the router all respect it.

A host can also be put in **coding mode** from the dashboard. That pauses its benchmarks and lets the router send it
coding requests.

### Lab router: `lab_router.py`

One endpoint per machine, `127.0.0.1:18150`:

- **Routing:** it lists the models running anywhere in the lab, and forwards each request to the host serving that
  model. A request for this box goes over loopback; a request for another box goes through
  `ssh -W 127.0.0.1:PORT host`.
- **Pass-through:** request and response bodies pass through untouched, in all three formats (Chat Completions,
  Responses and Messages).
- **Never loads models:** if the requested model isn't running, the router says so.

The dashboard's **Lab map** page draws the same picture from a live scan of each host: hardware, software
versions, free space and every model by what it can do.

![The Lab map page: a card for each of strix1 and strix2 with CPU, GPU, software versions and free disk, and a
"Needs attention" list below.](images/lab-map.png)

*The Lab map, captured 30 Nov 2026 at 11:14 CST from a live scan of both hosts.*

### Data: `~/bench-data`

Runs, receipts, telemetry and the judging queue live outside the repository, under `BENCH_DATA_DIR` (default
`~/bench-data`). `bench_store.py` keeps a SQLite index over them and can back them up as dated snapshots. Nothing
under `runs/`, `artifacts/` or `receipts/` is committed.

## Design rules

These hold everywhere in the code. A change that breaks one is a bug:

- **Loopback only.** No `0.0.0.0`, no tunnels, no new open ports.
- **Prompts are immutable.** Every receipt hashes the prompt, so a reformatted prompt is a different benchmark.
- **Benchmarks come first.** Coding traffic gets a 503 while a benchmark holds the GPU.
- **Never touch what you didn't start.** The runner never loads or unloads a model, and never removes another run's
  container.
- **Say what wasn't measured.** A missing timing shows as an em dash, never as an estimate.
