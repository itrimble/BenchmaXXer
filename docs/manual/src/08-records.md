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

## What this edition did not do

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

Web-ui tree: `fleet.py` from `probe` through `unload_pair`, the `BENCH_SSH_CONTROL` line, `bench.py` argument list, `bench_store.py` receipt copy, the `abliterated` assignment and `_recipe_engine` in `probe_host.py`, `index.html`, and the dashboard scripts `assets/app.js`, `assets/overview.js`, `assets/leaderboard.js`, `assets/model.js`, `assets/outputs.js`, and `assets/plain.js`.

Site tree: `tools/agent_benchmarks.py` save path and self-test.

Screenshots: the four library crops already in the suite blog draft, plus five crops from `bosgame/blog/`. Each caption has the capture time. The product photo and the maker icons were not used.

## Rebuild this manual

From the suite tree:

```bash
bash docs/manual/build-manual.sh
```

The script warns when `git status --porcelain` is non-empty in the suite, bosgame, or web-ui checkout. It stamps each branch and `git describe --always --dirty` into the header, redraws the diagrams, copies the screenshots, and writes Markdown, HTML, EPUB, and PDF. It also copies those four files into `~/projects/bosgame/docs/manual/`. The editable chapters stay in `aibenchmarksuite/docs/manual/src/`. A dirty tree still builds. The header shows the `-dirty` suffix.

Tools used for the 26 November 2026 build: Pandoc 3.14, WeasyPrint 70.0, rsvg-convert 2.63.4, EPUBCheck 5.4.0, ImageMagick 7.1.2-36. `brew outdated` reported none of those formulae.
