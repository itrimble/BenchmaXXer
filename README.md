<p align="center">
  <img src="assets/benchmaxxer-logo.png" alt="BenchmaXXer logo: a tok/s speed gauge above the word BenchmaXXer" width="420">
</p>

# BenchmaXXer

**A benchmark lab for local AI models that write real software.** It has twenty-five agent tasks covering games,
apps, C++, Godot, ComfyUI and video, a sandboxed runner that scores what the model actually built, and a dashboard
for watching two AMD Strix Halo machines do the work live.

Most model benchmarks ask a question and grade the answer. These give a coding agent a prompt, an empty workspace and
a time budget, then build and run whatever it leaves behind. Each task ends with a working game, a passing test suite
and something you can film, or it doesn't.

Here are the results on the 22 v3 tasks both models finished. Each task's own scripted checks did the scoring. These
were run on 28 Nov 2026, one run per task, with the opencode agent. Halogen ran on one Strix Halo box and GLM on the
other.

| model (engine) | score | timeouts | average time per task |
|---|---:|---:|---:|
| **Halogen Qwen3.8 Flash-Next** (Halogen 0.21) | **99.2%** (1,604.4 / 1,618) | 1 | 22 min |
| GLM-5.3 Flash, UD-IQ2_XXS (llama.cpp) | 90.2% (1,458.9 / 1,618) | 12 | 50 min |

These are scripted scores only. The checks build, run and measure each artifact, but nobody has judged yet whether
the games are any fun. Blind judging by people and AI models is built in, and still in progress. See
[Honest limits](#honest-limits).

![The dashboard's Overview page: two machines, strix1 and strix2, both online, each showing its loaded model, free
RAM, GPU memory and storage, and an empty live-session panel.](docs/images/overview.png)

*The dashboard's Overview, captured 30 Nov 2026 at 11:15 CST. Both machines are online: tuned Inkling 2 Mini is
loaded on strix1 and Halogen Qwen3.8 Flash-Next on strix2.*

---

## Try it in a minute (no GPU needed)

You need Python 3.9 or later and git. The core uses only the standard library, so there is nothing to
`pip install`.

```sh
git clone https://github.com/itrimble/BenchmaXXer.git
cd BenchmaXXer

# Run one benchmark end to end with the mock agent: workspace, transcript, scoring and receipt.
python3 runner/run.py --bench godot-golf --harness mock --model mock/good --unsafe-local
```

About four seconds later you should see a line like this:

```
20261130-111323-godot-golf-mock-mock-good-114f: done; exit=0 timed_out=False wall=3.5s tokens=3000/300 score=70.0/70 resumes=0 dnf=None
```

You'll also have a `runs/<run-id>/` folder with `receipt.json`, the transcript, the workspace and the score.

That run tests the runner's own plumbing without podman, a model or a GPU. `--unsafe-local` refuses every harness
except `mock`.

Then open the dashboard:

```sh
python3 bench.py web --watch-only     # then open http://127.0.0.1:8765
```

With no lab machines set up, it lists all 25 benchmarks and shows its two default hosts, `strix1` and `strix2`, as
offline. `--watch-only` makes it read-only: the recorder is off and every action is refused.

[Getting started](docs/getting-started.md) covers the rest: adding a model host, running a real benchmark in the
sandbox, and pointing coding CLIs at the lab.

---

## What's in the box

### Twenty-five benchmark tasks

Each task is a Markdown prompt in [`prompts/`](prompts), plus a folder in [`benchmarks/`](benchmarks) with its
scorer and fixtures. The whole prompt file is what the agent receives, and its SHA-256 hash goes into every run
receipt. Edit a prompt and you have a different benchmark.

| track | tasks |
|---|---|
| Browser games | The Last Shift (FPS), Comfy Golf, Clockwork Rescue, Reactive Arcade, Sand Machine, Daily Dungeon, The Level Remembers Every Failure |
| C++20 | Typing Tutor, Pinball, Voxel Storm, Synth |
| Apps and tools | Lantern Workshop (sketch to 3D), Noir Mystery, Strategy Room, Kanban, Catch the Bug With a Replay |
| Audio and video | From Asset Folder to Watchable Trailer, Subtitles That Survive the Arcade, Can the NPC Stay in Character?, Two Workers vs. One, Movie Trailer: Last Train Below |
| Godot | Blackout on Platform 7, The One-Shot Golf Challenge |
| ComfyUI | Make Three Shots Look Like One Game, The Same World Before and After the Flood |

[`suite.json`](suite.json) lists them in order. 24 of the 25 tasks have a scripted scorer
(`benchmarks/<id>/evaluator/score.py`). The movie trailer is scored against a rubric instead.

### A sandboxed runner

The runner ([`runner/`](runner)) takes one benchmark, one agent, one model and one time budget. For each run it:

1. waits for the host's GPU lock;
2. starts a fresh podman sandbox that holds only that agent's login;
3. lets the agent work until it finishes or the budget runs out;
4. copies the workspace out and scores it in a second sandbox with no network;
5. writes `runs/<run-id>/receipt.json`.

If an agent loops, stalls or crashes, the runner resumes it in the same workspace, up to three times within the same
budget.

Supported agents: Claude Code, Codex, opencode, Grok, dsh, MiniMax Code, pi, Antigravity, and a mock for testing.

### A dashboard

`bench.py web` serves the dashboard as a single page, with no build step:

- **Overview:** one card per BOSGAME M5 with the product photo, a 2×2 gauge block for CPU, RAM available, GPU pool
  free and storage free, the current work list, the loaded model, and three actions (open the coding space, watch
  live activity, open a command line). A Run on strip above the page targets either machine.
- **Live session:** opens on the agent run a model is doing rather than on a synthetic GPU or sandbox job. The runs
  explorer counts aborted runs next to done, failed and stale.
- **Models:** a 980px model card with a `host / preset` header, identity chips, Model card / Evaluation / Captures
  tabs, a copyable `curl` request and a status, memory and stats rail. Load, unload and stage models with a memory
  estimate before you commit.
- **Gufo:** the Qwen4 35B-A3B preset on loopback 18140 is detected as its own engine, with its container tag as the
  build and `Unload` routed through `gufo-serve.sh`. Starting it remains a host command, not a dashboard load.
- **Themes:** Night, Day, Industry and Industry dark from one four-option menu. Barlow and Barlow Condensed are
  bundled as woff2, so the page makes no web-font requests.
- **Leaderboard:** ranked strictly by scripted score. Failed, unscored and in-progress runs are shown, not hidden.
- **Blind judging, Showcase and Lab map:**
  - Blind judging: judge each result without seeing which model made it.
  - Showcase: browse finished apps and run them.
  - Lab map: see what runs where, from a live scan of each machine, in the saved light or dark palette.
- **Offline shell:** the service worker (cache v8) keeps the page, its CSS, JS, images and fonts for opening when the
  lab cannot be reached. Live readings and POSTs always go to the network.

### A lab router

[`lab_router.py`](lab_router.py) gives every machine one OpenAI-compatible address, `http://127.0.0.1:18150/v1`.
It sends each request to whichever machine is serving that model. It passes three request formats through unchanged:
OpenAI Chat Completions, OpenAI Responses (what Codex sends) and Anthropic Messages.

Benchmarks come first. While one is running on a machine, coding requests to that machine get a 503.

### Tuning records

[`docs/tuning/`](docs/tuning) holds every speed tuning experiment: what was measured, what was rejected and why, and
the scripts to reproduce it.

| | | |
|---|---|---|
| ![The Leaderboard page with Halogen runs ranked first, each scoring 70 out of 70](docs/images/leaderboard.png) | ![The Models page with Inkling 2 Mini loaded on strix1 and Halogen loaded on strix2](docs/images/models.png) | ![The Telemetry page with strix1's GPU activity rising to 100 percent](docs/images/telemetry.png) |
| *Leaderboard, captured 30 Nov 2026. Runs are ranked by scripted score; failure types are counted above the table.* | *Models, captured 30 Nov 2026, showing what is loaded on each machine and which models fit in the free memory.* | *Telemetry, captured 30 Nov 2026 during a coding request to strix1. The decode chart reads llama.cpp servers only, so this request shows only as GPU activity.* |

---

## How it fits together

The lab is two BOSGAME M5 mini PCs, each with a Ryzen AI Max+ 395, a Radeon 8060S GPU (gfx1151) and 128 GB of
unified memory, running ROCm 10.2. Two Thunderbolt cables join them directly. A MacBook Pro drives both over SSH, a
Mac mini keeps the code in sync, and a NAS holds the model files.

![The lab's hardware: a MacBook Pro controller, a Mac mini sync hub and a NAS on a 2.5 GbE home LAN, and two
BOSGAME M5 mini PCs joined by two Thunderbolt cables, with each box's specs and the model it has loaded.](docs/images/diagrams/lab-hardware.svg)

*Every device and cable in the lab, as of 30 Nov 2026.*

![Software architecture: what runs on the controller and on each model host, with ports, and how they connect over
SSH and the lab router.](docs/images/diagrams/software-architecture.svg)

*What runs where. Every service binds 127.0.0.1; the boxes are reached only over SSH.*

[Architecture](docs/architecture.md) has the rest: how the two boxes share one model over the Thunderbolt cables,
the life of one benchmark run, and where the memory goes on one M5.

---

## Measured on this lab

Every figure below has a date and a write-up in [`docs/tuning/`](docs/tuning).

### Inkling 2 Mini on libstrix (vLLM), 29 Nov 2026

Tokens per second of code output, with the model's thinking turned off, measured on both machines:

| requests at once | default settings | tuned |
|---:|---:|---:|
| 1 | 71 | 85 |
| 8 (combined) | 92 | 164 |
| 16 (combined) | not run | 247 |

Tuning didn't change the tool-calling checks (19 of 20 passed) or the coding checks (10 of 10). A single request tops
out near 90 tokens per second on this hardware; the [write-up](docs/tuning/2026-11-29-inkling2-mini-libstrix.md)
explains why.

### Sixteen apps at once, 29 Nov 2026

The same sixteen app prompts went out at the same moment: to tuned Inkling 2 Mini on one machine and to Halogen on
the other.

| | all 16 finished in | combined output | apps that load without errors |
|---|---:|---:|---:|
| Inkling 2 Mini, tuned (16 at a time) | 5 min 34 s | 209 tok/s | 16 of 16 |
| Halogen Qwen3.8 Flash-Next (4 at a time) | 10 min 35 s | 126 tok/s | 15 of 16 |

"Loads without errors" means only that the page opened cleanly; it says nothing about quality. The Showcase lets you
open every app and judge for yourself.

![The Showcase gallery headed "Sixteen Apps, Two Models", with each model's timings and the first app, a tide-pool
simulation, as built by each model side by side.](docs/images/showcase-gallery.png)

*The Showcase gallery for the 29 Nov run, captured 30 Nov 2026. Each tile is the file the model wrote, unedited.*

### IOMMU off? Measured, and no (30 Nov 2026)

Several Strix Halo guides say `amd_iommu=off` speeds up inference by anything from 5% to 38%. We measured it on
strix2, warm and on the same day:

| engine | prefill | generation |
|---|---:|---:|
| Halogen | −0.2% to +0.7% | +0.3% to +0.9% |
| llama.cpp, ROCm | −1.1% to +0.7% | +0.1% |
| llama.cpp, Vulkan | +1.7% to +3.4% | +3.5% to +5.9% |

Turning it off costs the NPU and Thunderbolt DMA protection. Doing it with the BIOS switch also broke both
Thunderbolt links between the boxes. The IOMMU stays on. [The record](docs/tuning/2026-11-30-iommu-on-vs-off.md) has the
method, all 16 llama.cpp runs and the reasons the published gains don't show up here.

### Pinball, a harder test

The two models wrote nine pinball tables across four versions of the prompt. Two were playable, both by Inkling. The
[pinball write-up](docs/tuning/ink100/pinball-rounds) has the play-test traces showing why each of the others failed.

---

## Requirements

**To try it:** Python 3.9 or later on macOS or Linux. It has been tested on Python 3.9, 3.12, 3.14 and 3.15. No
packages are needed.

**To run real benchmarks:**

- **A Linux machine to run the models**, with podman and SSH access. This lab uses two AMD Strix Halo machines. The
  runner and dashboard reach them by SSH alias and never open a network port.
- **A model server on that machine:** llama.cpp's `llama-server`,
  [Halogen](https://github.com/peonist-ai/halogen-flash-server), vLLM, or anything else that speaks the OpenAI API.
  The runner never loads models itself; it uses whatever is already running.
- **The sandbox image**, built from [`sandbox/Containerfile`](sandbox/Containerfile).
- **A login for the agent you want to test** (Claude Code, Codex, opencode and so on). Or use a local model with
  the `pi` agent, which needs no login.
- **Optional:** `gum`, for the terminal version of the dashboard (`bench.py tui`).

Some scorers and media scripts need more, such as numpy, Pillow, Godot, Blender, ffmpeg or ComfyUI. Each task's
`evaluator/README.md` says what it needs.

---

## Repository map

| path | what it is |
|---|---|
| [`prompts/`](prompts) | the 25 benchmark prompts. They are hashed into every receipt, so don't reformat them |
| [`benchmarks/<id>/`](benchmarks) | each task's `task.md`, scorer and fixtures |
| [`runner/`](runner) | the sandboxed runner and its adapter for each agent |
| [`sandbox/`](sandbox) | the container image the agents work in |
| [`contract/`](contract), [`environments/`](environments) | the output contract and environment notes that every prompt shares |
| `bench.py`, `assets/`, `index.html` | the dashboard, both web and terminal versions |
| `fleet.py`, `probe_host.py`, `telemetry.py` | SSH to the machines, the machine probe (standard library only) and telemetry |
| `lab_router.py`, `lab_map*.py`, other `lab_*.py` | the coding router, the lab map and lab status |
| `judging*.py`, `showcase.py` | blind judging and the Showcase |
| [`scripts/`](scripts) | machine setup, launchers for the coding CLIs, media tools and rescoring |
| [`tools/`](tools) | the evaluation kit the scorers share, and the gated web-search tool |
| [`selftests/`](selftests) | five `unittest` suites: live 266, runner 229, telemetry 19, prompt_tuner 11 and media 4 |
| [`docs/`](docs) | getting started, architecture, the benchmark method, tuning write-ups and the lab manual |

---

## Honest limits

- **Scripted scores are not quality scores.** A 70/70 means the result built, ran and passed its checks. Whether a
  game is actually good is what blind judging is for, and that isn't finished.
- **Each task has been run once so far.** The v3 table above has no repeats and no confidence intervals, so treat a
  difference of a few points as noise.
- **A routing check and a capture are not scores.** A smoke test proves the prompt reached the model, and a capture
  saves up to 1024 tokens of its reply locally. Neither is a benchmark result or a tokens-per-second measurement.
- **The dashboard is built around two specific machines.** The model library, telemetry and lab map expect this
  lab's setup:
  - llama.cpp presets listed in a `presets.tsv` file;
  - servers run as systemd user services;
  - AMD hardware sensors.

  The scripts that start the model servers live in a separate setup guide that isn't part of this repository. The
  runner and the benchmarks themselves are portable.
- **Some fixture media is left out.** The six reference images for Movie Trailer: Last Train Below were made with
  Qwen-Image, whose licence allows non-commercial research use only, so they aren't in this repository. That task
  won't start until you supply your own; see [running benchmarks](docs/running-benchmarks.md#last-train-below).
- **Prompts change between versions.** Scores from v1, v2 and v3 can't be compared, and each receipt records which
  version ran. See [the prompt tracker](docs/PROMPTS-TRACKER.md).

---

## Documentation

- [Getting started](docs/getting-started.md): from the mock run to a real benchmark on your own machine
- [Running benchmarks](docs/running-benchmarks.md): budgets, batches, resuming, receipts and scoring
- [Architecture](docs/architecture.md): how the runner, dashboard, router and machines fit together
- [The benchmark method](docs/benchmark-method.md): what is recorded, how it is scored, and what counts as a result
- [Docs index](docs/README.md): everything else, including the lab manual and the tuning write-ups

## License

MIT; see [LICENSE](LICENSE). [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) lists the third-party material and its
terms: the model icons, the BOSGAME product photo, the Omarchy logo, the fonts (Space Grotesk, Barlow and Barlow
Condensed) and the CC0 audio. Model weights are not included; they are licensed by their makers.

## Documentation changes

Open a pull request. The `docs` workflow checks relative links, placeholders and credentials, then runs the live and
telemetry suites. If a shell file changes, bump the `assets/sw.js` cache name in the same PR. Merge after the check is
green; `main` is protected.
