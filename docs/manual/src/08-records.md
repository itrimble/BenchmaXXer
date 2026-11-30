## Safety rules that override a convenient shortcut

- Model servers stay on `127.0.0.1`. The lab stays on `127.0.0.1`.
- No sudo from an agent. If a step needs root, stop and give the operator the exact command. This manual leaves the firewall command out because it contains a link address.
- Do not unload a unit you did not start. Ask before stopping a model that is in use.
- Check free GTT and free RAM on both hosts before a load or a GPU job.
- Do not start Halogen, StrixFold, or a two-box load while a GPU lock is held.
- Do not start GPU work, including llama-bench, while a pair is using both GPUs, unless the operator said to.
- `probe_host.py` stays on the Python standard library. It is piped to the host's system Python.
- Do not commit or publish `assets/bosgame-m5.png` or `assets/icon-*.png`. They are local. The product photo is BOSGAME's, from bosgamepc.com. The icons are the makers' Hugging Face avatars. This manual uses neither.
- Do not put a link-local address, a token, or a password into a receipt, a screenshot, or this manual.
- Do not report a smoke test, a capture, or a vendor README table as this lab's score.
- Do not invent tokens per second, time to first token, or tokens per watt. If the server did not return a timing number, the page shows a dash.

## Figures copied from the 25 November notes

These charts exist so the written numbers are visible. They are not a new session.

![Figure. Decode rates as written in `HANDOVER.md` on 25 November 2026. The note under each bar is the condition that row wrote: Halogen on strix2, its own checkpoint, draft head on, machine labeled "at 55 W"; llama.cpp GGUF on strix2, build b12670, ROCm 10.2, one slot, different weights; StrixFold n=1 on both boxes; Strata on strix1 after the memory cap, top of 35.6 to 37.7; DeepSeek RPC uses 15 from a cell the source wrote as approximate. The table does not give a KV-cache type or a Vulkan-versus-ROCm flag for every row, so the chart does not add them. Not remeasured. A taller bar is not a winner.](assets/chart-decode-handover.png)

The same handover table also records Halogen prefill of 1,350 tok/s at 6.5K and 1,448 at 25.7K, with time to first token 0.18 to 0.19 seconds, on 300-token greedy generations with thinking off. llama.cpp prefill on the GGUF row is 518 and 460. StrixFold prefill is 981 tok/s on an 1,818-token prompt. Those are the table's numbers. The sample sizes are not the same, so they are not drawn as one chart.

![Figure. Lowest MemAvailable during the Strata cache test on idle strix1, copied from `bosgame/docs/CHANGELOG.md`, 25 November 2026. The third bar is the preset: `--resident-experts --expert-cache 24576`. The first bar is the rejected `auto` setting, which left 1.2 GiB and later pushed the machine into swap. GTT for the preset row was 52.1 GiB. Not remeasured for this manual.](assets/chart-strata-memory.png)

StrixFold's changelog entry for the same day records a separate run, ready 47 seconds after `up`, GTT peaked at 103.0 GiB per box, and MemAvailable fell to 8.6–9.3 GiB. Nothing else fits beside that load. The decode figures in the handover chart's StrixFold bars are that run: 60.12 tok/s code and 36.73 tok/s prose, written in the handover as 60.1 and 36.7.

## What the 26 November pass did not do

The list below is that pass. The 28 November list follows it.

- Did not probe strix1 or strix2, and did not fetch `/catalog`.
- Did not click Load, Unload, Smoke, Capture, or Clear both and load. The dashboard section was read from the web-ui `index.html` and `assets/` on 26 November. The live page was not driven.
- Did not start Halogen, StrixFold, llama-bench, or a GPU test.
- Did not read the BIOS menu back. Performance mode is the operator's report from 25 November.
- Did not remeasure any tok/s, watt, temperature, or fan figure.
- Did not re-stat the four Halogen resident files. The 112.6 GiB line is the library row in the 9:36 pm screenshot.
- Did not open the Halogen vendor flag document or changelog for this edition. The Halogen behavior above is from `halogen-serve.sh`, the preset row, and the web-ui `fleet.py`.
- Did not rerun the runner tests or open a golf score file.
- Did not list the NAS archive or confirm that the DeepSeek GGUF is still absent.
- Did not stat weight files on the hosts for a memory roster. Sizes in the appendix are the ones already captioned.
- Did not add `iommu=pt`, `amd_iommu=off`, or `GGML_CUDA_ENABLE_UNIFIED_MEMORY`.
- Did not build or publish the product site, and did not post anything.

## What the 28 November pass did

- Opened the page already running at `http://127.0.0.1:8768` and walked Overview, Telemetry, Leaderboard, Models, Run a model, Blind judging, Terminal workspace, and Benchmarks. The clicks were sidebar navigation. Load, Unload, Try model, Quick check, Capture reply, Pause, Copy, Review unloading both, Open a shell, and the machine-mode confirm were not clicked.
- Read `/catalog`, `/vitals`, `/runs`, `/store/summary`, and `/judge/queue` from that process earlier the same evening. The Host header has to include the port. A header of `127.0.0.1` without the port is rejected.
- Did not remeasure tokens per second, watts, or temperatures. The new overview crop is the light-theme page at about 5:15 pm Central. The numbers in that caption are that moment.
- Did not stop the trailer job or the ComfyUI process that the page was already showing. Did not restart SSH forwards the operator had closed. Did not start a new lab server. Ports 8765 through 8768 were already taken.
- Did not edit `~/projects/aibenchmarksuite-fixtures-judging`. That tree's design note still lists eight sections. It was left alone. That tree's copy of this manual was also left alone. It still describes the 26 November page. Terminal workspace is commit `e622e67`. Four files in that tree were still dirty after it: `assets/app.js`, `assets/splitter.js`, `assets/ui.css`, and `index.html`.

## What the commit audit added

The page walk had not read the lab history. This pass did. `fixtures-and-judging` has 180 commits since 24 November. Lab `main` is `7c41758` and has 177. The three commits only on the page branch are `19c1ad5`, `e622e67`, and `1923941`. `runner-fixes` has 21 commits on neither branch, including a lab router and a 28-voice Kokoro list. Those behaviors are not written here as current BenchmaXXer. `suite-batch-integrate` still has one unmerged commit, `f989698`, whose message says not to merge it. `last-shift-v4-held` is already in lab `main`. The `web-ui` worktree is not on disk.

The rules added from that reading, each checked in the file named with it: libstrix on port 18130 and the StrixFold library preset; the longer model-library chip row; prompt versions 3 and 4; golf's unscored course-look rating; frozen fixtures and the three tasks the registry still blocks; a 40-minute stall for `local/` models; a host marked for local coding; the warning before a second engine beside Halogen; the service worker; and the capture `bench.py` starts after a one-box load. Ports 8767 and 8768 were started before the evening commits. Static files are read per request. Python in those processes is not. This pass did not restart them, and it did not load, unload, smoke, or capture.

`docs/PROMPTS-TRACKER.md` on that branch still has 27 November open items that the later code superseded, including "golf has no look rating" and "Last Shift v4 is held." This manual follows the runner and the page files. It does not copy the tracker's scores. The bench stays blocked. Nothing in this pass clears that.

## What the source audit changed

The commit audit had read selected lab files and the commit list. It had not rewritten `README.md` or `AGENTS.md`, and one runner section in this manual had described the lab registry as if it lived in this checkout.

This pass opened the source. In this checkout, `runner/run.py` is the runner, all 25 tasks have `evaluator/score.py`, and `runner/prompt.py` takes no version. `benchmarks/godot-golf/task-v4.md` is present and is not assembled. There is no `runner/fixtures.py`. `runner/schedule.py` omits Last Train unless `--allow-blocked` is set. `runner/resume.py` still sets the 40-minute stall for `local/` models. `runner/session.py` here does not define `HostMarkedRegular`. `fleet.py` here does not start Halogen, libstrix, or StrixFold. `assets/charts.js` still lists KV-cache use, MoE routing, and Thunderbolt round-trip under "Not exposed on these boxes".

In `fixtures-and-judging`, all 25 tasks also have `score.py`. `runner/fixtures.py` freezes `noisy-subtitles` and still blocks three launches. The Last Train block string still says there is no scorer. Prompt version 4 reads `task.v4.md` (a dot, not the hyphen used in this checkout). Golf's course kit is staged only at version 4. `assets/charts.js` there charts KV-cache use and `tb_rtt_us`. A MoE row is the GGUF header. `bench.py` still refuses a POST longer than 4096 bytes. The live-session script is still read-only. A confirmed unload may stop a llama unit, the RPC worker, Halogen, libstrix, or StrixFold. It may not stop any other unit.

`README.md` and `AGENTS.md` were updated in both checkouts. This manual's runner section now names which tree each rule belongs to. That tree's design note was left as it was. Its generated HTML was refreshed from this build. This pass did not commit, restart a server, or load a model.

## What the image pass changed

The HTML rebuild had embedded the same pictures. The screenshots are still the 23–25 November crops. The build copies those from the blog posts, and each caption keeps the capture time. A read-only look at the watch-only page on port 8766 showed the current Models section, including the StrixFold row and the libstrix row. That process was started on 27 November. Its catalog figures belong to the Python it imported then. The rows also show maker icons. The crop was not kept.

Three drawings were behind the source audit. The repository card named Halogen and left out libstrix and StrixFold. The memory drawing left out the zero allowance for libstrix. The two-box drawing showed only the llama.cpp RPC pair. Those three were redrawn, and the preset-column caption date was brought in line with a drawing that already named libstrix. The start-path drawing was already current and was not changed. The two-box chapter's opening count of rows was still two, and it now names the four `boxes = 2` rows. Nothing in this pass was committed or published.
- Confirmed by search that this suite checkout's `fleet.py` does not mention Halogen, and that the fixtures-and-judging `fleet.py` starts Halogen on port 18102 with headroom 0.
- Did not add `iommu=pt`, `amd_iommu=off`, or `GGML_CUDA_ENABLE_UNIFIED_MEMORY`.
- Did not publish the product photo, the maker icons, or the diary drafts.

## Check a change without touching a GPU

From the suite tree:

```bash
bash docs/manual/check-sources.sh
```

That script syntax-checks the suite programs and the serve scripts, checks that `ttm.pages_limit=31457280` is still in both `guide/scripts/m5-ai.sh` and `guide/index.html`, and fails if `GGML_CUDA_ENABLE_UNIFIED_MEMORY` appears in `model-serve.sh`, `presets.tsv`, or either checkout's `fleet.py`. It also fails if those serve files bind `0.0.0.0`. It reads git status and prints a dirty warning. It does not SSH, and it does not decide that a preset should use Vulkan.

Shellcheck, when it is installed, covers `guide/*.sh` and `guide/scripts/*.sh`. Runner and live tests, when you mean to run them, are:

```bash
python3 -m unittest discover -s selftests/telemetry
python3 -m unittest discover -s selftests/live
python3 -m unittest discover -s selftests/runner
```

The site saver's own check, from `~/projects/aimodels-site`, is `python3 tools/agent_benchmarks.py self-test`. It refuses a stored reply. `llamabench.py run` is GPU work. Leave it alone while a benchmark holds a GPU.

## Files this edition was written from

Suite tree: `README.md`, `AGENTS.md`, `HANDOVER.md`, `Merge.md`, `suite.json`, `bench.py` (argument parser, receipt note, and `mirror_receipt`), `runner/run.py` (module doc and argument list), and a search of `fleet.py`, `bench.py`, and `probe_host.py` for Halogen.

Bosgame tree: `CLAUDE.md`, `docs/CHANGELOG.md` through the 25 November sections cited above, `guide/setup-fleet.sh` usage text and the `up` branch, `guide/scripts/model-serve.sh` through the health wait and the engine case, `guide/scripts/rpc.sh` usage text, `guide/scripts/halogen-serve.sh` header, `guide/models/presets.tsv`, and the `ttm.pages_limit` lines in `guide/scripts/m5-ai.sh` and `guide/index.html`.

The 26 November dashboard reading used a checkout at `~/projects/aibenchmarksuite-web-ui`: `fleet.py` from `probe` through `unload_pair`, the `BENCH_SSH_CONTROL` line, `bench.py` argument list, `bench_store.py` receipt copy, the `abliterated` assignment and `_recipe_engine` in `probe_host.py`, `index.html`, and the dashboard scripts `assets/app.js`, `assets/overview.js`, `assets/leaderboard.js`, `assets/model.js`, `assets/outputs.js`, and `assets/plain.js`. That directory is not on disk.

The 28 November pass re-read the live page and, in `~/projects/aibenchmarksuite-fixtures-judging`, `index.html`, `assets/app.js`, `assets/overview.js`, `assets/charts.js`, `assets/judge.js`, `fleet.py` (Halogen start, `HEADROOM_GIB`, `load_pair`), and `bench_store.py` (the receipt and artifact directories). This suite checkout's `index.html` was read for the port 8765 page. `fleet.py` here was searched for Halogen and had no match.

The commit audit re-opened, in that same fixtures-and-judging tree, `fleet.py` (libstrix and StrixFold), `strixfold.py`, `bench.py` (regular mode, the Halogen sharing warning, and the capture after a one-box load), `recorder.py`, `runner/prompt.py`, `runner/fixtures.py`, `runner/session.py`, `runner/resume.py`, `assets/app.js`, `assets/leaderboard.js`, `assets/regular-terminal.js`, `assets/sw.js`, `assets/manifest.webmanifest`, and `guide/models/presets.tsv` in the bosgame tree. `model-serve.sh` was checked for the libstrix case. The prompts tracker was read and treated as a 27 November notebook where it disagrees with those files.

The source audit re-opened, in this checkout, `README.md`, `AGENTS.md`, `runner/run.py`, `runner/prompt.py`, `runner/resume.py`, `runner/schedule.py`, `runner/session.py`, `fleet.py`, `bench.py`, `telemetry.py`, `probe_telemetry.py`, and `assets/charts.js`, and counted `evaluator/score.py` under `benchmarks/`. In the fixtures-and-judging checkout it re-opened `README.md`, `AGENTS.md`, `runner/fixtures.py`, `runner/prompt.py`, `runner/session.py`, `bench.py` (the 4096-byte POST check), `fleet.py` (Halogen, libstrix, and StrixFold stop paths), `telemetry.py`, `probe_telemetry.py`, and `assets/charts.js`. `guide/models/presets.tsv` has 23 data rows. A comment above the Qwen rows still says StrixFold has no preset row. The data row `strixfold-deepseek-v4.1-flash` is at the bottom of the file. This pass did not edit that comment.

Site tree: `tools/agent_benchmarks.py` save path and self-test.

Screenshots: the four library crops already in the suite blog draft, plus five crops from `bosgame/blog/`. Each caption has the capture time. The product photo and the maker icons were not used.

## Rebuild this manual

From the suite tree:

```bash
BUILDFLEET_LOCAL=1 bash docs/manual/build-manual.sh
```

The script warns when `git status --porcelain` is non-empty in the suite, bosgame, or lab-page checkout. It stamps each branch and `git describe --always --dirty` into the header, redraws the diagrams, copies the screenshots, and writes Markdown, HTML, EPUB, and PDF. It also copies those four files into `~/projects/bosgame/docs/manual/`. That copy is local. It is not a public deploy. The editable chapters stay in `aibenchmarksuite/docs/manual/src/`. A dirty tree still builds. The header shows the `-dirty` suffix. The lab-page checkout is `~/projects/aibenchmarksuite-fixtures-judging`.

Tools used for the 26 November 2026 build, and again for the 28 November rebuild: Pandoc 3.14, WeasyPrint 70.0, rsvg-convert 2.63.4, EPUBCheck 5.4.0, ImageMagick 7.1.2-36. `brew outdated` reported none of those formulae on 28 November.
