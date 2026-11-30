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

Open the printed URL on the same machine. Do not assume a port that is already taken is this checkout. On the evening of 25 November 2026 a different process, started from `aibenchmarksuite-web-ui`, was the page on port 8767. This edition did not start that process and does not stop it. A process serves the code it was started with. Static page script is read per request. Python changes apply only to a process started after they were written.

`bench.py web` in this suite checkout is the lab described by `AGENTS.md`: catalog, smoke, capture, and the live run views. Halogen's load path is in the web-ui checkout's `fleet.py`, not in this checkout. Confirmed for this edition by search: `fleet.py`, `bench.py`, and `probe_host.py` in the suite checkout do not mention Halogen.

### Two checkouts, two receipt folders

Each checkout writes `receipts/` and `artifacts/` beside its own `bench.py`. The suite checkout has no `lab.sqlite`. The web-ui checkout's store uses `~/bench-data` unless `BENCH_DATA_DIR` is set, and indexes `lab.sqlite` there. When that store copies files, it reads both `aibenchmarksuite-web-ui/receipts` and `aibenchmarksuite/receipts`, and the same pair of `artifacts/` directories. A public receipt row in that database keeps the id, benchmark, host, selected model, returned model, prompt hash, and saved time.

Run one recording server. A second `bench.py web` on the same port will fail to bind. A second one on another port, pointed at the same hosts and left recording, will load and unload on those hosts and can write the same receipt id. Give it another port, its own `BENCH_SSH_CONTROL` socket, and `--watch-only` when it is only a window. `--no-recorder` on the web-ui checkout stops the background sweep and still accepts manual POSTs.

### What the screenshots are

The four library crops below were taken 25 November 2026, about 9:36 to 9:37 pm Central, from `http://127.0.0.1:8767`, Focused mode, Models tab. Load was not clicked. The Qwen mark was cropped off the Halogen row before the file was kept. No product photo is in these crops.

![Figure. Engine cards, 25 November 2026, about 9:36 pm Central. Halogen shows strix1 not installed and strix2 image 0.20.7. The card subtitles are truncated by the page itself. The header says the detection source is the process executable, the source tree, and Podman.](assets/shot-engine-cards.png)

![Figure. The Halogen preset row the same evening. The row reads 112.6 GiB and 256K context. strix1 says the files are missing. strix2 says Tight, about 113 GiB with 112 free. Both Load controls look similar in the crop. On the live page that evening, strix1's Load was disabled because the files were missing, and Tight did not disable Load on strix2. The crop does not make the disabled state obvious. Left padding was added for this manual so the name is not cut off.](assets/shot-halogen-row.png)

![Figure. Models table after the StrixFold card was clicked, 25 November 2026, about 9:37 pm Central. The sentence on the page is: "StrixFold has the DeepSeek EXL3 weights and a serve script, but no library preset. This table does not start it." The search box and the "0 of 17" heading were above this crop. They were checked in the page snapshot before the shot.](assets/shot-strixfold-empty.png)

An earlier crop the same afternoon shows the two-box rows and the MoE and dense labels. Those sizes are what the page printed then. Where the preset file opened for this edition disagrees with a label, the caption says so. `flash-next` in the afternoon crop is labeled 64K. The preset file opened on 26 November lists 131072 for that row, which the page would show as 128K. The crop is the screen at 1:30 pm. It is not the preset file.

![Figure. Model library, 25 November 2026, about 1:30 pm Central. `flash-next` is labeled 88.1 GiB and 64K in this crop. `qwen27b-q6k` is labeled 256K, which matches the 262144 context in the preset file. Vision and expert counts are the page's labels from the GGUF header cache, not a new measurement.](assets/shot-moe-rows.png)

![Figure. The same afternoon. `deepseek41-flash` is loaded, 113.3 GiB, 64K, serving on strix2 while strix1 lends its GPU. `glm-flash-2box` is not loaded. "Clear both and load" is a separate control. Pressing it unloads other llama-server units on both machines.](assets/shot-two-box-rows.png)

### Fit

For llama.cpp and Strata, the web-ui load refuses when the weight size plus 10 GiB exceeds free GTT. The 10 GiB is `HEADROOM_GIB` in that `fleet.py`. For Halogen, `mem_headroom_gib` is 0. The load refuses when the resident-file size itself exceeds free GTT. It does not add 14 GiB, and it does not add the 10 GiB allowance. The row's GiB figure is the weight files the probe summed.

`load_pair` in the web-ui `fleet.py` says each machine needs about half the weights plus headroom free, and that the loader itself peaks around 20 GiB of RAM on the main. `AGENTS.md` in the suite tree says about half the weights plus 20 GiB free on each host. Both are written rules, not a measurement of one load.

### Smoke and capture

A smoke test is `POST /smoke` with `{"benchmark": "<id>", "model": "<host>/<preset>"}` or `"both/<preset>"`. In this checkout the receipt note is fixed text: the prompt reached the model, it is not a quality score, and the reply is not stored in the public receipt. `AGENTS.md` says the public receipt records host, selected model, returned model, and the prompt's SHA-256, with `max_tokens` 96. A short reply may be kept locally under `artifacts/` as kind `routing-reply`. That file is still not a speed test. Its timings are not tokens per second.

`POST /capture` asks a model that is already running for up to 1024 tokens and keeps the text locally. It does not load a model. Tokens per second are stored only when llama.cpp returns `timings.prompt_per_second` and `timings.predicted_per_second` as numbers. The page does not invent a rate from the client clock.

Load, reload, and unload change shared machines. Ask first. Smoke is the POST `AGENTS.md` calls safe without that ask. Even then, do not smoke-test a host whose GPU lock is held for someone else's run.

A read-only look at a running lab:

```bash
curl -s -H 'Host: 127.0.0.1:8765' http://127.0.0.1:8765/catalog
```

Use the port and Host value of the process you mean. The check is read-only.

How to operate the page after it is open — All and Focused, the library filters, Load, and Smoke, Capture, and Compare — is the next section. The screenshots above are the web-ui page. The suite checkout's page is the shorter one described at the end of that section.
