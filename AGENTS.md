# AGENTS.md: AI Benchmark Suite

Instructions for any coding agent (Codex, Hermes, Claude) working in this directory. Read `docs/benchmark-method.md` for
the capture and scoring plan and `docs/getting-started.md` for setup; this file is how to work here without breaking the machines it drives.

## What this is

- `suite.json`: the ordered catalog. `benchmarks` is a list of 25 entries, each `{id, title, prompt, fixture}`.
  `prompt` is a path under `prompts/`; `fixture` in `suite.json` is a legacy source-project hint, not the staged
  fixture manifest. Actual fixture staging lives in `runner/fixtures.py` and `benchmarks/<id>/`.
- `benchmarks/<id>/`: each task's `task.md`, `evaluator/score.py` (24 of 25 tasks; `last-train-below-trailer` has no
  `score.py`), and for fixture tasks either `fixture/` (`comfy-golf`, `gameplay-qa`) or `fixture.lock.json`
  (`ad-in-a-minute`, `two-box-finale`).
- The agent runner: `runner/run.py`, `runner/session.py`, `runner/fixtures.py`, `runner/schedule.py`, `runner/egress.py`.
  Stages declared fixtures before launching the sandbox container, records prompt and fixture tree SHA-256 on
  `receipt.json`, and runs `benchmarks/<id>/evaluator/score.py` on the host.
- `prompts/01-...md` to `25-...md`: the agent-benchmark prompts. The whole Markdown file is the prompt payload.
  Its bytes are hashed (SHA-256) in every smoke-test receipt, so an edit changes the benchmark. Do not reformat,
  re-wrap or "fix" a prompt unless asked; when asked, say that the hash changes.
- The model library: `bench.py` (web server and terminal client), `fleet.py` (SSH, load/unload, chat),
  `probe_host.py` (runs on each host), `index.html` and `assets/` (the browser page).
- `scripts/host-prep.sh`: benchmark-only preparation of a model host.
- `hosts/strix1.json`, `hosts/strix2.json`: toolchain inventories (compilers, ROCm, libraries, engines, runtimes,
  whisper, ComfyUI, Hermes, llama.cpp) with a `checked_at` time. `hosts/engines.json`: every alternative engine,
  its repo, pinned commit, per-host status and notes. These are snapshots, not live state. Re-check a host before
  you rely on a value, and update `checked_at` when you change an entry.

## Running the model library

```sh
python3 bench.py web --port 8765   # then open http://127.0.0.1:8765 on the same machine
python3 bench.py tui               # needs gum
python3 bench.py web --host strix1 # --host is repeatable; default is strix1 and strix2
```

- Hosts are SSH aliases (`strix1`, `strix2`). `fleet.ssh` uses one shared connection per host
  (`~/.ssh/bench-cm`, BatchMode, 6 s connect timeout). If the client runs on a host whose short hostname matches,
  that host is reached locally without SSH.
- `fleet.probe` pipes `probe_host.py` to `python3 -` on the host. **`probe_host.py` must stay standard-library
  only** (it runs with the host's system Python). It returns presets from the host's `presets.tsv`, servers from
  `systemctl --user list-units llama-server-*`, memory, GTT, package power, edge temperature, the Thunderbolt
  link address, the RPC worker state, the ufw state and which peers ufw admits on 50052.
- `model-serve.sh` and `presets.tsv` live in `~/projects/bosgame/guide` (strix2 has a copy in
  `~/.local/share/bosgame-guide/`). Presets are edited there, not here; copy both files to strix2 after a change.
- Model servers are user units `llama-server-<port>` on ports 18083-18099. The RPC worker is `llama-rpc-50052`.
- GGUF architecture (MoE or dense, total and active parameters, experts) is read from file headers and cached in
  `~/.cache/bench-suite/gguf-arch.json` on each host, keyed by path, size and mtime. "Active" excludes embedding
  lookup tables (`token_embd`, `per_layer_token_embd`); keep that rule or say clearly that you changed it.
- The engine shown for a running server comes from `/proc/<pid>/exe`, the git commit of its source tree under
  `~/.local/src`, and the build's `BUILT_ROCM` marker. Do not infer the engine from the process name.
- Speed tuning: read the earlier hill-climbs in `docs/tuning/` before starting one (what was measured, rejected and
  why; reusable harness in `docs/tuning/ink100/`). Inkling 2 Mini on libstrix (29 Nov 2026): one stream caps near
  90 tok/s on this hardware; `LIBSTRIX_TUNED=1 libstrix-serve.sh start` is the opt-in tuned mode.
- `gpu_busy_percent` reads 100 on an idle Strix Halo. Do not add it back; the cards show package power and edge
  temperature instead.

## Live interface (runs, transcripts, telemetry)

```sh
python3 bench.py web --port 8766 --watch-only   # a second, read-only lab: no recorder, every POST refused
python3 bench.py runs --watch                   # terminal meters for running benchmark cells
BENCH_SSH_CONTROL=~/.ssh/bench-cm-t python3 bench.py web --port 8766 --watch-only   # own SSH master
```

- Run folders: `--runs-dir` (repeatable); default `runs/` and `.claude/worktrees/run-clean/runs/` (from inside a
  worktree, the main checkout's too). A non-terminal `state.json` older than 30 s is shown as stale.
- Read-only GET routes in `live.py`: `/live`, `/runs`, `/run/<id>`, `/run/<id>/transcript?offset=N`,
  `/run/<id>/files`, `/run/<id>/file?path=P`. A live workspace is read on its host by `probe_workspace.py`
  (stdlib only; no symlinks followed, regular files only, 256 KiB cap); a finished one from `workspace.tar.gz`
  by exact member name. File text is returned as JSON, never served as a page.
- File preview (`assets/file-viewer.js`): images, audio, video come from `/run/<id>/media` for live runs too
  (`probe_workspace.py media`, allowlisted extensions, 8 MiB cap, base64). SVG is drawn from its text through
  `<img src="data:...">` and is never served on the lab origin. PDFs render inline in an iframe.
- Blind judging (`judging.py`, `assets/judge.js`, view 8): finished runs whose score.json lists `manual` rubric items
  become entries with a random 4-letter code. Judges see the code, the benchmark, the rubric text from
  `benchmarks/<id>/evaluator/README.md`, the workspace files and the game (extracted to `runs/play/blind/<code>`);
  model, host, harness and scripted score are revealed only after submitting. Data: `~/bench-data/judging/`
  (`entries.json`, append-only `judgments.jsonl`, one judgment per judge per entry). Rankings shows the per-item mean
  as blind-judged points next to the scripted ones.
- Showcase (`showcase.py`, `assets/showcase.js`, `#showcase`): galleries of finished model-written apps from
  head-to-head runs, built by `scripts/build_showcase.py` into `runs/showcase/<slug>/` (gitignored) from the run's
  bench-data folder; the page template is `showcase/two-model-gallery.html` (`--fragment` builds the claude.ai page
  variant). The lab origin serves only `GET /showcase` (cards from manifest.json) and `cover.jpg`;
  `POST /showcase/<slug>/open` serves the folder on the isolated preview server (own port, CSP), shown in an iframe,
  so model-written HTML never runs on the lab origin. A rebuilt folder gets a fresh preview server.
- AI judging (`judging_ai.py`, `judging_calibrate.py`): running idle lab models score the manual rubric items blind.
  Material is scrubbed of model/host/harness/engine/family names and delimited as untrusted; a judge never scores its own
  preset or family; vision items (what a player/viewer sees) get only the entry's screenshots (skipping boilerplate
  icons), no candidate text; each judge scores 3 times with shuffled material and Rankings aggregates per-judge medians;
  a judge counts for an item only if `~/bench-data/judging/calibration.json` says it passed with the current prompt hash
  (good vs degraded vs injected, or real vs blank frames with a 25% blank ceiling). Calibration and judging can both be
  run from view 8 (`/judge/ai/readiness`, `POST /judge/ai/calibrate`, `POST /judge/ai/run`); the finish watcher starts
  judging automatically when hosts are idle.
- Autoplay (`autoplay.py`): `bench.py web` opens a finished (done or failed) run's game on this Mac by itself:
  Godot projects as the game, web projects as the isolated preview in the browser; never a build. Once per run
  (`runs/play/.autoplayed.json`), never on `--watch-only`, off with `--no-autoplay`.
- `POST /run/<id>/open-native {path}` copies one allowlisted file to `runs/play/<id>/.open/` and opens it on this
  Mac (SVG via `qlmanage -p`, text via `open -t`, media via `open`). Never `.app`, `.command`, HTML or scripts.
- Telemetry: `telemetry.py` pipes `probe_telemetry.py` (stdlib only) to each host every 1.5 s while the page is
  open, and stops after 90 s without a viewer. Tokens per second come only from llama-server: `/slots` counter
  deltas (live) and its `print_timing` journal lines (per request). PPT is SoC package power, not wall power.
  Fan RPM, wall power, MoE routing, KV cache use and link latency are not exposed here; the page says so.
- The session view is read-only. Do not add anything that sends input to a running benchmark.
- `labtui.py` prints run-file values only through `clean()` (control characters replaced).
- Prompt versions: v3 (default) is frozen. `--prompt-version 4` / matrix `"prompt_version": 4` adds
  `benchmarks/<id>/task.v4.md` and stages that benchmark's v4 fixture (golf: `fixture.v4.lock.json`); v4 run ids end
  in `-p4`. Never edit a v3 task to add assets; put them in a v4 addendum. Docs: `docs/PROMPTS-TRACKER.md`.
- Machine mode: `scripts/machine-mode.py` (also the TUI's first menu item) marks a host `bench` or `regular` in
  `~/.local/state/bench-suite/mode`; `regular` lists and, once confirmed, stops sandbox containers (and with
  `--free-gpu` the model servers). The probe reports the mark as `mode`. A single run refuses a host marked
  `regular`; a matrix waits there, without holding the GPU lock, until the host is marked `bench` again.
  `regular` writes the mark before it stops anything, and a run whose container it stops ends as an operator
  stop (workspace kept, not scored) instead of resuming.
  The lab honours it too: the recorder skips a marked host, smoke tests and captures are refused there, and a
  manual load/reload/unload answers 409 `REGULAR_MODE:` until the page resends it with `confirm_regular`.
- Tests: `python3 -m unittest discover -s selftests/telemetry` (19 tests) and `python3 -m unittest discover -s selftests/live`
  (262 tests). Run both after a change to `bench.py`, `live.py` or `assets/`. `llamabench.py run` is GPU work:
  never run it while a benchmark holds a GPU.
- Dashboard settings: `POST /lab/daily` sets `daily.pin_all_boxes` and `benchmark.split_across_boxes` in
  `recipes.json`. It serialises the read-modify-write on `RECIPES_LOCK` and replaces the file through a unique
  temporary file (`tempfile.mkstemp`, fsync, `os.replace`); two switches posted together must both land, so do not
  replace it with an unlocked read-modify-write or a fixed `.tmp` name.
- Model card (`assets/model.js`): the 980px sheet's three tabs (Model card, Evaluation, Captures) are a real tab list.
  Left/Right/Home/End move between them, the panel is labelled by the selected tab, and a failed Load/Unload restores
  the button's enabled state. Values come from `/catalog`; a preset with no saved run shows `not measured`, never a
  sample number.
- App shell and assets: `/assets/` is served from a recursive map (`ROOT / "assets").rglob("*")`), which is how
  `assets/fonts/*.woff2` reaches the page and the service worker. `assets/sw.js` is cache v8 and precaches the shell,
  including the Overview machine photo; live routes (`/catalog`, `/events`, `/runs`, transcripts, media, artifacts)
  and every POST bypass the worker. Bump the cache name when you change a shell file.
- Themes: the four-option menu (Night, Day, Industry, Industry dark) writes `data-theme` on `<html>` and stores
  `lab.theme`; the boot script applies it before first paint and the Lab map reloads in the matching light or dark
  palette. Industry uses the bundled Barlow/Barlow Condensed woff2.

## Host preparation

```sh
bash scripts/host-prep.sh remote strix1 strix2   # from the Mac: pipes the script over SSH, runs install
bash scripts/host-prep.sh check                   # on a host
bash scripts/host-prep.sh install                 # on a host, as the desktop user
```

It installs, without sudo: whisper.cpp built against the user ROCm (`~/.local/opt/rocm`), its large-v3-turbo
model, Playwright browsers, ComfyUI's Qwen-Image 2.1 text encoder and VAE, and an offline npm cache for fixtures
with a lockfile. Downloads are pinned by revision, size and SHA-256. It assumes the BOSGAME guide already ran
(`setup-fleet.sh up`, `rocm-user`, `engines`). If you change a pin, verify the new size and hash on both hosts and
update the comment's date.

## Two-box rules

- A preset with `boxes = 2` in column 6 of `presets.tsv` only fits across both machines (`deepseek41-flash`,
  `glm-flash-2box`). One host serves the API (`llama-server --rpc`), the other lends its GPU (`rpc-server` on its
  Thunderbolt address). Today strix2 serves and strix1 lends; `fleet.pair_plan` keeps a running pair where it is
  and otherwise picks the host with the most free GTT that has the files.
- `rpc-server` has no authentication. `fleet.load_pair` refuses to start it unless the worker's ufw is active,
  enabled at boot and drops incoming by default (`firewall_on`), and the main host's link address is in the
  worker's admitted list for port 50052 (`rpc_allowed`). Never weaken or bypass either check, and never bind the
  worker to anything but the Thunderbolt address.
- The link rule is added once per pair by a human with sudo (`rpc.sh link` in the guide, or the `ufw allow in on
  thunderbolt0 ...` command `fleet.py` prints). Agents do not run sudo.
- **"Clear both and load"** (`evict: true`) unloads every other llama-server on both machines before loading.
  It stops models someone else may be using. Only use it when the user asked for that model in this session.
- Two-box loads go to `llama-large.slice` (systemd-oomd killed a DeepSeek load in `app.slice`), and DeepSeek
  needs `--lazy-mode on` (column 7). These live in the guide's `model-serve.sh` and `presets.tsv`.

## Safety rules

- Model servers listen on 127.0.0.1 on each host. Keep it that way: no `0.0.0.0`, no tunnels, no new open ports.
- The web server binds 127.0.0.1, rejects an unexpected `Host` header, and accepts only same-origin
  `application/json` POSTs up to 4096 bytes. Keep those checks, validate names with `fleet.check_name` and ports
  with `fleet.check_port`, and never pass request data to a shell unvalidated. Treat model output, candidate HTML,
  SVG and logs as untrusted.
- Never stop, restart or unload services you did not start, and never touch units that are not
  `llama-server-*` or `llama-rpc-50052`. Other agents and people use these machines. Ask before unloading anything
  that is running.
- GPU memory on Strix Halo is borrowed from system RAM (128 GB total, 120 GiB GPU-addressable). Before any load or
  GPU job, check free GTT **and** free RAM on both hosts (`/catalog`, or the probe). `fleet.load` adds a 10 GiB
  allowance (an estimate, not a measurement); a pair load needs about half the weights plus 20 GiB free on each.
- A model loaded across both GPUs blocks GPU tests on both hosts. Build, but do not run GPU work, while it is up,
  unless the user says so.
- No sudo. Everything here is user-level. If a step needs root, stop and tell the user the exact command.
- Do not commit or publish the BOSGAME product photo (`assets/bosgame-m5.png`) or the model icons
  (`assets/icon-*.png`, makers' Hugging Face avatars). They are for local use only. Crop them out of any
  screenshot meant for publication.
- No secrets, tokens or internal addresses in files, receipts or screenshots. The Thunderbolt link uses link-local
  addresses; keep them out of anything published.

## Current limits (say so; do not paper over them)

- A routing smoke test sends the selected prompt with `max_tokens` 96. The public receipt records host, selected
  and returned model ID, and prompt SHA-256, and drops the reply. It proves routing, nothing about quality. The
  lab also keeps that short reply locally under `artifacts/` as kind `routing-reply`. A routing reply is not a
  speed test, and its timings are not shown as tokens per second.
- `POST /capture` asks a model that is already running for up to 1024 tokens and keeps the text locally. It does
  not load a model and does not mark a task saved. Tokens per second are llama.cpp `timings.prompt_per_second`
  (prefill) and `timings.predicted_per_second` (decode) for that generation, stored only when the server returns
  them as numbers. The page does not compute a rate from the client clock. Missing timings show as an em dash.
  Neither a smoke test nor a capture is a score.
- Agent runner, fixtures and scorers: `runner/run.py` and 24 scripted scorers (`benchmarks/<id>/evaluator/score.py`)
  are in the tree. `runner/fixtures.py` stages fixtures and records their POSIX-path tree SHA-256 on `receipt.json`:
  17 tasks start empty; 2 original repo snapshots (`comfy-golf`, `gameplay-qa`) stage into `work/`; 2 ffmpeg-generated
  frozen fixtures (`ad-in-a-minute`, `two-box-finale`) verify against `benchmarks/<id>/fixture.lock.json` (bytes kept
  frozen in `~/bench-data/fixtures/<id>/`) and stage into `work/fixture/`; 4 stay blocked until real inputs exist
  (`noisy-subtitles` needs Kokoro speech, `comfyui-game-trailer` and `comfyui-damage-states` need frozen ComfyUI
  stills/masks/`models.json`, `last-train-below-trailer` has no `score.py` or chosen video/voice/music assets). Do not
  report a smoke test or capture as a benchmark result, and do not invent scores. Prefill sweeps, time to first token,
  concurrency, and tokens per watt are not measured.
- Presets under 64K context (`glm-flash`, 16K) are smoke-test only. A running server whose context is smaller than
  its recipe is flagged (`ctx_mismatch`) and can be reloaded.
- Engines: Mirai S is removed (CUDA-only kernels). Halogen (strix2) and StrixFold (two-box DeepSeek V4.1 Flash TP2,
  `strixfold.py`) are live and runnable in the lab; Strata and TensorFold are built on ROCm 10.2.0 but have not run
  a scored benchmark here. See `hosts/engines.json` before claiming otherwise.

## Checking your change

- `python3 -m py_compile bench.py library.py fleet.py probe_host.py` and `bash -n scripts/host-prep.sh` (plus shellcheck if
  installed).
- `curl -s http://127.0.0.1:8765/catalog` against a running server is read-only and shows what the page sees.
- A smoke test is the safe routing POST: `POST /smoke` with
  `{"benchmark": "<id>", "model": "<host>/<preset>"}` or `"both/<preset>"`. The Code tab adds two same-origin POSTs:
  `POST /code/run` writes the editor buffer to a temp folder on the named host and runs it with `python3` (20 s
  timeout), and `POST /code/agent` sends the file and request to the selected agent: the local lab router at
  `127.0.0.1:18150`, a host CLI (Claude, Grok, or DeepSeek `dsh headless`) in a temporary workspace, or MiniMax
  through `mmx` on this Mac. The Local model list covers every catalog preset; the router loads an idle model on
  first use, so the local request timeout is five minutes. Cloud agents send the file off-box; DeepSeek needs
  `DEEPSEEK_API_KEY` on the host.
  `POST /code/agent/stream` is the NDJSON version the page uses: it streams deltas for the local and MiniMax
  agents, and a status then the result for the host CLIs. The Write Code preview is client-side and sandboxed; it
  supports HTML, SVG, Markdown, CSS, JavaScript, JSON and text. Run remains Python-only.
  Terminal programs are `shell`, `opencode`, `claude`, `grok`, `deepseek` (the `dsh-tui` profile) and `minimax`
  (MiniMax Code `mcode`, launched through `mise exec -- mcode`). All run on the named strix host and are refused on
  a `--watch-only` server. OpenCode and Grok accept a lab preset: OpenCode runs `opencode mini --model lab/<preset>`,
  Grok maps the preset to its `lab-*` config key and runs `grok -m <key>`; the picker lists every preset in the catalog. Load, reload and unload change
  shared machines; ask first.
- This directory is a local git checkout. `git status` is the source of truth for the branch and for uncommitted files. Keep a copy of anything you replace, and report every file you changed. Do not commit `artifacts/` or `receipts/`.

<!-- lab-guide:start -->
## The Strix lab: local models for coding (generated 2026-11-28 18:33 by lab_guide.py; edit that, not this block)

Two BOSGAME M5 boxes, `strix1` and `strix2` (Ryzen AI Max+ 395, Radeon 8060S, 128 GB unified memory each, ROCm 10.2), run local models. They are a benchmark lab first and Ian's coding workstation second.

### Using a local model

- One endpoint on every machine (the Mac and both boxes): `http://127.0.0.1:18150/v1`, OpenAI Chat Completions with streaming and tool calls, any API key string. The lab router sends each request to the box that serves the model.
- In this machine's CLI configs the provider is called `lab`; the default coding model is `halogen-qwen3.8-flash-next`.
- Start a lab session with a launcher: `codex-lab`, `claude-lab`, `grok-lab`, `qwen-lab`, `pi-lab`, `hermes-lab` or `opencode-lab` (any model: `LAB_MODEL=glm-flash-fast codex-lab`). At start-up each one finds the MCP servers that act on accounts (trading, payments, DNS: robinhood, stripe, namecheap, cloudflare and similar names) and switches them off, or refuses to start where its CLI cannot, and turns telemetry off: a local model is easier to steer with instructions planted in a page or file. Prefer the launchers to the plain commands with a lab model.
- What is loaded now: `curl -s 127.0.0.1:18150/v1/models`. Boxes, GPU locks and running benchmarks: `curl -s 127.0.0.1:18150/health`.
- It passes three protocols straight through, because every engine here serves them: Chat Completions (`/v1/chat/completions`), Responses (`/v1/responses`, what Codex sends) and Anthropic Messages (`/v1/messages`). Claude Code itself stays on Anthropic; `claude-lab` starts it against the lab instead.
- **503 "benchmarks are running"**: a scored run owns the GPUs. Do not go around the router to a model port. Ian decides whether to switch a box to coding mode (dashboard Machine Mode, or `python3 scripts/machine-mode.py regular`, which stops benchmark containers).
- **404 "not running"**: the model is not loaded. Loading and unloading change shared machines: ask Ian, then use the dashboard (`http://127.0.0.1:8767` on the Mac, Models).

### Models that can be loaded

| Preset | Model | Engine | Boxes | Notes |
|---|---|---|---|---|
| `halogen-qwen3.8-flash-next` | Halogen Qwen3.8 Flash-Next | Halogen · .hgn checkpoint · 262K | strix2 | AMD-tuned engine; leads the leaderboard; 99.2% on the 22 v3 benchmarks both scored |
| `glm-flash-fast` | GLM-5.3 Flash | llama.cpp HIP · UD-IQ2_XXS · 128K | strix1, strix2 | FA + Q8 KV; 90.2% on the 22 v3 benchmarks both scored |
| `libstrix-inkling2-mini` | Inkling 2 Mini (libstrix) | libstrix · vLLM + gfx1151 kernels | strix2 | 2.8× llama.cpp decode |
| `inkling2-mini` | Inkling 2 Mini | llama.cpp · Q8_0 | strix1, strix2 | also -agent and -fast presets |
| `flash-next` | Qwen3.8 Flash-Next | llama.cpp HIP or Vulkan · UD-IQ4_XS | strix1, strix2 | Vulkan preset with DFlash2 draft exists |
| `qwen27b-q8` | Qwen3.8 27B | llama.cpp · UD-Q8_K_XL | strix1, strix2 | best non-abliterated 27B |
| `mellum` | Mellum 2.1 12B | llama.cpp · Q4_K_M | strix1, strix2 | small coding sidecar |
| `strixfold-deepseek-v4.1-flash` | DeepSeek V4.1 Flash | StrixFold TP2 · EXL3 over USB4 | strix1, strix2 | needs both GPUs free |
| `glm-flash-2box` | GLM-5.3 Flash, two-box | llama.cpp RPC across the link | strix1, strix2 | agent-sized context |
| `glm-flash-2box-fast` | GLM-5.3 Flash, two-box | llama.cpp RPC across the link | strix1, strix2 | agent-sized context |
| `flash-next-strata` | Qwen3.8 Flash-Next IQ3_S | Strata | strix1, strix2 | built on ROCm, never run |
| `qwen27b-bf16` | Qwen3.8 27B abliterated | llama.cpp · Q6_K / Q4_K / bf16 | strix1, strix2 | Q6_K has 262K context |
| `qwen27b-q4k` | Qwen3.8 27B abliterated | llama.cpp · Q6_K / Q4_K / bf16 | strix1, strix2 | Q6_K has 262K context |
| `qwen27b-q6k` | Qwen3.8 27B abliterated | llama.cpp · Q6_K / Q4_K / bf16 | strix1, strix2 | Q6_K has 262K context |
| `gemma4-heretic` | Gemma 4 26B A4B heretic | llama.cpp · Q4 / Q6_K / Q8_0 | strix1, strix2 | 3.8B active |
| `gemma4-heretic-q6k` | Gemma 4 26B A4B heretic | llama.cpp · Q4 / Q6_K / Q8_0 | strix1, strix2 | 3.8B active |
| `gemma4-heretic-q8` | Gemma 4 26B A4B heretic | llama.cpp · Q4 / Q6_K / Q8_0 | strix1, strix2 | 3.8B active |

### Media tools on the boxes

- **Video with sound** (Last Train trailer): MiniMax H3 FL2VA · bf16 (strix1, strix2); H3 text encoder · bf16 (strix1, strix2); H3 turbo LoRAs (strix1, strix2); H3 video and audio VAEs (strix1, strix2)
- **Images** (ComfyUI image benches, reference plates): Qwen-Image 2.1 · bf16 (strix1, strix2); Qwen-Image encoder · bf16 (strix1, strix2); FLUX.1-schnell · Z-Image-Turbo (strix1, strix2)
- **Music** (Trailer score): MiniMax Music 3 · fp16 (strix1, strix2); Music 3 DAV VAE (strix1, strix2); ACE-Step 1.5 · YuE2 (strix1, strix2)
- **Speech** (Dialogue, Noisy Subtitles fixture): Kokoro 82M (strix1, strix2); Fish Audio S2 Pro · Qwen3-TTS (strix1, strix2); NeuTTS Air (strix1, strix2)
- **Listening** (Caption checks): Whisper large-v3-turbo (strix1, strix2)
- **Upscaling** (1344×768 video to 1080p): SeedVR2 3B (strix1, strix2)
- **Embeddings** (Retrieval): bge-small · EmbeddingGemma 2 (strix1, strix2)
- These run through the benchmark runner (ComfyUI on each box's `127.0.0.1:8188`, Kokoro voices through `scripts/gen-vo.py`). Pinned model files and their hashes: `hosts/media-pins.tsv`.

### Rules on these machines

- Servers listen on 127.0.0.1 only. No `0.0.0.0`, no tunnels, no new open ports, no sudo.
- Take the GPU lock (`$XDG_RUNTIME_DIR/bench-gpu.lock`) before any GPU job. One engine per box beside Halogen: co-loading a second model next to it wedged the GPU once.
- Never stop, restart or unload what you did not start, and never touch `bench-run-*` containers.
- The benchmark prompts in `prompts/` are hashed into every result: do not edit or reformat them.
- The full inventory, what needs attention and the plan: the Lab map (`http://127.0.0.1:8767/#labmap` on the Mac). Details: `AGENTS.md` in `~/projects/aibenchmarksuite`.
<!-- lab-guide:end -->
