# Inkling 2 Mini on libstrix: decode tuning, 29 November 2026

The record of one hill-climb, written so the next one can start where this one stopped. Raw data: strix1
`~/bench-data/ink100-20261129/` and the Mac copy `~/bench-data/ink100-20261129/` (12 MB; logs, every result JSON,
routing logs, profiles). Harness, configs, the deployed bundle and the experiment log: `docs/tuning/ink100/`.

## Result (code output, 29 Nov evening: the current tuned mode)

Measured on code only (`codeprobe.py`: the chat template's prompt, thinking already closed, reply opened with a code
fence; 8 code prompts, greedy, 512 tokens; totals = median of 3 rounds of N concurrent streams). strix2, confirmed
on strix1 where marked. Every number below was re-measured tonight; nothing is carried over from the morning.

| | upstream recipe (libstrix 0.1.0) | morning settings | **tuned now** (`LIBSTRIX_TUNED=1`) |
|---|---:|---:|---:|
| one request, code, greedy | 71.2 tok/s | 81.7 | **84.5** (both boxes) |
| one request, code, temperature 1.0 (one fixed-seed sample) | 70.2 | 82.0 | 82.4 |
| total, 2 parallel code requests | 67.2 | 86.7 | 89.4 |
| total, 4 | 91.2 | 101.2 | 113.0 |
| total, 6 | 83.1 (4 sequences, queues) | 119.0 | **138.7** |
| total, 8 | 91.7 (4 sequences, queues) | 142.0 | **163.9** (163.4 on strix1) |
| total, 12 | - | 180.1 | 206.6 |
| total, 16 | - | 220.1 | **246.8** (248.2 deployed, strix1) |
| total, 8 requests with ~34K-token contexts (decode phase) | - | 100.8 (morning run) | **118.9** (deployed, strix1) |
| tools (20 turns) / code (10 tasks), alone and under 4-stream load | 19/20 / 10/10 (morning) | 19/20 / 10/10 | 19/20 / 10/10 |

Tuned now = 4 drafts at one request, 2 drafts for 2-16 requests, 16 sequences, pruned draft vocabulary. Prompt
reading (prefill) on strix1, one request: 1K tokens 0.49 s to first token, 8K 2.96 s, 32K 13.2 s, 64K 30.5 s
(2,100-2,700 tok/s); the same conversation plus ~150 new tokens: 0.28-0.37 s at any length.

## Morning result (planning-heavy panel; the absolute numbers are superseded)

| | upstream recipe (libstrix 0.1.0) | tuned (`LIBSTRIX_TUNED=1`) |
|---|---:|---:|
| one request, code, greedy | 63.2 tok/s | **71.7** |
| one request, code, temperature 1.0 | 52.6 | 54-61 (three runs) |
| one request, prose, greedy | 52.9 | 54.2 |
| total output, 2 parallel code requests | 67 | 79 |
| total output, 4 | 93 | 96 |
| total output, 6 | - | **116** |
| total output, 8 | 112 (8 sequences) | **137** (132 at temperature 1.0) |
| total output, 16 | 161 (16 sequences, no batched drafts) | **201** |
| total, 8 requests with ~33K-token contexts (decode phase) | - | **101** |
| tool calling (20 turns) / coding (10 tasks) | 19/20 / 10/10 | 19/20 / 10/10 |

strix1, one box. Decode tok/s from server usage counts (never stream chunks), medians.

**Correction (29 Nov, evening): these runs were not "thinking off".** Every request sent
`chat_template_kwargs: {enable_thinking: false}`, which Inkling's chat template ignores. Its switch is
`reasoning_effort` (none / minimal / low / medium / high / xhigh, or 0.0-0.99), and the default is 0.9 (high). So all
runs used high effort, and with a 384-token cap most of the "code" and "prose" panel tokens were the model planning
in its reasoning channel, not code or prose. The config-to-config comparisons still hold (the same setting
throughout); the code-versus-prose split does not mean what the tables say. Real code output, measured later the
same day (pinball test below): 74.8 tok/s for 10,376 tokens of HTML/JS, one request, temperature 1.0.

The goal was set twice. Ian first asked for 100 tok/s "with quality and accuracy for coding". The ceiling arithmetic
(below) showed one stream cannot get there on this model and box, so at 11:16 he chose **100+ tok/s of total output
across parallel coding sessions, lossless**. Measured on code output (evening), that is met from 4 parallel
sessions (113 tok/s) and not at 2 (89).

## Machine and model

- strix1: BOSGAME M5, Ryzen AI Max+ 395, Radeon 8060S (gfx1151), 128 GB unified memory, ROCm 10.2. Measured in the
  container, 4 GiB buffers: **242 GB/s read** (fp16 sum), 209 GB/s copy. Decode reads, so 242 is the number to use.
- Engine: libstrix 0.1.0 = `ghcr.io/asf0/strix-vllm` (vLLM 0.35-dev fork + gfx1151 kernels, MIT), image id
  1fc33c2a30f7, digest f0471c69. On 29 Nov the registry's `latest` was this same build; libstrix had 21 commits since,
  aimed at the fork's newer paths, so nothing newer could be used without building an image.
- Model: thinkingmachines/Inkling-2-Mini as libstrix ships it (NVFP4 experts, MXFP8 experts in layers 20-23, bf16
  attention with int4-g32 decode copies made at load, DSpark draft in `mtp.safetensors`).
  - 24 layers, hidden 2304, 128 routed experts (intermediate 1152), top-8, no shared expert, vocabulary 201,024.
  - **Looped core: layers 6-17 run three passes**, so each token makes 48 layer visits, not 24. This doubles every
    per-token weight read and is the first thing to account for in any ceiling.
  - Head (`model.llm.unembed`, bf16, 0.93 GB) is read through an int8 copy every step (2.1 ms).

## Method

The sybil-solutions inference-optimisation skill (github.com/sybil-solutions/inference-optimisation-skill), applied
as written: ceilings first, one change per config, control / candidate / control, medians, keep every failure in the
log. On this panel run-to-run noise turned out to be under 1 % (greedy, same prompts, same hashes every time), so
single wins were believable once both neighbouring controls agreed.

Tooling (all in `docs/tuning/ink100/`):

| file | what it does |
|---|---|
| `ink100.sh` | takes the lab GPU lock, starts one hand-made container per config on 127.0.0.1:18131 (served name `ink100`, so the lab router never sends coding traffic to it), benches, stops, drains |
| `configs/*.env` | one file per experiment: `K` (drafts at one request), `SCHED`, `SEQS`, `ENVS`, `MOUNTS`, `PROF`, `AGG` ... |
| `harness/wt_bench.py` | the lab's 27 Nov decode harness: 3 code + 3 prose prompts, greedy, 384 tokens, output hashes |
| `probe.py` | code prompts one at a time with `/metrics` deltas: tok/s, **tokens per step, ms per step** |
| `agg.py` / `agg2.py` | N concurrent code requests; total output per wall second. agg2 gives each stream its own cold 16-35K real-code context and reports decode-phase and wall totals, peak running/waiting, failure and loop flags |
| `diverge.py` | greedy runs with top-2 logprobs; first divergence against a reference and the reference's margin there (`runconc`: all prompts at once) |
| `union.py` + `bundle/inkling2_moe.route-log-overlay.py` | logs routed expert ids in eager runs; counts the expert union a verify reads |
| `verify-preset.sh`, `final-check.sh`, `control-check.sh` | the end checks through the real `libstrix-serve.sh` |
| `summarize.py` -> `results.tsv` | one row per run |

## Ceilings (THEORY.md has the working)

Bytes per plain step at short context: experts 48 visits x 40.8 MB = 1.96 GB, attention (int4) ~0.84 GB, head
(int8) 0.47 GB, small tensors ~0.05 GB. Plain decode ceiling ~64-80 tok/s; measured 47.9.

Speculative decoding: tok/s = tokens per step / step time. Verifying k+1 rows reads the **union** of the rows'
experts. Measured directly with the routing log: consecutive tokens share experts, and a 4-row verify reads **19.6
experts per visit, 2.45x one token** (independent routing would be 29). The expert kernel's time ratio is the same
2.48x, so it already reads each expert once per tile and holds ~188 GB/s at 4 rows: the extra bytes are the model's.

For 3 drafts and the pruned draft: 6.33 GB per step = 26.2 ms at 242 GB/s. The code panel accepts 2.81 tokens per
step, so one stream's ceiling is ~107 tok/s with every kernel at 100 % and no gaps, ~90 at realistic efficiency.
Measured: 38.9 ms per step, 71.7 tok/s. 100 needs a 28.1 ms step.

Two boxes do not help one stream: Thunderbolt RTT 0.092 min / 0.434 avg ms over 200 pings; tensor parallel needs two
all-reduces per layer visit, ~96 per step, at least 9 ms at the best RTT. Two boxes are two replicas.

## Where the time goes (torch profiler; kernels inside HIP graphs are traced on this ROCm)

| per step | no drafts (19.4 ms) | 3 drafts (33.8 ms verify graph + ~5 ms draft graph) |
|---|---:|---:|
| NVFP4 expert GEMV, 44 visits | 8.4 ms (~188 GB/s, 78 %) | 21.0 ms |
| MXFP8 expert GEMV, 4 visits | 1.2 | 3.3 |
| attention projections, int4 copies | 3.4 | 3.6 |
| target head, int8 copy | 2.1 | 2.1 |
| draft head (int8) / draft layers / Markov fold | - | 2.1 / 1.2 / ~1.8 (before pruning) |
| ~48 small kernels per layer visit (norms, routing, conv, attention) | ~4.1 | ~2 |

Summaries: `docs/tuning/ink100/profiles/`. Full traces (109 and 52 MB): strix1
`~/bench-data/libstrix-cache/cache/prof-prof-k{0,3}/`.

## What was tried

Accepted (each beat both neighbouring controls):

1. **3 drafts at one request** (recipe: 2): code 63.2 -> 67.1 (+6 %), prose flat. 2.44 tokens per step, 40.5 ms.
2. **Pruned draft vocabulary**: the DSpark draft computes its base logits and Markov bias for 32,939 rows only and
   maps its pick back to target ids; the target still verifies with its full head. Code 67.1 -> 71.8 (+7 %).
   16,586 rows did the same on code (72.1); 32K kept for coverage. Token list from 17.7M tokens of source and
   Markdown (22 languages); the first 32,768 ids cover 99.74 % of 4.9M held-out tokens.
3. **16 sequences** (recipe: 4) and **1 draft at 2-16 requests** (recipe: none): 8 requests 112 -> 136, 16 -> 201.
   1 draft at 2-4 only: 2 requests 67 -> 81, 8 unchanged at 112.

Rejected, with numbers (do not rerun without a new reason):

| lever | result |
|---|---|
| `STRIX_INKLING2_W4_HEAD=1` (int4 target head) | plain step +4.6 %; with drafts code -8 % (acceptance 1.44 -> 1.26: the draft was trained against the bf16 head); lossy |
| 1 / 4 / 5 / 7 drafts at one request | 56.1 / 66.1 / 55.0 / 46.3 code; 5+ drafts make verify batches of 6+ rows, which leave the int4 attention path (<= 5 rows) |
| `--async-scheduling` | 0 % |
| `--max-num-seqs 1` | 0 % |
| `--max-num-batched-tokens 2048` | 0 % on decode (it does enlarge the KV pool, per libstrix's notes) |
| 2 drafts at 2 requests | inside noise of 1 draft |
| newer image, int8 KV, FP8 draft head, adaptive verification | not available: no newer published image; adaptive verification exists in this vLLM but the Inkling speculator asserts it off |
| tensor parallel over Thunderbolt | ruled out by RTT, not run |

## Quality

- Greedy outputs change with any draft setting, the upstream recipe included, because a verify of k rows runs other
  kernels than a one-row step. So output hashes are not the gate. `diverge.py` instead checks the first differing
  token against the no-draft run: for one request, the recipe and the tuned config diverge only where the reference's
  top two tokens are within 0.03-0.24 nats.
- `wt_quality.py` (20-turn tool conversation, 10 coding tasks with hidden asserts, greedy, default reasoning effort): no drafts,
  recipe and tuned all 19/20 tool choice, 16/17 tool turns, 13/13 round trips, 100 % parse and schema, 10/10 code.
- Under a 4-stream background load: recipe 9/10 code, tuned 9/10 then 10/10; the miss in both is task 7 running to
  the 4,096-token limit (the model card warns about long loops). Tools unchanged.
- **Open:** with 8 requests at once, runs with batched drafts part from the no-draft reference earlier (tokens
  31-72) than the plain recipe (tokens 11-272, mostly later), always where the reference's top two tokens are within
  0.06-0.44 nats (recipe: 0.00-0.09). Measure: `diverge.py compare` reference margin at the first differing token,
  recomputed for every run on 29 Nov evening (the morning text quoted the candidate's own margin, 0.2-1.1 vs
  0.06-0.5, a different quantity). Likely kernel-path numerics (larger verify batches), not proven. The
  conservative alternative is drafts at one request only: 109 tok/s total at 8 requests on code (evening).

## Deployed

- `bosgame/guide/scripts/libstrix-serve.sh` and a new `libstrix-ink100/` beside it, in all five copies (Mac;
  `~/projects/bosgame/guide` and `~/.local/share/bosgame-guide` on each box). Backups:
  `~/.local/state/bench-backups/20261129-ink100/`. Copy in this repo: `docs/tuning/ink100/bundle/`.
- **Evening update (18:09):** the tuned schedule became `[[1, 1, 4], [2, 16, 2], [17, 64, 0]]` (was
  `[[1, 1, 3], [2, 16, 1], [17, 64, 0]]`) in all five copies, sha256 `6adc3433`. Backups of the morning script:
  `~/.local/state/bench-backups/20261129-evening/` on each box, Mac `~/bench-data/ink100-20261129/deploy/`.
  Restarted on strix1 and checked: start log shows the pruned draft and the new schedule; 84.5 tok/s code greedy.
- **Opt-in**: `LIBSTRIX_TUNED=1 libstrix-serve.sh start` starts the tuned mode; without it the preset is the plain
  0.1.0 recipe, so scored benchmark runs of `libstrix-inkling2-mini` did not change. Whether it becomes the default
  or its own preset is Ian's call.
- The script checks `libstrix-ink100/SHA256SUMS`, refuses to pull images, and on strix1 (image copied in with
  `podman save | podman load`, which drops the registry digest) uses the image by id.
- The overlay is the image's own `vllm/models/inkling2/speculator.py` plus one function; it is only valid for this
  image. A new strix-vllm needs it rebuilt from that image's file.

## Gotchas met on the way

- **Profile step time is the verify graph only.** The draft graph and scheduling add ~5 ms. Measure ms per step from
  `/metrics` (`spec_decode_num_drafts`) and request wall time, not from the profile's top row.
- **Do not subtract time to first token twice.** wt_bench's tok/s already excludes it; an early "34.6 ms" step was
  this mistake (real: 38.9 ms) and made the ceiling look lower (91) than it is (107).
- **vLLM spec counters are cumulative** per server; take deltas around each request.
- **zsh history modifiers**: `"$SP:ro"` in zsh reads `$SP:r` (strip extension). Two configs got a mangled mount and
  silently ran without the overlay. Check the start log for `ink100: draft vocabulary pruned` on every run.
- **`set -o pipefail` + `grep -q`** on `podman logs` returns failure on a match (grep exits, podman gets SIGPIPE).
- Inserting a module-level function into the middle of a class file moves the class's later methods into the
  function; the speculator then fell back to the parent class and crashed at start.
- Editing a running bash script in place breaks it; write a new file and `mv` it over.
- A 6-row verify (5 drafts) leaves the int4 attention path (`_W4_MAX_ROWS = 5`): speed and numerics both change.
- Cold long contexts dominate wall-clock totals (8 x 33K-token prefills: 22 tok/s wall against 101 decode-phase).
  Report both; in a session most of the context is a prefix-cache hit after the first turn.

## Real-task test (29 Nov, evening): an original pinball game in one HTML file

Ian's prompt (a single-file canvas pinball game with flippers, plunger, bumpers, drop targets, spinner, missions,
Web Audio, high score), asked for an original space-themed table rather than a copy of an existing game. Tuned mode
on strix1. Files: Mac `~/bench-data/ink100-20261129/pinball/`.

- Through the chat API, at effort "high" (default) and at "none": 24,000 tokens of planning each, no code
  (finish=length), 50-51 tok/s. Inkling 2 Mini overthinks a large task even at effort none.
- Two phases on strix1's raw completions endpoint (what the llama.cpp `-fast` presets do with a reasoning budget):
  plan up to 4,096 tokens at effort low (52.2 tok/s, 78.5 s), close the thinking, open a ```html block:
  **10,376 tokens of code at 74.8 tok/s in 138.7 s**, 615 lines, every requested class present, no script errors.
- Played headless (Puppeteer): table renders; flippers, launch at moderate power, scoring, high score and Enter
  restart work. Two bugs: a full-power launch bounces back down the plunger lane and drains; a floor segment under
  the left outlane traps the ball for good.
- The lab router's model list on the Mac was empty because `~/.cache/lab-router/` (its SSH control-socket folder)
  had been deleted; recreating it fixed it.

## Evening re-tune on code output (29 Nov, 16:11-18:09, both boxes)

Why: the morning panel was mostly reasoning text (see the correction above), and the draft count depends on what the
text looks like. Ian approved pausing Halogen on strix2 (`podman stop`, restored with `podman start halogen-18102`
at 18:08, checked through the router) so both boxes could run configs in parallel, each with its own controls.

- Round 1 (one request): 2 / 3 / 4 / 5 drafts = 74.0 / 81.6 / **84.5** / 77.6 tok/s greedy; tokens per step 2.57 /
  3.18 / 3.68 / 4.08; ms per step 34.7 / 38.9 / 42.9 / 52.5. 4 drafts identical on both boxes. At temperature 1.0,
  3 and 4 drafts tie (82.0 vs 82.2-82.5).
- Round 1 (batches): no drafts for 2+ requests costs a third at 8 (108.7 vs 142); 2 drafts at 2-4 requests: +11 % at 4.
- Rounds 2-3: 2 drafts at 2-8 requests: 8 requests 142 -> 163.4 / 163.7 (strix1 / strix2); 2 drafts at 2-16:
  12 requests 180 -> 207, 16 requests 220 -> 245-247. Single-request controls stayed within 81.4-81.8 all evening.
- Quality (strix1): new settings, tools 19/20, 16/17, 13/13, 100 % parse and schema, code 10/10, alone and under
  4 code streams. Morning settings tonight: the same under load; its alone run was killed by the memory guard (see
  gotchas), so its alone result is the morning's. Concurrent divergence (8 streams, `diverge.py runconc`): the new
  settings part from the no-draft reference at exactly the same tokens as the morning settings, where the
  reference's top two are within 0.06-0.44 nats; the recipe within 0.00-0.09. Not worse than the morning settings.
- Deployed-preset check (18:23-18:31, strix1, through `libstrix-serve.sh`, `deployed-check.sh`): 8 code requests
  165.6 tok/s, 16: 248.2 (strix2 test container: 163.9 / 246.8); 8 requests with ~34K-token cold contexts:
  118.9 tok/s decode phase (morning settings 100.8), 21.4 wall, no loop or failure flags. MemAvailable fell from
  12 to 10 GiB during the long-context run, 1 GiB above the memory guard: watch it on strix1.
- Not re-measured with the new settings: the 16K long-context run, temperature-1.0 totals.
- Data: Mac `~/bench-data/ink100-20261129/out-strix{1,2}/`, `logs-strix{1,2}/`, `finaltable.py`,
  `codesummary.py`; harness additions in `docs/tuning/ink100/` (`codeprobe.py`, `prefill.py`, configs `c-` to `u-`).

Gotchas from the evening:

- **strix-vllm's memory guard** stops the engine when host MemAvailable drops below 9 GiB (`STRIX_MIN_AVAIL_GB`).
  With libstrix at 0.80 GPU use, strix1 sits at 11-13 GiB free, and a `mutagen-agent` (2.6 GB, not started from
  this Mac) plus a desktop browser took it under: one start refused and one quality run killed mid-way. strix2 has
  more headroom.
- **Do not run anything memory-hungry on a box serving tuned libstrix.** At 18:32 a Remotion/Chromium test render on
  strix1 took MemAvailable under 9 GiB and the guard stopped the deployed server (exit 137); restarted 18:53.
- **vLLM defaults to `seed=0`**, so temperature-1.0 runs repeat exactly across restarts: one sample, not a spread.
- **`pgrep -f` over `ssh host '... && ...'`** matches the remote `bash -c` that carries the pattern; use a single
  command (bash execs it) or `pgrep -x -f` with the full command line.
- **`ssh -T` inside `ssh host 'bash -s' < script`** eats the rest of the script from stdin; use `ssh -n`.

## Sixteen real apps at once: tuned Inkling (strix1) against Halogen (strix2), 29 Nov 19:05-19:23

Ian asked whether the 16-session number meant 16 different artifacts (it did not: 512-token requests over 8
prompts). So: 16 different original single-file web apps (`art16.py` prompt list: tide pool, focus timer, orbit
sandbox, Markdown notes, maze lab, unit converter, fireworks, habit grid, rocket lander, Kanban, sort visualiser,
typing trainer, pixel editor, ore drone, expense splitter, weather board), all started at once, temperature 0.7,
planning capped at 2,048 tokens, code up to 12,000. Inkling through the deployed tuned preset (raw prompt checked
against the chat template, effort low); Halogen through its chat API (`reasoning_effort: low`,
`max_thinking_tokens: 2048`; 4 KV slots, so 12 requests queue inside the server). Each box held its GPU lock.
Then one app (orbit sandbox) alone on each. Every page loaded in headless Chrome (`smoke.mjs`: script errors,
visible elements, canvas pixels, screenshot). A load check, not a play test.

| | Inkling 2 Mini, tuned (strix1) | Halogen Qwen3.8 Flash-Next (strix2) |
|---|---:|---:|
| all 16 finished | **5 min 34 s** | 10 min 35 s |
| first app finished | 3 min 17 s | **1 min 48 s** |
| total output | **209 tok/s** (69,780 tokens) | 126 tok/s (79,906 tokens) |
| each app's code speed while the batch ran | ~15 tok/s (16 at once) | ~34 tok/s (4 at once) |
| one app alone, code | 87.5 tok/s | **101.6 tok/s** |
| planning tokens, median / max | 179 / 467 | 255 / 841 |
| code tokens, median (range) | 4,227 (2,815-5,063) | 4,519 (3,125-6,635) |
| closed file, no cap hit | 16/16 | 16/16 |
| loads with no script errors | **16/16** | 15/16 (unit converter: `TypeError` at load, empty unit lists) |

Reading: one task at a time, Halogen writes faster; a batch of many, the tuned Inkling clears it in half the time
because it runs 16 at once against Halogen's 4. The two boxes together, split by model, wrote 335 tok/s. Strix1's
MemAvailable never fell below 12 GiB; the guard did not trip. Apps, screenshots and contact sheets: Mac
`~/bench-data/ink100-20261129/apps-{inkling,halogen}/`; summaries and contact sheets in `docs/tuning/ink100/apps16/`.

The 32 apps (plus the pinball pair below) are viewable in the dashboard's Showcase view (branch `showcase-view`,
`scripts/build_showcase.py`) and on Ian's private claude.ai page.

## Pinball on both boxes, 29 Nov 20:40-20:45

The 14:28 pinball prompt (`ink100/pinball-both/prompt.txt`, an original space table) once on each box, each alone,
at the same time: plan up to 4,096 tokens, code up to 20,000, temperature 0.7 (`both.py`, `both.sh`; each held its
box's GPU lock). Inkling: tuned deployed preset, raw two-phase prompt like the 14:57 run. Halogen: chat API,
`reasoning_effort: low`, `max_thinking_tokens: 4096`. Then a scripted play test in headless Chrome (`playtest.mjs`:
Enter, hold Space, tap the flippers for about 20 s) and a ball trace after plunger holds of 150 / 350 / 600 / 1,200 ms
(`balltrace*.mjs`), reading the game object's ball position every 100-150 ms.

| | Inkling 2 Mini, tuned (strix1) | Halogen Qwen3.8 Flash-Next (strix2) |
|---|---:|---:|
| planning | 2,504 tokens, 51.4 s | 618 tokens, 7.8 s |
| code | 7,022 tokens at 83.6 tok/s | **11,671 tokens at 97.7 tok/s** |
| file | 385 lines, closed block | 1,103 lines, closed block |
| wall | 137.3 s | 127.7 s |
| script errors on load | none | none |
| plays | **yes**: 1,700 after launch, 8,600 with a mission complete, game over at 25,600 | **no**: the ball never leaves the launch lane |

Halogen's bug: the top arch's right end point (540, 180) sits inside the plunger lane (x 530-560). At every pull the
ball rises to about y 190, hits it and falls back with `ballInPlunger` already false, so it can neither be relaunched
nor drain; the score stays 0. The 14:57 Inkling game, re-tested the same way: plays with a short or medium pull (the
ball goes over the arch, scores), a full pull drains it at once, as recorded above. One sample per model at 0.7, so a
data point, not a verdict. Verdicts: `ink100/pinball-both/verdicts.json`; frames: `playtest-grid.jpg` (rows: tuned
Inkling, Halogen, the 14:57 Inkling game).

## Pinball rounds 2-4 and Halogen vision, 29 Nov 21:32 - 30 Nov 08:35

Three more pinball rounds, one table per model each, played the same way as the 20:40 pair plus a few extra
probes. Files: `ink100/pinball-rounds/` (scripts, prompts, fix messages, style briefs, stats, smoke and play-test
JSON, `verdicts.json` key `rounds`, `playtest-grid.jpg`). The games themselves and every frame are in the Mac
archive (`~/bench-data/ink100-20261129/pinball/`), not in git. Ian's own reference images are not committed anywhere.

**Halogen vision.** Halogen on strix2 had no vision tower. With Ian's approval (22:26) the vision file
`qwen38-flash-next-vision.hgn` (897,916,416 bytes, recorded in `VERIFIED`) went in beside the checkpoint, and
strix2's `halogen-serve` got an opt-in switch: `HALOGEN_VISION=1 halogen-serve start 18102`. A plain start is still
text-only. Cost: 0.84 GiB resident plus up to 1.14 GiB scratch; a 1280x800 image is about 1,000 prompt tokens.
Text output before and after was byte-identical (same hash, about 115 tok/s). Probes (Mac archive `vision/`): a
shapes picture, both right (Inkling 3.2 s, Halogen 3.6 s); mapping a pinball table screenshot to coordinates, both
within about 0.02 of the true positions. Inkling took 29 s and called the top lanes bumpers and added two lanes that
are not there; Halogen took 15.5 s and missed one of four lanes.

**The rounds.**

1. *Four-section prompt* (21:32, `prompt-sections.txt`, `sections.py`): layout data as JSON, a game design, the game
   as one `index.html`, then assets and next steps. Original neon table; plan up to 4,096, reply up to 24,000,
   temperature 0.7.
2. *Style brief from a picture* (22:38, `prompt-styled-*.txt`): each model first wrote a style-only brief from one
   picture of a pinball table's art (`brief.py`; colours, glow, materials, mood; no names, characters or layout;
   Inkling 15 s, Halogen 12 s), then got the round 1 prompt with its own brief inserted. Two other reference pictures
   Ian sent (a screenshot and a parts diagram of an existing table) were not used: they would have made the result a
   recreation of that game.
3. *One fix turn* (30 Nov 08:19, `fix.py`, `fix-msg-*.txt`): the round 2 conversation (the prompt and the model's own
   reply, plan left out) plus a play-tester's description of the launch failure, asking for the complete corrected
   file. Plan up to 3,072, reply up to 24,000, temperature 0.7.

| | Inkling 2 Mini, tuned (strix1) | Halogen Qwen3.8 Flash-Next (strix2) |
|---|---|---|
| 1: plan / reply | 2,145 / 7,882 at 78.1 tok/s, 311 lines | 1,072 / 15,479 at 96.8 tok/s, 1,046 lines |
| 1: layout JSON parses | yes | no (contains `Math.PI - ...`) |
| 1: plays | no: ball goes up the launch lane and straight back down | no: ball flies off the top (no top wall) |
| 2: plan / reply | 1,268 / 7,964 at 76.7 tok/s, 339 lines | 1,581 / 17,036 at 95.3 tok/s, 1,311 lines |
| 2: layout JSON parses | yes | no (same) |
| 2: plays | no: same lane failure, each launch costs a ball | no: ball falls out of the lane's bottom, Game Over at 0 in about a second, counter -4 |
| 3: prompt / plan / reply | 8,919 / 1,239 / 6,977 at 95.7 tok/s, 343 lines | 17,896 / 3,097 / 13,658 at 104.5 tok/s, 1,283 lines |
| 3: plays | no | no |

No script errors on load in any of the six. All six replies finished (`stop`); rounds 1 and 2 had all four sections, and round 3 asked only for the file and a change list.

**Why the fix turns failed** (checked at runtime with `causetrace.mjs` and `entertrace.mjs`, not just read):

- Inkling removed the lane's top cap and added a deflector, and the ball now reaches the top (y about 51). But the
  lane's left wall still runs the full height, (392,24)-(392,776), and the new deflector (392,94)-(444,24) joins the
  two lane walls, so the lane is sealed. The ball drops back and drains; the counter shows BALLS -1 at game over.
- Halogen's change list says the lane floor `[462,680,490,680]` "was already present in the walls array". It is only
  in the drawing code. The ball falls through it, and `drainBall` then runs four times in one frame (once for the
  live ball, then on three more physics substeps for the ball that has already drained), so all three balls go at
  once. Its other fix did work: the counter now stops at 0.

**Tally.** Nine one-file pinball tables so far (the 14:57 Inkling game, the 20:40 pair, and these six). Two can be
played, both Inkling's (14:57 and 20:40). The launch lane is the recurring failure. Caveats: one sample per model
per round at temperature 0.7; the fix message was written by the tester (us) from the play test, so it names the
symptom, not the cause; the fix turn's plan cap was 3,072 against 4,096 before; Inkling's fix turn ran right after
a server restart (below).

**strix1 memory guard, 30 Nov.** strix-vllm's guard (host MemAvailable below 9 GiB) stopped the tuned Inkling server
twice: at 08:19:03, one second into the first fix request (an 8,919-token prompt), and at 08:28:10 while idle, five
minutes after the rerun finished. The rerun itself ran at exactly 9 GiB. With the server down strix1 has 110 GiB
available (Ian's `mutagen-agent` 2.3 GB and the desktop browser are the only large processes), so the margin is the
server's own footprint: its container peaked at 18.4 GiB this morning against 15.8 GiB over the 13 h before.
`GPU_UTIL=0.77` in the environment does nothing because `libstrix-serve.sh` hard-codes
`--gpu-memory-utilization=0.80`. Left stopped at 08:35 for Ian to decide; the router no longer lists it.

## Blog material

- Draft (passes `blog-check.sh`, not submitted): `content/blog/2026-11-29-inkling-past-100-tokens/post.md`, rewritten
  in the evening around the code-output numbers. Assets: 7 captioned images (Terminal tables, the pinball game in
  Safari, the loaded settings, two profile/routing tables, one Remotion chart still) and one Remotion MP4 with a
  poster. X drafts and their clips: `content/x/posts.md`, `content/x/media/2026-11-29/` (square and vertical).
- Clips: `posts/remotion` compositions `SessionTotals`, `SessionTotalsStory`, `ReadThenWrite`; their numbers live
  in `src/facts.ts`. The evening screenshot scripts are in the Mac archive under `shots-evening/`.
- The morning chart `inkling-totals-by-session.png` was dropped (planning-text numbers); it is kept in the archive.
- Still to do before publishing: a day `index.md`, the product-diary branch and PR, and the mini's signature.

## Next levers, ranked

1. A planning budget for coding requests through the lab router and launchers (plan, then write): in a real turn the
   model's planning, not decode speed, is the biggest wait.
2. strix2 as a second replica (doubles totals; strix2 runs Halogen, one engine per box).
3. The scored suite's coding tasks on the tuned mode, before it becomes the default.
4. Expert GEMV efficiency, 78 % -> ~90 % of read bandwidth: ~3 ms a step (kernel work in libstrix csrc).
5. The ~3-5 ms between and around graphs (scheduling, sampling, rejection).
6. A newer strix-vllm (int8 KV halves long-context KV reads; FP8 draft head) once an image exists.
