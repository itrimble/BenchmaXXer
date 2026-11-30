## Using the dashboard

This section is the web-ui page: the one in the 25 November screenshots, served from `~/projects/aibenchmarksuite-web-ui`. Labels below were read from that checkout's `index.html` and `assets/` on 26 November 2026. The live page was not clicked for this edition. Start the process the way Daily operation describes, then open the URL it prints, on the same machine. The evening process was `http://127.0.0.1:8767`. A process on 8765 from the suite checkout is the shorter page at the end of this section.

The title in the header is Local AI Overview while All is selected. The network pill counts hosts that answered (`2/2 online` when both did). The SSE pill is the event stream from the lab process. The fleet strip beside them stays on screen in both layouts. Each host chip's `120G free` style reading is free GTT: GTT total minus GTT used. Disk free is the HD free meter on the machine card, and the Disk line in fleet health.

The sidebar footer says "Routing checks, not scores."

### All and Focused

The segmented control at the top right is the layout. All is one scroll. Focused shows one section. The browser remembers the choice as `lab.layout`.

| Key | Section | Plain English label | What you use it for |
| --- | --- | --- | --- |
| 1 | Overview | Computers | Machine cards, meters, fleet health. Read this before a load. |
| 2 | Live session | Watch AI Work | A running agent job. Watch only. |
| 3 | Telemetry | Speed & Heat | Power, heat, and memory over a short window. |
| 4 | Leaderboard | Rankings | Saved scores and saved capture timings. |
| 5 | Models | AI Models | The library: search, fit, Load, Unload. |
| 6 | Run a model | Try a Model | Smoke, Capture, and Compare against a model that is already running. |
| 7 | Benchmarks | Tests & Results | Coverage, saved outputs, capture timings. |

In All, a sidebar click scrolls to that section. The title stays Local AI Overview. The address hash becomes `#machines`, `#session`, `#telemetry`, `#leaderboard`, `#models`, `#run`, or `#benchmarks`.

In Focused, the same click shows that section and hides the others. The title changes to the section name. A bar under the header reads "Focused view · showing 1 of 7 sections." Models and Run a model are the two halves of one workspace: key 5 shows the library, key 6 shows the run form.

Plain English is the Aa button, or P. It changes labels. It leaves the numbers alone. The first time it is on, a banner offers AI Glossary. Hide stores a dismissal for this browser. P again returns the technical labels.

Other keys, when the cursor is not in a field: `[` or Command-B collapses the sidebar. `/` focuses the model search and, in Focused, opens Models. Escape closes the glossary, the model drawer, or an Unload confirmation that is waiting.

### Read Overview before a load

Each machine card is titled BOSGAME M5 and the host name. Online or Offline is the probe. The status line under the meters is one of: No models loaded, Inference ready plus the preset names, Loading a model…, or Unloading plus the preset. The card includes the manufacturer's product photo. That photo stays local. Do not publish a shot of Overview.

The six meters, and what the number means:

| Meter | Number | How to read the bar |
| --- | --- | --- |
| CPU | Percent busy between samples | Full means 100% of that sample. |
| Memory | RAM in use, of RAM total | System RAM. Fit uses the free side of this and of GTT. |
| GPU (GTT) | GTT in use, of the GTT ceiling | This is the GPU-addressable pool. The header's G free is the free side. |
| Power (PPT) | Package power in watts | The bar is full at 120 W. The watt number is the measurement. Idle watts are not a cap. |
| Edge | GPU edge temperature | The bar is full at 100 °C. The degree number is the measurement. |
| HD free | Free space on the root disk, and percent used | This is disk. It is separate from G free. |

The page does not draw a GPU-busy percent. On these machines that counter reads 100 while the GPU is idle.

Fleet health sits under the cards. A quiet fleet shows "All hosts healthy · firewall active." Read any amber or red pill before a load, and read the Disk line. A line near 90% used is the page's disk warning. The same panel can show a SQLite card for `~/bench-data` (`Sync SQLite index`, `Backup to NAS`) and a NAS vault card. Those buttons write or copy a reclaim command. Leave them until that job is the one you mean. The Kernel & Power row reports the host's current firewall, TTM limit, and CPU governor. This manual does not change those settings from the card.

If a host holds `/run/user/1000/bench-gpu.lock`, or a runner job is live, Run a Model shows an advisory naming the host. Leave that host alone. Watch live session on the advisory opens the job. It does not stop it.

### Find a model

The library toolbar:

- The search box placeholder is "Filter models, engine, arch… (/)". It keeps a row when the text appears in the preset name, family, note, file, recipe engine, running engine, or architecture (including `moe` or `dense`).
- Sort, remembered as `lab.lib.sort`: Loaded first, Size small to large, Size large to small, Context largest, Name A–Z. Loaded first puts a running preset above a loading one, then a stopped one.
- Chips: All, Loaded, Fits now, Two-box, Agent-ready, Hide abliterated. All clears Hide abliterated as well. The other chips toggle. Hide abliterated is its own switch.

An engine card click writes that engine's display name into the search box. A second click on the same card clears it. Reset filters, shown when the table is empty, clears the box and the chips.

`halogen-qwen3.8-flash-next` has recipe engine Halogen, so a catalog that includes that preset keeps the row when the Halogen card is selected. A catalog that does not include it shows "No Halogen preset is in the library." The 25 November crops in the previous section are the screen that evening. This edition did not reload the live page to re-check the filter.

StrixFold and TensorFold have cards and no library preset. StrixFold's empty table says: "StrixFold has the DeepSeek EXL3 weights and a serve script, but no library preset. This table does not start it." TensorFold's empty table says it is built and has no local checkpoint, so it has no preset. Rows under "Installed, but not servable as a chat model here" appear only when the chip is All and the search box is empty. An engine-card search hides them.

Click the preset name to open the details drawer. The tiles are parameters, size on disk, estimated memory, and recipe context. Estimated memory is the file size plus the allowance below. When that preset is already running, Test in Run panel closes the drawer and fills Run a Model. Left and Right move between presets. Escape closes the drawer.

On a row, the GiB figure is the file size the probe summed. For the Halogen preset that sum includes the checkpoint and the resident sidecars. The context figure is the recipe. A flag `running at 16K` (or whichever size is live) means the server's context is smaller than the recipe. A flag "smoke tests only" means the recipe context is under 64K. Abliterated appears when the weight path starts with `abliterated/`.

Host cells use Loaded, Available, Loading…, and Failed. Plain English uses Running and Ready to load for the first two.

The fit note uses the tighter of free GTT and free RAM:

| Note | Rule | Load button |
| --- | --- | --- |
| Fits | Free memory covers the estimate, with at least 10 GiB to spare | Enabled |
| Tight | Free memory covers the estimate, with less than 10 GiB to spare | Enabled. Tight is a warning. |
| Needs ~N GiB | Free memory is under the estimate | Enabled. Hover it. The title is the arithmetic. |
| (no button, or disabled) | Watch-only server, files missing, or host offline | Disabled. The title says which. |

For llama.cpp and Strata the estimate is the file size plus 10 GiB. For Halogen the allowance is 0, so the estimate is the resident-file size. A two-box estimate is half the weights plus 20 GiB free on each machine, judged by the lowest of the four free figures (GTT and RAM on each host). The pair cell then reads Fits or Needs ~N GiB/box.

Missing files: the cell offers Stage (TB4) when the other host has the directory, otherwise Stage from NAS when the vault or the cold archive has it, otherwise the text "Files missing on this host." Stage copies weights onto that host's NVMe. Ask before you press it.

### Load, Test, and Unload

Ask before Load, Reload, Unload, Clear, Stage, Load on both, or Clear both and load. Those change a shared machine. Smoke is the request the suite `AGENTS.md` treats as safe without that ask. Skip Smoke too while the advisory names a GPU lock or a live run.

On a stopped one-box row, Load posts `/load` for that host and preset. The button stays enabled when the fit note says Needs. The server still applies its own check.

On a running row, Test fills Machine and Model in Run a Model, scrolls to that form, and focuses Smoke test. In Focused it switches to Run a model first. Reload appears only beside a context mismatch, and posts `/reload`. Unload is two steps. The first click arms it for about five seconds and the button becomes Confirm unload plus a countdown, with Cancel beside it. Escape cancels. The second click posts `/unload`. Unload only a model this session started. A failed row has Clear, which posts `/unload` for that port.

A two-box preset shows "needs both" in each host column when the files are present there, and the action in the Both machines column. That cell names who serves and who lends. Load on both posts `/load` for the pair and leaves other servers up. Clear both and load is the control next to it. Confirming it (the label becomes "Confirm: unload all others") stops every other llama-server on both machines, then loads. Press it only when that is the request. A flag "firewall rule needed" means the worker does not yet admit the main host on port 50052. The library refuses to start the worker until that rule exists. This manual does not print the rule.

A watch-only server disables Load, Unload, Stage, Smoke, Capture, and Compare. The title is "Disabled in --watch-only mode."

### Run a Model

Machine lists each online host, with a count of models loaded there, and Both machines when more than one host is online. Model lists only presets already running on that choice. An empty list reads "No model loaded on this machine." Load the preset in the library first. This form does not load it.

The benchmark menu picks a catalog prompt. The preview is read-only. Expand and Collapse change the box. Copy copies the preview. The lab sends the prompt file unchanged.

| Button | When it is enabled | What it does |
| --- | --- | --- |
| Smoke test | A model is selected, and the server is not watch-only | Sends that prompt to the selected machine with `max_tokens` 96. Routing check. The public receipt keeps host, selected model, returned model id, and the prompt hash. |
| Capture | Same, and Machine is one host | Streams up to 1024 tokens into the panel and stores server timings when the server reports them. Does not load a model. Disabled on Both machines: the title says capture runs against a single host. |
| Compare | That same preset is already running on at least two hosts | Runs a smoke on each of those hosts. It does not load a second copy. |

The hint under the buttons repeats those limits. Tokens per second appear later only when the server returned `timings.prompt_per_second` and `timings.predicted_per_second`. The page does not invent a rate from the browser clock. Neither button is a quality score.

### Benchmarks

Three tabs. Coverage matrix is the default. Outputs & captures and Capture timings show a count on the tab.

The explainer on the coverage tab is the walk: agent-ready models that fit one machine, smallest first, one model per machine, both machines at once. A model this lab loaded is unloaded after every task has a routing check. A model someone else loaded is recorded and left running. The three figures are models finished, checks saved, and copied to the site repo. The public site shows a receipt after `aimodels-site` `main` is merged and pushed. This manual does not merge or push.

Outputs & captures is the local library of replies and longer captures. Compare on a saved row puts two stored items side by side. That control reads files. It is separate from Compare on Run a Model.

Capture timings lists tokens per second from captures whose server reported timings. A dash means the number was not in the capture.

### Leaderboard

Three tabs.

Agent benchmark scores lists scripted scores from saved runs. A row with no score shows a dash in the rank. "No runs match the current filter" means the filters, not that the machines are down. Smoke does not write a score into this table.

Engine & sweep tests lists stored sweep rows. "No sweep benchmarks match this filter" is the empty line. A number in that table is the stored row. This manual does not add a Vulkan-versus-ROCm ranking on top of it.

Capture timings ranks the best saved capture per model and host, by the server's decode or prefill figure. The empty line is: "No saved captures with server timings yet. Use Capture in Run a Model to measure a running model." A bar there is scaled to the rows on screen.

### Live session and Telemetry

Live session streams the transcript, in-flight local tokens, and workspace files. The tag is "read-only · SSE." The note on the page says it never sends input to a running benchmark. Browse all runs opens the run list. The matrix strip shows queue state for the walk. Nothing on this view stops a job.

Telemetry's window control is Fit, 2m, 5m, or 10m. Fit sizes the axis to the samples it has, up to 10 minutes. The choice is remembered as `lab.chart.window`. A section you have scrolled past still updates, on a slower poll.

### The suite checkout's page

`python3 bench.py web` in `~/projects/aibenchmarksuite` serves a shorter page. The default port is 8765. It has the same six section names in the sidebar (Overview, Live session, Telemetry, Models, Run a model, Benchmarks) and no Leaderboard. It has no All / Focused control, no Plain English, no engine cards, no search box, no sort menu, and no filter chips. Telemetry is labeled "last 10 minutes" and has no Fit / 2m / 5m / 10m control. Run a Model has two buttons: Run smoke test and Compare machines. It has no Capture button. The benchmarks paragraph matches the web-ui explainer. Use this page when you started the suite checkout. Use the controls in the rest of this section when you started the web-ui checkout.
