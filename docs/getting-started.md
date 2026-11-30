# Getting started

This guide goes from a laptop with nothing installed to a scored benchmark on your own model host. Each step works
without the ones after it, so you can stop wherever you've seen enough.

| step | what you need | what you get |
|---|---|---|
| [1. Try it with no hardware](#1-try-it-with-no-hardware) | Python 3.9+ and git | a scored mock run, the test suite and a read-only dashboard |
| [2. Add a model host](#2-add-a-model-host) | a Linux box you can SSH to, running a model server | the dashboard showing that host's models and telemetry |
| [3. Build the sandbox](#3-build-the-sandbox) | podman on that host | the container image the agents work in |
| [4. Run a real benchmark](#4-run-a-real-benchmark) | an agent CLI login, or a local model | a receipt with a real score |
| [5. Code against the lab](#5-code-against-the-lab) | step 2 | one local endpoint for every coding CLI |

## 1. Try it with no hardware

```sh
git clone https://github.com/itrimble/BenchmaXXer.git
cd BenchmaXXer
python3 runner/run.py --bench godot-golf --harness mock --model mock/good --unsafe-local
```

The mock agent produces a canned "good" Godot golf project, and the task's real scorer checks it. The last line
reports `score=70.0/70`, and `runs/<run-id>/` holds what a real run leaves behind:

| file | what it is |
|---|---|
| `receipt.json` | benchmark ID, prompt SHA-256, fixture tree hash, agent, model, times, tokens and the score summary |
| `state.json` | live progress while the run is going |
| transcript and workspace | the agent's session and the files it left |

Try `--model mock/bad` too: the same scorer marks the broken submission down to 39.2/70. Other mock models act out
the failures the runner has to survive (`mock/loop`, `mock/stall`, `mock/crash`, `mock/context`, `mock/quota`).

Run the test suites, which use the standard library's `unittest`:

```sh
python3 -m unittest discover -s selftests/runner      # about 230 tests
python3 -m unittest discover -s selftests/live        # about 220 tests
python3 -m unittest discover -s selftests/telemetry   # about 20 tests
```

Then start the dashboard in read-only mode:

```sh
python3 bench.py web --watch-only        # http://127.0.0.1:8765
```

The dashboard binds to 127.0.0.1 only. With no hosts reachable, the Benchmarks page still lists all 25 tasks and the
hosts show as offline.

## 2. Add a model host

The dashboard and runner reach model hosts by **SSH alias**, and never open a port on either end. Add the host to
`~/.ssh/config` so that `ssh mybox` works without a password prompt:

```
Host mybox
  HostName mybox.local
  User you
```

On the host you need Linux, `python3` (the probe uses only the standard library) and a model server listening on
127.0.0.1. Then point the dashboard at it:

```sh
python3 bench.py web --host mybox                # --host is repeatable; the default is strix1 and strix2
```

What works where:

- **Any OpenAI-compatible server** shows up in the runner and the lab router, as long as it's running.
- **The model library** (load, unload and the memory estimate) expects this lab's host layout:
  - a `presets.tsv` listing the models;
  - a `model-serve.sh` script that starts them;
  - llama.cpp servers running as systemd user units named `llama-server-<port>`.

  The [lab manual](manual/local-ai-lab-and-m5-manual.md) documents that layout. The scripts themselves live in a
  separate setup guide that isn't published here.
- **Telemetry** reads AMD `hwmon` and `gpu_metrics` sensors. On other hardware the charts that need them stay empty.

**On a Strix Halo box (Ryzen AI Max+ 395), set the firmware up first.** In the BIOS, set the UMA frame buffer
(the graphics reservation) to the smallest value it offers; both lab boxes use 1 GiB. Leave IOMMU on: the guides that say to turn it off didn't hold up when we
[measured it](tuning/2026-11-30-iommu-on-vs-off.md). Then let the
kernel map up to 120 GiB of shared memory for the GPU with `ttm.pages_limit=31457280` on the boot line. A big BIOS
reservation takes that memory from Linux for good, and the large models won't fit.
[Architecture](architecture.md#firmware-and-kernel-settings) lists every setting the lab boxes run with.

[`scripts/host-prep.sh`](../scripts/host-prep.sh) installs the extra tools some benchmarks need on a host: whisper.cpp,
Playwright browsers, ComfyUI text encoders and an offline npm cache. Use `check` to see what's there and `install` to
add the rest.

## 3. Build the sandbox

Every agent works inside a podman container built from [`sandbox/Containerfile`](../sandbox/Containerfile). Build it
on each x86_64 model host:

```sh
podman build -t bench-sandbox:2026-11-25 -f sandbox/Containerfile sandbox/
```

The image contains:

- the toolchains the prompts assume: C++, Node, Godot 4.7 with export templates, Blender, ffmpeg and Chromium;
- the agent CLIs, at the versions pinned in [`sandbox/mise.toml`](../sandbox/mise.toml).

No login is baked into the image: the runner passes each agent's login in per run.
[`environments/linux-sandbox.md`](../environments/linux-sandbox.md) describes the same environment from the agent's
side; change both together.

## 4. Run a real benchmark

With a local model already running on the host, as a preset in its `presets.tsv`:

```sh
python3 runner/run.py --bench godot-golf --harness pi --model local/my-preset --host mybox --budget 1h
```

With a hosted model, using that agent's own login:

```sh
python3 runner/run.py --bench godot-golf --harness claude --model opus --host mybox --budget 1h
```

The runner then:

1. waits for the host's GPU lock;
2. refuses to start if another model is loading;
3. stages the task's fixtures and starts the sandbox;
4. lets the agent work until it finishes or the budget runs out;
5. scores the workspace in a separate sandbox with no network;
6. writes the receipt.

Watch it live on the dashboard's **Live session** page, or in a terminal:

```sh
python3 bench.py runs --watch
```

[Running benchmarks](running-benchmarks.md) covers budgets, whole suites, batches, resuming and rescoring.

## 5. Code against the lab

[`lab_router.py`](../lab_router.py) gives each machine one stable endpoint for everyday coding:

```sh
python3 lab_router.py --hosts mybox              # listens on 127.0.0.1:18150
curl -s 127.0.0.1:18150/v1/models                # what is running right now
```

Point any OpenAI-compatible client at `http://127.0.0.1:18150/v1`, with any API key string. The router:

- sends each request to whichever host serves the requested model;
- passes Chat Completions, Responses (Codex) and Anthropic Messages (Claude Code) through unchanged;
- returns 503 while a benchmark holds that host's GPU, because benchmarks come first.

To test a coding CLI's setup without a GPU, use the fake model server, which answers in all three formats:

```sh
python3 scripts/lab_fake_model.py --port 18151
```

## Next

- [Architecture](architecture.md): how the parts fit together
- [The benchmark method](benchmark-method.md): what counts as a result
- [`AGENTS.md`](../AGENTS.md): the rules a coding agent follows when it works on this repository, including the safety
  rules for shared machines
