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

`AGENTS.md` still has a sentence that there is no agent runner and no scorer. That sentence does not match the tree. `runner/run.py` is a runner. Its module doc, opened for this edition, is the contract below. The 67 runner tests named in `HANDOVER.md` were not rerun for this manual.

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

Budget accepts `30m`, `1h`, `3h`, `4h`, `6h`, `8h`, `12h`, raw seconds, or a form such as `2h30m`, from 60 seconds to 48 hours. The default stall is 20 minutes without a workspace change. Smart resume is on unless `--no-resume` is set. The default cap is 3 resumes inside the same budget. A clean exit 0, a timeout, and a provider quota stop are final.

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
