## Using the dashboard

This section is BenchmaXXer, the page served from `~/projects/aibenchmarksuite-fixtures-judging`. The browser title is "BenchmaXXer: A Curated Experience". On the evening of 28 November 2026 that page was already running on ports 8766, 8767, and 8768. The same HTML was served on all three. This pass opened `http://127.0.0.1:8768` and clicked only sidebar sections. It did not click Load, Unload, Try model, Quick check, Capture, Copy, Review unloading both, Open a shell, or a machine-mode confirm. It did not stop a job.

The checkout was dirty in four files after the last commit: `assets/app.js`, `assets/splitter.js`, `assets/ui.css`, and `index.html`. Those edits change Run a Model copy, which machine the form selects first, and the prompt preview. Terminal workspace itself is committed. A browser load of a static file sees the file on disk, including those four edits. Python inside a lab process is the copy it imported at start.

### Three layers

The page checkout, the processes already listening, and the unmerged branches are three different trees.

`fixtures-and-judging` is lab `main` at `7c41758` plus three commits from the evening of 28 November: `19c1ad5` (model-library filters), `e622e67` (monitoring and the terminal workspace), and `1923941` (design-preview HTML that the server does not serve). Lab `main` has 177 commits, all of them since 24 November. This checkout of the suite is `suite-batch-integrate`. Its only commit that lab `main` lacks is `f989698`, and that message says the lab already superseded it. Do not merge it from here.

Ports 8767 and 8768 were started before those three evening commits. A static script is read when the browser asks for it. `fleet.py`, `bench.py`, and `regular_terminal.py` are not. The terminal page can appear in the browser while the process still answers "Terminal backend is not loaded by this dashboard server yet." This pass did not restart any of them.

Branch `runner-fixes` has 21 commits that are on neither lab `main` nor `fixtures-and-judging`. They include a lab router, a 28-voice Kokoro list, and trailer cost notes. The page checkout still accepts one Kokoro voice, `af_heart`. Describe `runner-fixes` as unmerged. The worktree `aibenchmarksuite-web-ui` is gone.

`~/projects/aibenchmarksuite-web-ui` is not on disk. The 26 November pass read that checkout and did not click the live page. Do not start a server from that path. A process on 8765 from this suite checkout is the shorter page at the end of this section. Do not stop the processes that are already bound.

The header title is the section name. On Models it read Model Library. The network pill counts hosts that answered (`2/2 online` when both did). Live updates is the event stream from the lab process. Alerts is a count of fleet warnings. The default theme is dark unless this browser has stored `lab.theme` as `light`. The crop below is the light theme.

The sidebar footer says "Routing checks, not scores." Plain English changes that line to "Quick checks only — not quality grades."

### One section at a time

There is no All / Focused control on the page. `layoutMode` in `assets/app.js` is fixed to `tabs`. One address hash shows one section. The focus bar is still built, then hidden. Keys 1–9 jump. `[` or Command-B collapses the sidebar. Command-B inside a terminal screen is left for that shell.

The sidebar has two groups. Monitor is Overview, Live session, Telemetry, and Leaderboard. Workbench is Models, Run a model, Benchmarks, Blind judging, and Terminal workspace.

| Key | Section | Hash | Plain English label | What you use it for |
| --- | --- | --- | --- | --- |
| 1 | Overview | `#machines` | Computers | Current work and four capacity meters. Read this before a load. |
| 2 | Live session | `#session` | Watch AI Work | A running agent job. Watch only. |
| 3 | Telemetry | `#telemetry` | Speed & Heat | Power, heat, and memory over a short window. |
| 4 | Leaderboard | `#leaderboard` | Rankings | Saved scripted scores and saved capture timings. |
| 5 | Models | `#models` | AI Models | The library: search, fit, Load, Unload. The header title is Model Library. |
| 6 | Run a model | `#run` | Try a Model | Quick check, Capture, and Compare against a model that is already running. |
| 7 | Benchmarks | `#benchmarks` | Tests & Results | Coverage, saved outputs, capture timings. |
| 8 | Blind judging | `#judge` | Blind Judging | Rubric items a script does not score. Watch only unless you mean to start a judge. |
| 9 | Terminal workspace | `#regular` | Terminal workspace | A shell on a host. Ask before opening one. |

Plain English is the Aa button, or P, when the cursor is not in a field. It changes labels. It leaves the numbers alone. The first time it is on, a banner offers the glossary. Hide stores a dismissal for this browser. P again returns the technical labels. This pass did not turn Plain English on.

`/` focuses the model search and opens Models. Escape closes the glossary, the model drawer, or an Unload confirmation that is waiting. Left and Right move between presets while the drawer is open.

![Figure. BenchmaXXer Overview, 28 November 2026, about 5:15 pm Central, light theme, from the page already running on port 8768. One section. Each card shows CPU, RAM available, GPU pool free, and Storage free. The storage lines are the page's disk warning at that moment: strix1 90.5 percent full with 177.5 GiB free, strix2 93.7 percent full with 117.6 GiB free. strix1 lists three activities, including a movie-trailer job at 63 minutes of a 240 minute limit, and says no model is reported as loaded. The trailer line names halogen-qwen3.8-flash-next. Those two sentences were both on the card. This manual does not reconcile them. strix2 lists no activities and says that preset is loaded. The crop cuts the bottom of the trailer line. The gauge in the sidebar mark is the page logo. It is not a measured rate. The product photo and the maker icons are not in this crop. These readings are that moment. They are not a score.](assets/shot-overview-28nov.png)

### Read Overview before a load

The default cards are named strix1 and strix2. They are not titled BOSGAME M5. Four meters:

| Meter | What the number is |
| --- | --- |
| CPU | Percent busy. |
| RAM available | Free system RAM. Fit uses this and free GTT. |
| GPU pool free | Free GTT. GTT total minus GTT used. This is not free disk. |
| Storage free | Free space on the root disk. |

Above the meters, a storage line reads "Storage N% full · X GiB free". A line near 90 percent is the page's disk warning. The header no longer shows a "120G free" pill. Rail chips on the sidebar can show package power and a model icon. Do not publish the icon. It is a maker's Hugging Face avatar.

Pause updates stops this browser from refreshing that host's job list. The Pause control on the live preview stops this browser from refreshing the preview. Neither one stops the job on the host. This pass did not click them.

Show machine details opens the older card. That card is titled BOSGAME M5 and the host name. It includes the manufacturer's product photo, an Omarchy badge, and six gauges: CPU, Memory, GPU (GTT), Power (PPT), Edge, and HD free. The photo stays local. Do not publish a shot of that card. The LED control's own title says the animation is simulated on the dashboard and that the M5 front RGB has no Linux sensor. Clicking it does not drive the case.

That detail card also has a machine-mode button. The dialog can pause benchmark sandboxes or unload models. It shows a stop list before the confirm button enables. Read that list. Ask before confirming. This pass did not open the dialog. Agents do not run `scripts/machine-mode.py`.

A host marked for local coding is a rule in the checkout, not only a label. The runner refuses a scored run on that host before it writes a receipt. Smoke and capture wait. Load, reload, and unload ask for an extra confirm because a coding CLI may be using the model. The recorder skips that host. A GPU lock does the same for the recorder: no prompt, load, or unload while the lock is held.

The same detail card can show that machine's desktop, and, when the server is not watch-only, send mouse and keyboard into it. Ask before turning control on. This pass did not open the desktop. The LED control stays a drawing on the page.

The status line on the detail card is one of: No models loaded, Inference ready plus the preset names, Loading a model…, or Unloading plus the preset. The overview card's own line can disagree with a job row, as the crop shows. Read both.

Power (PPT) fills its bar at 120 W. Edge fills at 100 °C. The number beside the bar is the measurement. Idle watts are not a cap. The overview meters do not draw a GPU-busy percent. On these machines that counter reads 100 while the GPU is idle. Telemetry's GPU chart is a different counter and says so.

Fleet health sits under the cards. A quiet fleet can show "All hosts healthy · firewall active." The strip observed earlier the same evening named two disk warnings, matching the storage lines in the crop. Read any amber or red line before a load. The same area can show a SQLite card for `~/bench-data` and a NAS vault card. A reclaimable-GiB total there is a sum of model copies the page thinks can move. It is not free disk and it is not free GTT. Leave Sync, Backup, and copy buttons until that job is the one you mean.

Getting started offers Watch, Work, and Compare. Compare's own text says scored runs are in Leaderboard and that routing checks are not scores. Work opens Terminal workspace. Ask before a shell.

If a host holds `/run/user/1000/bench-gpu.lock`, or a runner job is live, Run a Model shows an advisory naming the host. Leave that host alone. Watch live session on the advisory opens the job. It does not stop it.

### Find a model

The library toolbar:

- The search box placeholder is "Filter models, engine, arch… (/)". It keeps a row when the text appears in the preset name, family, note, file, recipe engine, running engine, or architecture (including `moe` or `dense`).
- Sort, remembered as `lab.lib.sort`: Loaded first, Size small to large, Size large to small, Context largest, Name A–Z. Loaded first puts a running preset above a loading one, then a stopped one.
- Chips, from the page markup: All, Loaded, Memory fits (estimate), Two-box, 64K+ context, Tool calls checked, Vision, and Hide abliterated. All clears Hide abliterated as well. The other chips toggle. Hide abliterated is its own switch. An earlier draft of this chapter named a shorter chip row. The markup above is the file on disk.

An engine card click writes that engine's display name into the search box. A second click on the same card clears it. Reset filters, shown when the table is empty, clears the box and the chips.

`halogen-qwen3.8-flash-next` has recipe engine Halogen, so a catalog that includes that preset keeps the row when the Halogen card is selected. A catalog that does not include it shows "No Halogen preset is in the library." The 25 November crops in the previous section are that evening's screen. This pass did not click the Halogen card again.

The preset file has a StrixFold row, `strixfold-deepseek-v4.1-flash`, and a libstrix row, `libstrix-inkling2-mini`. An empty StrixFold filter still prints an older sentence, "StrixFold has the DeepSeek EXL3 weights and a serve script, but no library preset. This table does not start it." That sentence is the empty-table text. It is not the preset file. TensorFold's empty table says it is built and has no local checkpoint, so it has no preset. Rows under "Installed, but not servable as a chat model here" appear only when the chip is All and the search box is empty. An engine-card search hides them.

Click the preset name to open the details drawer. The tiles are parameters, size on disk, estimated memory, and recipe context. Estimated memory is the file size plus the allowance below. When that preset is already running, Try model closes the drawer and fills Run a Model. Escape closes the drawer.

On a row, the GiB figure is the file size the probe summed. For the Halogen preset that sum includes the checkpoint and the resident sidecars. For libstrix the figure is 80 percent of the GPU cap, which is the share vLLM reserves, and the fit title says it is not a file size. The context figure is the recipe. A quant pill reads the weight name. When it also prints bpw, that figure is file size times 8, divided by the parameter count. It is an average over the file. A flag `running at 16K` (or whichever size is live) means the server's context is smaller than the recipe. A flag "smoke tests only" means the recipe context is under 64K. Abliterated appears when the weight path starts with `abliterated/`.

Host cells use Loaded, Available, Loading…, and Failed. Plain English uses Running and Ready to load for the first two.

The fit note uses the tighter of free GTT and free RAM:

| Note | Rule | Load button |
| --- | --- | --- |
| Fits | Free memory covers the estimate, with at least 10 GiB to spare | Enabled |
| Tight | Free memory covers the estimate, with less than 10 GiB to spare | Enabled. Tight is a warning. |
| Needs ~N GiB | Free memory is under the estimate | Enabled. Hover it. The title is the arithmetic. |
| (no button, or disabled) | Watch-only server, files missing, or host offline | Disabled. The title says which. |

For llama.cpp and Strata the estimate is the file size plus 10 GiB. For Halogen and libstrix the allowance is 0. Halogen's estimate is the resident-file size. libstrix's estimate is the 80 percent reservation. A two-box estimate is half the weights plus 20 GiB free on each machine, judged by the lowest of the four free figures (GTT and RAM on each host). The pair cell then reads Fits or Needs ~N GiB/box. StrixFold's own start refuses unless both machines are empty of other engines. The pair-fit sentence is not that check.

Missing files: the cell offers Copy onto that host when the other host, the vault, or the cold archive has the directory. Otherwise the text is "Files missing on this host." The tag beside Copy is a duration estimate. It is not a network address. Copy writes weights onto that host's NVMe. Ask before you press it. This pass did not.

### Load, Test, and Unload

Ask before Load, Reload, Unload, Clear, Copy, Load on both, Review unloading both, Open a shell, or a machine-mode confirm. Those change a shared machine. Quick check is the request the suite `AGENTS.md` calls a smoke test and treats as safe without that ask. Skip it too while a live run holds the GPU. On the evening of 28 November a trailer job and a ComfyUI workflow were already on the page. This pass did not send a check.

On a stopped one-box row, Load posts `/load` for that host and preset. The button stays enabled when the fit note says Needs. The server still applies its own check. In the current `bench.py`, a successful one-box Load or Reload then starts a capture of the Last Shift prompt, unless that host's GPU lock is held. A two-box load does not. Ports 8767 and 8768 were started before the evening commits, so this manual does not claim those processes run that capture. A process started from the current file does. This pass did not load a model.

libstrix Load refuses while another engine is up, and it refuses when more than 8 GiB of GPU memory is already in use. The server is `libstrix-serve` on `127.0.0.1:18130`. The first start compiles kernels. The page's SSH wait is 46 minutes. Unload of that port calls `libstrix-serve stop`. It is not a `llama-server-*` unit.

A load that would sit beside Halogen, or a Halogen load beside something already running, returns a warning and waits for a confirm. On 26 November a second engine beside Halogen stalled Halogen. The checkout warns. It does not refuse. Leave the confirm unpressed unless that load is the request.

StrixFold Load is the both-machines control. It runs `strixfold-serve.sh up` from strix1 and refuses while anything else is loaded on either machine. Rank 0 answers on strix2 at `127.0.0.1:18100`. Unload is `down` on that same script. A one-host unload of port 18100 is refused. Both GPU locks are held by owner `strixfold` for the life of that server. Ask before either button. This pass did not press them.

On a running row, Try model fills Machine and Model in Run a Model and opens that section. Reload appears only beside a context mismatch, and posts `/reload`. Unload is two steps. The first click arms it for about five seconds and the button becomes Confirm unload, with Cancel beside it. Escape cancels. The second click posts `/unload`. Unload only a model this session started. A failed row has Clear, which posts `/unload` for that port.

A two-box preset shows who serves and who lends. Load on both posts `/load` for the pair and leaves other servers up. Review unloading both opens a confirm. The confirm button is Unload and load. It stops every other llama-server on both machines, then loads. That is `evict: true`. Press it only when that is the request. A flag "firewall rule needed" means the worker does not yet admit the main host on port 50052. The library refuses to start the worker until that rule exists. This manual does not print the rule.

A watch-only server disables Load, Unload, Copy, Quick check, Capture, and Compare. The title is "Disabled in --watch-only mode." Port 8766 was started that way. Ports 8767 and 8768 were not.

### Run a Model

Machine lists each online host, with a count of models loaded there, and a both-machines choice when more than one host is online. The choice names the cable. This manual does not print an address or the firewall command. Model lists only presets already running on that choice. An empty list reads "No model loaded on this machine." Load the preset in the library first. This form does not load it.

The benchmark menu picks a catalog prompt. The preview is read-only. Expand and Collapse change the box. Copy copies the preview. The lab sends the prompt file unchanged.

| Button | When it is enabled | What it does |
| --- | --- | --- |
| Quick check | A model is selected, and the server is not watch-only | Posts `/smoke`. Sends that prompt to the selected machine with `max_tokens` 96. Routing check. The public receipt keeps host, selected model, returned model id, and the prompt hash. |
| Capture reply | Same, and Machine is one host | Posts `/capture`. Streams up to 1024 tokens into the panel and stores server timings when the server reports them. Does not load a model. Disabled for the both-machines choice. |
| Compare checks | That same preset is already running on at least two hosts | Runs a smoke on each of those hosts. It does not load a second copy. |

The hint under the buttons repeats those limits. Tokens per second appear later only when the server returned `timings.prompt_per_second` and `timings.predicted_per_second`. The page does not invent a rate from the browser clock. Neither button is a quality score.

### Benchmarks

Three tabs. Coverage matrix is the default. Outputs & captures and Capture timings show a count on the tab. On the evening of 28 November the heading read "18 models · 25 tasks", the outputs tab showed 9, and the timings tab showed 7. The sidebar badge is a different counter. This pass did not treat those counts as one list, and it did not start the walk.

The explainer on the coverage tab says the checks are not scores. The walk it describes is agent-ready models that fit one machine, smallest first, one model per machine, both machines at once. A model this lab loaded is unloaded after every task has a routing check. A model someone else loaded is recorded and left running. The three figures are models finished, checks saved, and copied to the site repo. The public site shows a receipt after `aimodels-site` `main` is merged and pushed. This manual does not merge or push.

Outputs & captures is the local library of replies and longer captures. Compare on a saved row puts two stored items side by side. That control reads files. It is separate from Compare checks on Run a Model.

Capture timings lists tokens per second from captures whose server reported timings. A dash means the number was not in the capture.

### Leaderboard

Three tabs: Agent benchmark scores, Engine & sweep tests, and Capture timings.

The page says ranked rows are scripted scores from `score.json` and `receipt.json`, and that unscored, failed, and in-progress runs are shown without an estimated score. A row can still say that further points await AI judging. Smoke does not write a score into this table. A number on this page is the stored row. This manual does not remeasure it and does not add a ranking of its own.

A row can wear a `vN` badge from `receipt.prompt.version`. The scores tab can filter to one version. Version 3 is the frozen control. Version 4 is that control plus the benchmark's `task.v4.md`, and those run ids end in `-p4`. Two versions of one task are two prompts. Golf can also show a course-look rating from 0 to 10. That rating is stored beside the points. It is not added to them. The judging form marks it optional and unscored.

Engine & sweep tests lists stored sweep rows. "No sweep benchmarks match this filter" is the empty line. This manual does not add a Vulkan-versus-ROCm ranking on top of a stored row.

Capture timings ranks the best saved capture per model and host, by the server's decode or prefill figure. The empty line is: "No saved captures with server timings yet. Use Capture in Run a Model to measure a running model." A bar there is scaled to the rows on screen.

### Blind judging

The panel's own text: AI judges score the rubric items no script can. They see the task, one rubric item, and the entry with model, host, and family names removed. They never judge their own model family. Items about what a player sees are judged only from screenshots. A judge counts for an item only after calibration: it must tell a good entry from a degraded one and ignore text that tells it what to score.

The tag is filled from the queue, in the form "N to judge · M entries". On that evening the tag and the sidebar badge both read 66. This pass did not check that those 66s were the same rows as any Leaderboard count, and it did not click Start.

### Live session and Telemetry

Live session streams the transcript, in-flight local tokens, and workspace files. The tag is "read-only · SSE." The note on the page says it never sends input to a running benchmark. Browse all runs opens the run list. Nothing on this view stops a job.

Telemetry's window control is Fit, 2m, 5m, or 10m. Fit sizes the axis to the samples it has, up to 10 minutes. The choice is remembered as `lab.chart.window`. The GPU chart is labeled from `average_gfx_activity`. Its subtitle says it does not use `gpu_busy_percent`. The same page charts KV-cache use. `assets/charts.js` takes that series from llama-server `/metrics` (`kv_cache_usage_ratio`) or from `/slots` occupancy. A MoE row is the GGUF header's active-expert count, and the page says per-token expert ids are not emitted. Fan speed and wall-outlet power stay on the absent list unless a tachometer or `~/.cache/bench-suite/wall-power.json` is present. The cable chart says peer addresses never leave the host. This manual does not copy a tok/s spike, a KV reading, or a latency reading out of those charts. A section you have scrolled past still updates, on a slower poll.

### Terminal workspace

The heading is Terminal workspace, tagged host coding. The page says the work is a shell on the machine, with that machine's files, network, and GPU, and that you connect a coding agent to a model already running there. It also says this page does not change modes or stop jobs, that addresses work on the named host only, and that a benchmark may be using the model or GPU.

The button says to open a shell on either machine. Two panes, Left and Right, each with New tab and New OpenCode tab. Treat either like Load. Ask first. This pass did not open one. Closing a terminal can end its foreground process. The terminal code is commit `e622e67`. A process started before that commit can show the page and still have no terminal route. Watch-only disables both buttons. The page says existing benchmark jobs are left running. Session recovery uses this browser's session storage. A reload can reattach a shell that is still alive.

The suite checkout's shorter page has a different section, Regular mode, and that section names `scripts/machine-mode.py`. BenchmaXXer's Terminal workspace does not. Agents do not run that script from either page.

### Installed window

The page registers a service worker at `/sw.js` and ships a manifest named "BenchmaXXer: A Curated Experience". The worker caches the app shell and prefers a fresh response from the server. Catalog, events, runs, transcripts, media, artifacts, and every POST go to the network. An installed window is this same lab. A cached shell is the last page files, and it is not a live reading.

### The suite checkout's page

`python3 bench.py web` in `~/projects/aibenchmarksuite` serves a shorter page. The default port is 8765. The title is "Local AI Lab · AI Benchmark Suite". The header stays "Local AI Overview". The sidebar has seven links: Overview, Live session, Telemetry, Models, Regular mode, Run a model, and Benchmarks. It has no Leaderboard, no Blind judging, and no Plain English control. The sidenote says "Every agent-ready model, one per machine. Routing checks, not scores."

Telemetry is tagged "last 10 minutes" and has no Fit / 2m / 5m / 10m control. Its "Not exposed on these boxes" card says MoE expert routing, KV-cache use, and Thunderbolt round-trip are not charted on this page. Fan speed and wall power are absent lines. Run a Model has two buttons: Run smoke test and Compare machines. It has no Capture button. Regular mode tells the operator to inspect or change a saved mode with `python3 scripts/machine-mode.py`, and to review the proposed stops before confirming. Agents do not run that script. Use this page when you started the suite checkout. Use the controls in the rest of this section when the process is the fixtures-and-judging checkout. On the evening of 28 November, port 8765 was the suite page and the other three ports were BenchmaXXer.
