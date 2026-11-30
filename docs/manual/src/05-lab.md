## The lab page

From the suite checkout:

```bash
python3 bench.py web --port 8765
python3 bench.py web --host strix1 --host strix2
python3 bench.py tui
python3 bench.py runs --watch
python3 bench.py web --port 8766 --watch-only
```

`web` serves the page on `127.0.0.1` and prints the URL. The default port in this checkout is 8765. `--host` is repeatable. The default host list is strix1 and strix2. `tui` needs gum. `runs --watch` redraws terminal meters for run files. `--watch-only` turns the recorder off and refuses every POST, including load, unload, smoke, and capture.

Open the printed URL on the same machine. Do not assume a port that is already taken is this checkout. On the evening of 25 November 2026 a different process was the page on port 8767. On the evening of 28 November, ports 8766, 8767, and 8768 were BenchmaXXer from `~/projects/aibenchmarksuite-fixtures-judging`, and port 8765 was this suite checkout. This edition did not start those processes and does not stop them. A process serves the code it was started with. Static page script is read per request. Python changes apply only to a process started after they were written.

`bench.py web` in this suite checkout is the shorter lab page described at the end of the next section. Halogen's load path is in the fixtures-and-judging checkout's `fleet.py`, not in this checkout. Confirmed by search on 28 November 2026: `fleet.py`, `bench.py`, and `probe_host.py` in the suite checkout do not mention Halogen. In the fixtures-and-judging `fleet.py`, Halogen starts through `halogen-serve` on port 18102, and `mem_headroom_gib` is 0 for Halogen.

### Two checkouts, two receipt folders

Each checkout writes `receipts/` and `artifacts/` beside its own `bench.py`. The suite checkout has no `lab.sqlite`. The fixtures-and-judging store uses `~/bench-data` unless `BENCH_DATA_DIR` is set, and indexes `lab.sqlite` there. The copy loop opened on 28 November reads `~/bench-data/receipts` and this suite tree's `receipts/`, and the same pair of `artifacts/` directories. It does not name a third checkout. A public receipt row in that database keeps the id, benchmark, host, selected model, returned model, prompt hash, and saved time. This pass did not run the copy.

Run one recording server. A second `bench.py web` on the same port will fail to bind. A second one on another port, pointed at the same hosts and left recording, will load and unload on those hosts and can write the same receipt id. Give it another port, its own `BENCH_SSH_CONTROL` socket, and `--watch-only` when it is only a window. `--no-recorder` on the fixtures-and-judging checkout stops the background sweep and still accepts manual POSTs.

### What the screenshots are

The four library crops below were taken 25 November 2026, about 9:36 to 9:37 pm Central, from `http://127.0.0.1:8767`, Focused mode, Models tab. Load was not clicked. The Qwen mark was cropped off the Halogen row before the file was kept. No product photo is in these crops. They were not replaced on 29 November 2026. A read-only look at the watch-only page that night showed 23 library rows, including `libstrix-inkling2-mini` and `strixfold-deepseek-v4.1-flash`. That server process was started on 27 November, so the numbers on its catalog are that process. The new crop was not kept. The rows include maker icons, and this manual does not publish those. The drawings in the preset, memory, and two-box chapters were redrawn instead.

![Figure. Engine cards, 25 November 2026, about 9:36 pm Central. Halogen shows strix1 not installed and strix2 image 0.20.7. The card subtitles are truncated by the page itself. The header says the detection source is the process executable, the source tree, and Podman.](assets/shot-engine-cards.png)

![Figure. The Halogen preset row the same evening. The row reads 112.6 GiB and 256K context. strix1 says the files are missing. strix2 says Tight, about 113 GiB with 112 free. Both Load controls look similar in the crop. On the live page that evening, strix1's Load was disabled because the files were missing, and Tight did not disable Load on strix2. The crop does not make the disabled state obvious. Left padding was added for this manual so the name is not cut off.](assets/shot-halogen-row.png)

![Figure. Models table after the StrixFold card was clicked, 25 November 2026, about 9:37 pm Central. The sentence on the screen that evening was: "StrixFold has the DeepSeek EXL3 weights and a serve script, but no library preset. This table does not start it." The search box and the "0 of 17" heading were above this crop. They were checked in the page snapshot before the shot. The preset file opened for the commit audit has the row `strixfold-deepseek-v4.1-flash`. The empty-table sentence is still in the page script for a filter that matches nothing.](assets/shot-strixfold-empty.png)

An earlier crop the same afternoon shows the two-box rows and the MoE and dense labels. Those sizes are what the page printed then. Where the preset file opened for this edition disagrees with a label, the caption says so. `flash-next` in the afternoon crop is labeled 64K. The preset file opened on 26 November lists 131072 for that row, which the page would show as 128K. The crop is the screen at 1:30 pm. It is not the preset file.

![Figure. Model library, 25 November 2026, about 1:30 pm Central. `flash-next` is labeled 88.1 GiB and 64K in this crop. `qwen27b-q6k` is labeled 256K, which matches the 262144 context in the preset file. Vision and expert counts are the page's labels from the GGUF header cache, not a new measurement.](assets/shot-moe-rows.png)

![Figure. The same afternoon. `deepseek41-flash` is loaded, 113.3 GiB, 64K, serving on strix2 while strix1 lends its GPU. `glm-flash-2box` is not loaded. "Clear both and load" is a separate control. Pressing it unloads other llama-server units on both machines.](assets/shot-two-box-rows.png)

### Fit

For llama.cpp and Strata, the fixtures-and-judging load refuses when the weight size plus 10 GiB exceeds free GTT. The 10 GiB is `HEADROOM_GIB` in that `fleet.py`. For Halogen, `mem_headroom_gib` is 0. The load refuses when the resident-file size itself exceeds free GTT. It does not add 14 GiB, and it does not add the 10 GiB allowance. The row's GiB figure is the weight files the probe summed. libstrix uses the same zero allowance, and its GiB figure is 80 percent of the GPU cap. It also refuses when another engine is up or when more than 8 GiB of GPU memory is already in use.

`load_pair` in that `fleet.py` says each machine needs about half the weights plus headroom free, and that the loader itself peaks around 20 GiB of RAM on the main. `AGENTS.md` in the suite tree says about half the weights plus 20 GiB free on each host. Both are written rules, not a measurement of one load.

### Smoke and capture

A smoke test is `POST /smoke` with `{"benchmark": "<id>", "model": "<host>/<preset>"}` or `"both/<preset>"`. In this checkout the receipt note is fixed text: the prompt reached the model, it is not a quality score, and the reply is not stored in the public receipt. `AGENTS.md` says the public receipt records host, selected model, returned model, and the prompt's SHA-256, with `max_tokens` 96. A short reply may be kept locally under `artifacts/` as kind `routing-reply`. That file is still not a speed test. Its timings are not tokens per second.

`POST /capture` asks a model that is already running for up to 1024 tokens and keeps the text locally. It does not load a model. Tokens per second are stored only when llama.cpp returns `timings.prompt_per_second` and `timings.predicted_per_second` as numbers. The page does not invent a rate from the client clock.

Load, reload, and unload change shared machines. Ask first. Smoke is the POST `AGENTS.md` calls safe without that ask. Even then, do not smoke-test a host whose GPU lock is held for someone else's run.

A read-only look at a running lab:

```bash
curl -s -H 'Host: 127.0.0.1:8765' http://127.0.0.1:8765/catalog
```

Use the port and Host value of the process you mean. The check is read-only.

How to operate the page after it is open is the next section. BenchmaXXer shows one section at a time. The screenshots above are the library page on 25 November, Focused mode. The suite checkout's page is the shorter one described at the end of that section.
