## The 25 tasks

`suite.json` is the ordered catalog. Each entry has an id, a title, a prompt path, and a fixture hint. The prompt file's bytes are the payload. A smoke receipt stores the SHA-256 of that file. Editing a prompt changes the benchmark. Do not reformat a prompt unless that hash change is the point.

The fixture field names a source project. It does not mean a frozen starter, a recording, or a hidden fixture has been packaged.

| # | Id | Title |
| --- | --- | --- |
| 01 | `last-shift-fps` | The Last Shift |
| 02 | `comfy-golf` | Comfy Golf: The Island Green |
| 03 | `cpp-typing-tutor` | C++ Typing Tutor: Beat Your Ghost |
| 04 | `cpp-pinball` | C++ Pinball: Last Ball |
| 05 | `cpp-voxel` | C++ Voxel Storm: Dig to Shelter |
| 06 | `cpp-synth` | C++ Synth: Make the Beat Survive |
| 07 | `clockwork-rescue` | Clockwork Rescue: The Floor Keeps Moving |
| 08 | `prism-live-mix` | Reactive Arcade: Hear the Combo |
| 09 | `sand-machine` | Sand Machine: Build a Working Factory |
| 10 | `dungeon-daily` | Daily Dungeon: Same Seed, Different Escape |
| 11 | `lantern-workshop` | Lantern Workshop: From Sketch to Real 3D |
| 12 | `noir-dead-air` | Noir Mystery: Who Cut the Broadcast? |
| 13 | `strategy-crisis` | Strategy Room: Survive Three Bad Headlines |
| 14 | `tombstone-run` | The Level Remembers Every Failure |
| 15 | `kanban-board` | Kanban: Run My Actual Shoot |
| 16 | `gameplay-qa` | Catch the Bug With a Replay |
| 17 | `ad-in-a-minute` | From Asset Folder to Watchable Trailer |
| 18 | `noisy-subtitles` | Subtitles That Survive the Arcade |
| 19 | `character-voice` | Can the NPC Stay in Character? |
| 20 | `two-box-finale` | Two Strix Boxes vs. One: Deliver the Episode |
| 21 | `godot-blackout` | Godot: Blackout on Platform 7 |
| 22 | `godot-golf` | Godot: The One-Shot Golf Challenge |
| 23 | `comfyui-game-trailer` | ComfyUI: Make Three Shots Look Like One Game |
| 24 | `comfyui-damage-states` | ComfyUI: The Same World Before and After the Flood |
| 25 | `last-train-below-trailer` | Movie Trailer: Last Train Below |

Prompts 21 and 22 expect an editable Godot project. Prompts 23 and 24 expect an editable ComfyUI workflow. The capture plan in `README.md` separates a timing pass from a filming pass. This manual does not claim either pass was run for this edition.

### The runner

This checkout's `runner/run.py` is the runner. Its module doc, opened again for the source audit, is the contract below. The 67 runner tests named in `HANDOVER.md` were not rerun. All 25 tasks in this tree have `benchmarks/<id>/evaluator/score.py`.

```bash
python3 runner/run.py --bench godot-golf --harness claude --model opus --host strix2
python3 runner/run.py --matrix matrix.json
python3 runner/run.py --bench godot-golf --harness mock --model mock/good --unsafe-local
```

What one run does, from that docstring:

1. Wait for the host GPU lock.
2. Refuse if another model is loading.
3. Make an empty workspace on the host.
4. Start the sandbox image with that harness's login only.
5. Let the harness work, non-interactively, until `--budget` or a finish.
6. Copy the workspace and the transcript out.
7. Run `benchmarks/<id>/evaluator/score.py` on the host, in its own sandbox, with no network.
8. Write `runs/<run-id>/receipt.json`.

The runner never loads or unloads a model. A local model is `local/<preset>` and must already be running on `--host`. The docstring says `pi` accepts only that local form.

Budget accepts `30m`, `1h`, `3h`, `4h`, `6h`, `8h`, `12h`, raw seconds, or a form such as `2h30m`, from 60 seconds to 48 hours. The default stall is 20 minutes without a workspace change. A `local/` model uses 40 minutes unless the command set the stall itself. That rule is `LOCAL_STALL_S` in this checkout's `runner/resume.py`. Smart resume is on unless `--no-resume` is set. The default cap is 3 resumes inside the same budget. A clean exit 0, a timeout, and a provider quota stop are final. This checkout's `runner/run.py` does not install a SIGINT handler. The fixtures-and-judging runner does: the first SIGINT or SIGTERM stops the running segment, writes a receipt marked stopped by the operator, and starts no new cells.

Prompt bytes in this checkout come from `runner/prompt.py`. The function takes no version. It concatenates `task.md`, the environment profile, and `contract/output-contract.md`. Last Shift inserts `environments/last-shift-sandbox.md` between the shared Linux profile and the contract. `benchmarks/godot-golf/task-v4.md` is in this tree. The golf evaluator README says the runner does not assemble it.

This checkout has no `runner/fixtures.py`. `runner/session.py` copies `benchmarks/<id>/fixture` into `work/fixture` when that directory exists. `runner/schedule.py` leaves `last-train-below-trailer` out of a plan unless `--allow-blocked` is set. Its comment says the scorer, the plates, and the voice route exist, and the omission stays. The two ComfyUI tasks are a `comfy` class in that file. They are not in its blocked tuple.

The fixture registry, the prompt versions, and the regular-host refusal are `~/projects/aibenchmarksuite-fixtures-judging`:

- `runner/prompt.py` there defaults to version 3. Version 4 adds `benchmarks/<id>/task.v4.md` after `task.md` and fails closed when that file is missing. The files present there are `benchmarks/godot-golf/task.v4.md` and `benchmarks/last-shift-fps/task.v4.md`. A version-4 run id ends in `-p4`.
- `runner/fixtures.py` stages repo snapshots for `comfy-golf` and `gameplay-qa`, and frozen trees for `ad-in-a-minute`, `two-box-finale`, and `noisy-subtitles`. Noisy subtitles stages `public/candidate`. The scorer sees the whole frozen tree from a path the candidate does not get. Golf's course kit is staged only when the prompt version is at least 4. A version-3 golf run starts empty.
- That registry refuses a new launch of `comfyui-game-trailer`, `comfyui-damage-states`, and `last-train-below-trailer`. All 25 tasks there have `evaluator/score.py`, including Last Train. The block text still says there is no scorer. A job already on the page is a job already started. This pass did not start one.
- `runner/session.py` there raises `HostMarkedRegular` before a receipt when the host is marked for local coding. This checkout's `runner/session.py` does not define that error.

The sandbox image named in this checkout's `runner/session.py` is `localhost/bench-sandbox:2026-11-25`. The fixtures-and-judging Containerfile places Three.js 0.187.0 at `/opt/three`. This pass did not check that path inside the loaded image, and it did not retag the image. Kokoro stays on the host CPU. The candidate reaches it through `127.0.0.1:18082`. Both checkouts' relays accept `af_heart`. The 28-voice list is on `runner-fixes` and is not merged.

The harness network is `--network=none`. The only way out is the per-run egress gate: TLS to that harness's provider names, or a raw forward to the one llama-server port of a local model. Scoring is also `--network=none`.

Web search is off unless `--search` or the matrix field `search` is set. The docstring says only the opencode and mock adapters accept it.

Harness files present in `runner/harnesses/` for this edition: antigravity, claude, codex, dsh, grok, mcode, mock, opencode, and pi.

A score file from `score.py` is that task's check. It is not a leaderboard. This manual prints none of those scores. An overview card can show an old run, including a scripted golf total. Do not promote that total unless the score file is opened again.

### Host preparation for the tasks

`scripts/host-prep.sh` is benchmark preparation, not machine setup. It assumes `setup-fleet.sh up`, `rocm-user`, and `engines` already happened.

```bash
bash scripts/host-prep.sh remote strix1 strix2
bash scripts/host-prep.sh check
bash scripts/host-prep.sh install
```

`remote` is the form from the Mac. It pipes the script over SSH. `install` runs on the host as the desktop user and does not use sudo. It installs whisper.cpp against the user ROCm, the large-v3-turbo model, Playwright browsers, ComfyUI's Qwen-Image text encoder and VAE, and an offline npm cache for fixtures that have a lockfile. Downloads are pinned by revision, size, and SHA-256.

### The bench TUI is a different tool

`setup-fleet.sh bench` is `guide/scripts/bench-tui.sh`. It runs llama-bench as a systemd user unit named `fleet-bench`. It is not `bench.py`. It is not the runner.

![Figure. `bench-tui.sh` on strix1, 23 November 2026, 11:27 pm, during llama-bench generation run 3 of 3 for the Flash Next GGUF. The line prints GPU 100 percent busy, 140.2 W socket, 97.0 °C, and memory 61.3 of 120 GiB. Do not treat the busy percent as a calibrated utilization figure: the lab dropped that counter because it reads 100 on an idle Strix Halo. The watt and temperature figures are what this screen printed during the run. They were not remeasured, and they are not a power cap.](assets/shot-bench-tui.png)
