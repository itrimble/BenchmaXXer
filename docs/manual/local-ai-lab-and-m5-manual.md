# Local AI Lab and BOSGAME M5

Technical manual. Edition 28 November 2026.

<div class="doc-meta">
<p><b>Built</b> 29 November 2026, 02:10 UTC</p>
<p><b>Hardware</b> strix1 and strix2, each a BOSGAME M5: Ryzen AI Max+ 395, Radeon 8060S, 128 GB RAM, 120 GiB GTT ceiling</p>
<p><b>Stack in the sources</b> User ROCm 10.2.0 on the engines transcript of 25 November 2026. This build did not re-read the kernel</p>
<p><b>Suite</b> suite-batch-integrate f989698-dirty</p>
<p><b>Bosgame</b> strix1-setup 8978dd2-dirty</p>
<p><b>Lab page</b> fixtures-and-judging 1923941-dirty</p>
</div>

This manual is the operator's description of the repositories and the two BOSGAME M5 machines they drive. It is a procedure and a map. It is not a benchmark report, and it does not add a score.

The 26 November pass was written from files and did not probe the hosts. The 28 November pass opened the live BenchmaXXer page read-only and read a few GET routes. Later the same night the lab history was read: 180 commits on `fixtures-and-judging` since 24 November, and the preset file was opened again. A figure that shows a speed is still a copy of an older table unless its caption says it is one moment on the page. The caption says which.

## What the three trees are

| Tree | Role |
| --- | --- |
| `~/projects/bosgame` | Setup guide and scripts for an M5. Recipes live in `guide/models/presets.tsv`. Serving lives in `guide/scripts/model-serve.sh`. |
| `~/projects/aibenchmarksuite` | The 25-task catalog, the runner, and the lab program in this checkout. This manual's lab commands refer to this tree unless a sentence names the other one. |
| `~/projects/aibenchmarksuite-fixtures-judging` | The BenchmaXXer page. Its `fleet.py` can start Halogen on 18102, libstrix on 18130, and a StrixFold pair on 18100. The 25 November library crops came from an earlier checkout of that page. The 28 November overview crop came from this tree. `~/projects/aibenchmarksuite-web-ui` is not on disk. |

The header above is filled in by `docs/manual/build-manual.sh` from `git describe --always --dirty` and the branch name. A `-dirty` suffix means that checkout had uncommitted changes when the file was built. The working copies are what the manual describes, including uncommitted edits. `HANDOVER.md` in the suite tree is a session note and stays untracked. This build does not commit it and does not ignore it.

`AGENTS.md` in this checkout names `runner/run.py` as the runner. The source audit corrected the sentence that said there was none. Prompt versions 3 and 4, and `runner/fixtures.py`, are in `~/projects/aibenchmarksuite-fixtures-judging`. This checkout's `runner/prompt.py` has no version argument. Trust `git status` for the branch and for uncommitted files.

![Figure. The three trees and the two machines. Drawn 29 November 2026 from the repository layout and from the start paths in `model-serve.sh` and the fixtures-and-judging `fleet.py`. The suite card does not start Halogen, libstrix, or StrixFold. The lab card names ports 18102, 18130, and 18100. The drawing is not a network diagram and it contains no addresses.](assets/diagram-repositories.png)

## How to read a figure

Screenshots are crops of a real screen or a real terminal transcript. The clock in the caption is the time of that capture, not the edition date.

Diagrams were drawn for this edition. They omit link addresses on purpose. The Thunderbolt cable uses link-local addresses. Those addresses stay out of this manual.

Charts copy numbers from `HANDOVER.md` or from `bosgame/docs/CHANGELOG.md`. Each bar is labeled with the condition that source row actually wrote: host, engine build, sample size, or the word approximate. The handover table does not record one shared prompt length, a KV-cache type, or a Vulkan-versus-ROCm flag on every row, so the chart does not add those. A taller bar is a different run. It is not a winner.

## Words this manual uses

| Word | Meaning here |
| --- | --- |
| GTT | GPU-addressable memory borrowed from system RAM. Each machine has its own 120 GiB ceiling. On BenchmaXXer, GPU pool free is free GTT. It is not free disk. Two machines do not become one 240 GiB pool. |
| Preset | One row of `presets.tsv`. The name is the model id clients see. |
| Strata | The engine in column 8 for `flash-next-strata`. `model-serve.sh` starts Strata's own server for that row, one box, and refuses `RPC`. |
| RPC / two-box | Column 6 equal to 2. For a llama.cpp row, one host serves `llama-server`. The other runs `rpc-server` as `llama-rpc-50052` and lends its GPU. The library binds that worker to the Thunderbolt address. The address stays out of this manual. `strixfold-deepseek-v4.1-flash` is also column 6 equal to 2, and it does not use that RPC pair. |
| Smoke test | A short routing check. `max_tokens` is 96. The public receipt is not a quality score. |
| Capture | A generation of up to 1024 tokens against a model that is already running. Still not a score. |
| Receipt | The public JSON record: benchmark id, host alias, selected model, returned model, prompt SHA-256. The reply is dropped. The suite copy lives in `receipts/` and is gitignored. A mirror can be written under `aimodels-site/data/agent-runs/`. That mirror is not the live site. |
| Runner | `runner/run.py` in the suite tree. It does not load or unload models. |
| Library page | The browser UI served by `bench.py web`. Which checkout is running depends on the process. |


## The two machines

The hosts are SSH aliases `strix1` and `strix2`. Each is a BOSGAME M5: Ryzen AI Max+ 395, Radeon 8060S, 128 GB of RAM, running Omarchy. The lab reaches a host over SSH. If the client is running on a host whose short hostname matches, that host is local and SSH is not used.

Model servers listen on `127.0.0.1` on the host. Do not bind them to `0.0.0.0`. Do not add a tunnel or a new open port for them.

The lab web server also binds `127.0.0.1`. It rejects an unexpected `Host` header. A POST must be same-origin `application/json` and at most 4096 bytes. Names go through `fleet.check_name`. Ports go through `fleet.check_port`. Request data is not passed to a shell.

### What the memory picture is

`scripts/m5-ai.sh` and `guide/index.html` both carry `ttm.pages_limit=31457280`, which is 120 GiB in 4 KiB pages. Change one and change the other, including the guide's verification and undo text.

The overview cards do not show GPU busy percent. That counter reads 100 on an idle Strix Halo. Those cards show CPU, RAM available, GPU pool free, and Storage free. The detail card, behind Show machine details, still shows CPU, RAM, GTT, package power, and edge temperature. Package power on that card fills its meter at 120 W. Edge temperature fills at 100 °C. The number beside the meter is the reading. Package power is the sensor reading, not a wall meter. Telemetry's GPU chart is a different counter. Its subtitle says it does not use `gpu_busy_percent`.

![Figure. How to read the 120 GiB figure. Drawn 29 November 2026 from `m5-ai.sh`'s page limit and from the fixtures-and-judging load rules. GPU pool free is free GTT. Storage free is disk. Disk is not on this bar. The note under the bar is the allowance: 10 GiB for llama.cpp and Strata, none for Halogen or libstrix, and about half the weights plus 20 GiB on each machine for a llama.cpp pair.](assets/diagram-memory.png)

![Figure. Library header, 25 November 2026, about 9:36 pm Central, from the library page on port 8767 that evening. Both hosts show 0 models loaded, 119.9G of 120G GTT free, and RAM free at 113.2G and 112.8G of 124.4G. The thin bars are empty because nothing is loaded. This crop does not say "disk". The 28 November page no longer puts free GTT in a header pill. GPU pool free on Overview is that number.](assets/shot-memory-bars.png)

The same evening's catalog, fetched from that lab and not re-fetched for this edition, reported two disk facts: strix1 root about 93.5 percent used with 120.7 GiB free, and strix2 root with 324.2 GiB free. Those numbers are not in the header pills. A later boot can change them. Read the catalog or the host before acting on them.

![Figure. strix1 machine card, 25 November 2026, about 1:30 pm Central. The card says it is lending its GPU to strix2 for `deepseek41-flash`. RAM is 79.5 of 124.4 GiB and GPU memory is 61 of 120 GiB. Package power on this card reads 24.1 W and the edge reads 39 °C. That is this moment, not a power cap.](assets/shot-lending.png)

### Power mode

`HANDOVER.md`, updated 25 November 2026, records strix2 package power near 55 W on the runs in its results table, and strix1 near 110 W. Software cannot read the BIOS menu. The operator set strix2 BIOS Power Mode Select to Performance at the console that evening, and reported that IOMMU was already enabled. This manual does not claim the menu was read back.

`HANDOVER.md` also contains optional memlock steps. They were not applied, and this manual does not repeat them as commands to run. Both boxes now boot with `iommu=pt` and keep IOMMU Enabled in BIOS (boot lines read from `/proc/cmdline` on 30 November 2026). Do not set `amd_iommu=off` or switch IOMMU off in BIOS: the 30 November A/B on strix2 measured no gain for Halogen or llama.cpp on ROCm and 2 to 6% for Vulkan, and the BIOS switch broke both Thunderbolt links (`docs/tuning/2026-11-30-iommu-on-vs-off.md`).

### Locks

Before loading a model or starting other GPU work, check free GTT and free RAM on both hosts, and check whether `/run/user/1000/bench-gpu.lock` is held. A held lock means leave that machine alone. A model loaded across both GPUs blocks GPU tests on both hosts.

Do not stop, restart, or unload a service this session did not start. Units outside `llama-server-*` and `llama-rpc-50052` are out of scope for the suite's unload path. Halogen's own stop path is the exception named in the fixtures-and-judging checkout: port 18102. Ask before unloading a model that is already running.


## Daily operation

Run a model server on the host that should hold the weights. Run the lab page on the machine where you will open the browser. Check free GTT and free RAM on both hosts, and check `/run/user/1000/bench-gpu.lock`, before a start. Ask before stopping a unit this session did not start.

### See what is already up

`model-serve.sh status` with no port looks at 18082 only. The library's llama-server units use 18083–18099. List the units:

```bash
ssh strix1 'systemctl --user list-units "llama-server-*" "llama-rpc-50052*" --all --no-pager'
ssh strix2 'systemctl --user list-units "llama-server-*" "llama-rpc-50052*" --all --no-pager'
ssh strix2 'bash ~/projects/bosgame/guide/scripts/halogen-serve.sh status'
```

On the Mac, against the lab process you mean:

```bash
curl -s -H 'Host: 127.0.0.1:8765' http://127.0.0.1:8765/catalog
```

Use that process's port in both the URL and the Host header. The catalog is read-only.

### One box

On the host, for a llama.cpp or Strata row:

```bash
bash ~/projects/bosgame/guide/scripts/model-serve.sh start PRESET
bash ~/projects/bosgame/guide/scripts/model-serve.sh start PRESET 18084
```

The default port is 18082. A library Load uses the next free port in 18083–18099 and is a different start. Both bind `127.0.0.1`. When the script is ready it prints `http://127.0.0.1:<port>/v1`. From the host:

```bash
curl -fsS --max-time 5 http://127.0.0.1:18082/health
curl -fsS --max-time 5 http://127.0.0.1:18082/v1/models
```

Use the port the start printed. Stop that same port:

```bash
bash ~/projects/bosgame/guide/scripts/model-serve.sh stop 18082
```

`stop` is `systemctl --user stop llama-server-<port>`. Strata uses that same unit name. The script refuses `halogen`, `strixfold`, `tensorfold`, and `libstrix` before it opens the file.

Halogen, on the host that has the checkpoint:

```bash
bash ~/projects/bosgame/guide/scripts/halogen-serve.sh start
bash ~/projects/bosgame/guide/scripts/halogen-serve.sh stop
bash ~/projects/bosgame/guide/scripts/halogen-serve.sh status
```

The default port is 18102. Load on the fixtures-and-judging page is the path that applies the Halogen fit check and then calls this script. The suite checkout's `fleet.py` has no Halogen start. Confirmed by search on 28 November 2026.

StrixFold is `guide/scripts/strixfold-serve.sh`. The fixtures-and-judging library starts that preset as a pair, and only when both machines are otherwise empty. libstrix is `guide/scripts/libstrix-serve.sh` on port 18130, alone on one machine. Leave both down unless the operator asked for that run. The suite checkout's `fleet.py` starts neither.

### The lab page, and which checkout

On the evening of 28 November 2026 four lab processes were already listening. This pass did not start them and does not stop them. Port 8765 was this suite checkout, started with `--watch-only`. Ports 8766, 8767, and 8768 were BenchmaXXer from `~/projects/aibenchmarksuite-fixtures-judging`: 8766 with `--watch-only`, 8767 with `--no-recorder`, and 8768 with `--no-recorder --no-autoplay`. The directory `~/projects/aibenchmarksuite-web-ui` is not on disk. Do not start a server from that path, and do not bind a second process to a port that is already taken.

Start another BenchmaXXer only when you have a free port. It can load Halogen. Give it its own SSH control socket:

```bash
cd ~/projects/aibenchmarksuite-fixtures-judging
BENCH_SSH_CONTROL=~/.ssh/bench-cm-ui python3 bench.py web --port 8769 --no-recorder
```

`--no-recorder` leaves manual Load, Quick check, and Capture enabled and turns the background recorder off. `--watch-only` refuses every POST. This suite checkout is the catalog and the runner. Its default page is:

```bash
cd ~/projects/aibenchmarksuite
python3 bench.py web --port 8765
```

A second process needs its own port and its own SSH control socket. `BENCH_SSH_CONTROL` keeps it off the shared `~/.ssh/bench-cm` master. A read-only window refuses every POST:

```bash
cd ~/projects/aibenchmarksuite
BENCH_SSH_CONTROL=~/.ssh/bench-cm-t python3 bench.py web --port 8766 --watch-only
```

One recorder is enough. Two recorders will both try to load models on the same hosts.

### A full task, after the model is already running

From the suite checkout. The runner does not load or unload. `local/<preset>` must already be serving on `--host`. `pi` accepts only that local form. The limit is a clock budget, not a `max_tokens` value:

```bash
cd ~/projects/aibenchmarksuite
python3 runner/run.py --bench godot-golf --harness pi --model local/PRESET --host strix2 --budget 30m
```

Smoke stays at 96 tokens. Capture stays at 1024 tokens and does not load a model. Neither one is a score.

### Put a public receipt on the site tree

`receipts/` and `artifacts/` in the suite tree are gitignored. `artifacts/` holds reply text. Leave both uncommitted.

A smoke save in the suite's `bench.py` writes the public fields locally and, when the site tool is present, copies them through `~/projects/aimodels-site/tools/agent_benchmarks.py` into `data/agent-runs/`. The saver drops the reply and refuses an unknown benchmark, a bad host, or a prompt hash that does not match the site catalog. To save one JSON file by hand, from that site repo:

```bash
python3 tools/agent_benchmarks.py self-test
python3 tools/agent_benchmarks.py save receipt.json
```

`self-test` uses a temporary directory. `save` writes `data/agent-runs/`. That directory is still not the live site. `https://aimodels.remnantsecurity.com` changes when `aimodels-site` `main` is pushed. This manual does not merge that branch and does not push. Read `Merge.md` in the suite tree before either step.


## BOSGAME setup

`guide/index.html` is the hand-written hardware guide: BIOS graphics reservation, the 120 GiB ceiling, ROCm, a TensorFold build, then verify and undo. `CLAUDE.md` in that repository says the HTML guide still states that its instructions had not been tested on a physical M5, and that its BIOS diagram is illustrative rather than a screenshot. The changelog after that records real runs on strix1 and strix2. Read the guide's own disclaimer next to the changelog. Do not treat the diagram as a photograph.

`guide/setup-fleet.sh` is the script entry. On a Mac it can be syntax-checked. It refuses to change a machine unless it is running on Linux as the non-root desktop user.

```bash
bash -n guide/setup-fleet.sh
bash guide/setup-fleet.sh --help
bash guide/setup-fleet.sh status
```

`status` is the mode that works on any OS. `up` is the turnkey path. It asks once, uses sudo, and may ask for the disk passphrase if TPM unlock is not enrolled. It then offers a reboot. Run `up` again after the reboot to validate.

![Figure. The `up` branch in the order the script calls its stages. Drawn 26 November 2026 from `guide/setup-fleet.sh`. Opt-in modes such as `engines` are not in this list. The drawing source is `assets/diagram-setup-up.svg`.](assets/diagram-setup-up.png)

### Modes an operator actually types

| Command | What it does |
| --- | --- |
| `up [--hostname NAME]` | Turnkey setup. `--hostname` renames the machine first, including Tailscale when Tailscale is up. |
| `status` | Last recorded result of each stage. |
| `recheck` | Rerun the read-only checks. |
| `m5-check` | Hardware, active GPU memory, ROCm tools. |
| `m5-memory-apply` | Write the 120 GiB ceiling. Asks for the word `APPLY`. Does not reboot. |
| `m5-rocm-install` | Interactive Arch update and the distro HIP SDK. |
| `rocm-user` | Per-user ROCm 10.2 for gfx1151 under `~/.local/opt`. No sudo. `/opt/rocm` stays the pacman copy. |
| `engines` or `engines check` | Opt-in. Builds or reports Strata, TensorFold, and StrixFold. Not part of `up`. |
| `headless` | Mask sleep targets and enable linger, so user units survive logout. |
| `remote-desktop` | wayshare and gliff. Asks for a password once. Do not put that password in a command line or a file. |
| `models-bench` | The site's benchmark plan. Writes a receipt under `~/models/runs/`. This is GPU work. |
| `bench` or `bench watch` | The gum terminal for llama-bench. `bench watch` reattaches. |
| `rpc-test` | llama.cpp RPC self-test on loopback. |
| `coding-preflight PRESET` | Tool-call preflight of one llama.cpp preset. |

A completed stage means the script exited 0. The scripts say so. It does not mean a login was verified.

`engines` is opt-in. Mirai S is not built. Its kernels are CUDA-only.

### User ROCm

`rocm-user` installs AMD's TheRock ROCm 10.2.0 for gfx1151, pinned by size and SHA-256 in the script, and links `~/.local/opt/rocm` at it. Shells and user services take that as the default. The Arch 7.2.4 tree at `/opt/rocm` remains.

`llama-build.sh` builds against the user ROCm, records `BUILT_ROCM`, and keeps a build made with another ROCm under a separate directory name. The changelog records a llama.cpp comparison of 7.2.4 and 10.2.0 on strix1 with no measurable difference on the two GGUF files in that test. That sentence is the changelog's, from 25 November 2026. This edition did not rerun it.

![Figure. Terminal transcript, checked 25 November 2026 at 1:29 pm Central. Both hosts print user ROCm 10.2.0, `rocminfo` gfx1151 OK, and Strata, TensorFold, and StrixFold built. The short hashes in the figure are the ones that transcript printed. "Built" here means the check found the build. It does not mean a model was served.](assets/shot-rocm-engines.png)

### Remote desktop, without the password

`scripts/remote-desktop.sh` installs wayshare for Mac Screen Sharing and for RDP, and gliff for Hyprland-to-Hyprland over SSH. gliff is not the path from a Mac or a phone. `FLEET_RD_NETWORK=tailscale` limits wayshare to Tailscale. The default in the script comments is the LAN and Tailscale.

Both machines run without a monitor attached. wayshare cannot capture Hyprland's `FALLBACK` output. `scripts/rd-output.sh` runs before each start and leaves one output, creating a virtual headless output when no monitor is connected. The config does not pin a monitor name.

The older Mac-side wayvnc tunnel, `scripts/omarchy-vnc`, is not part of the M5 flow.

### What `up` does not finish

These stay with a person: agent logins, BIOS power-loss and wake-on-LAN settings, and a Tailscale key expiry when no API key file is present. The Strix machines are outside Build Fleet. Do not register one with `buildctl host add`. A build issued from this Mac over SSH to a Strix host is prefixed with `BUILDFLEET_LOCAL=1` for that reason.

`verify-omarchy.sh` still assumes a full fleet node, not a fresh M5. The changelog also records that strix2 had no TPM unlock yet, so a reboot of strix2 stops at the disk passphrase on the console.

Sandbox tests for boot-parameter edits:

```bash
bash tests/sandbox/run.sh
```

That suite needs Docker. It stubs hardware and sudo. It is not a substitute for `m5-check` on the machine.


## Presets and model-serve

Edit recipes in `~/projects/bosgame/guide/models/presets.tsv`. Do not keep a second recipe list in the suite tree. strix2 can be outside the file sync and then holds a copy under `~/.local/share/bosgame-guide/`. After a change, copy `presets.tsv` and `model-serve.sh` to that host and check the hashes before overwriting a copy that has diverged.

```bash
bash guide/scripts/model-serve.sh presets
bash guide/scripts/model-serve.sh status
bash guide/scripts/model-serve.sh start PRESET [PORT]
bash guide/scripts/model-serve.sh stop [PORT]
```

`start` takes a preset name or a GGUF path. The default port in `model-serve.sh` is 18082, because the comment in that script reserves 18080 and 18081 for other tools on the Macs. The library page uses 18083–18099 for llama-server units. A direct `start` and a library load can therefore land on different ports. Both still have to be loopback.

`CTX` overrides the context for one start. The preset context is the recipe. A running server whose context is smaller than its recipe is `ctx_mismatch` on the library page and can be reloaded from the recipe.

![Figure. Column order in `presets.tsv`. Drawn 29 November 2026 from the header comments and from `model-serve.sh`. Column 8 is why columns 6 and 7 cannot be left empty on an engine row: the shell `read` used by the script collapses empty fields. The note under the columns names the engines `model-serve.sh` exits on, including libstrix.](assets/diagram-preset-columns.png)

### Rows in the working copy

Twenty-three data rows were in `guide/models/presets.tsv` when it was opened again for the commit audit. Context is the number in column 4. "One box" means column 6 is 1 or absent. The six rows after the Halogen row were not in the seventeen-row table this chapter used to print.

| Preset | Engine | Boxes | Context | What the row is for |
| --- | --- | --- | --- | --- |
| `flash-next` | llama.cpp | 1 | 131072 | Primary one-box Qwen3.8 Flash Next GGUF, with its vision projector. |
| `qwen27b-q8` | llama.cpp | 1 | 131072 | Non-abliterated 27B, with vision. |
| `qwen27b-q6k` | llama.cpp | 1 | 262144 | Abliterated 27B Q6_K, with vision. |
| `qwen27b-q4k` | llama.cpp | 1 | 131072 | Smaller abliterated 27B, with vision. |
| `gemma4-heretic` | llama.cpp | 1 | 65536 | Abliterated Gemma Q4_K_M, with vision. |
| `mellum` | llama.cpp | 1 | 65536 | Small coding sidecar. No vision projector. |
| `glm-flash` | llama.cpp | 1 | 16384 | One-box GLM. Under 64K, so the lab marks it smoke tests only. |
| `inkling2-mini` | llama.cpp | 1 | 131072 | Inkling 2 Mini Q8_0, with vision. |
| `inkling2-mini-agent` | llama.cpp | 1 | 131072 | Same weights, no vision, medium effort, 8192 thinking cap. |
| `inkling2-mini-fast` | llama.cpp | 1 | 131072 | Same weights, no vision, minimal effort, 2048 thinking cap. |
| `qwen27b-bf16` | llama.cpp | 1 | 131072 | Abliterated BF16 reference, with vision. |
| `gemma4-heretic-q6k` | llama.cpp | 1 | 65536 | Same Gemma family at Q6_K, with vision. |
| `gemma4-heretic-q8` | llama.cpp | 1 | 65536 | Same Gemma family at Q8_0, with vision. |
| `deepseek41-flash` | llama.cpp | 2 | 65536 | Both machines. Column 7 is `--lazy-mode on`. |
| `glm-flash-2box` | llama.cpp | 2 | 131072 | Both machines, agent-sized context. The 25 November changelog says this row had not been loaded yet. |
| `flash-next-strata` | strata | 1 | 131072 | Strata only. Flags: `--resident-experts --expert-cache 24576`. No vision. |
| `halogen-qwen3.8-flash-next` | halogen | 1 | 262144 | Halogen v2 checkpoint. Not the Unsloth GGUF. Vision column is `-`. |
| `flash-next-vk` | llama.cpp | 1 | 131072 | Same Flash Next weights, Vulkan backend, no vision projector. |
| `flash-next-vk-dflash` | llama.cpp | 1 | 131072 | Same weights, with a DFlash draft column. Present in this guide copy. This pass did not copy the row to a host and did not load it. |
| `glm-flash-fast` | llama.cpp | 1 | 131072 | One-box GLM at the 128K recipe, no vision projector. |
| `glm-flash-2box-fast` | llama.cpp | 2 | 131072 | Both machines. Same GLM family, no vision projector. |
| `libstrix-inkling2-mini` | libstrix | 1 | 131072 | Inkling 2 Mini NVFP4/MXFP8 folder. `libstrix-serve.sh` on `127.0.0.1:18130`. Load it alone. |
| `strixfold-deepseek-v4.1-flash` | strixfold | 2 | 63488 | DeepSeek V4.1 Flash EXL3 across both machines. Rank 0 listens on `127.0.0.1:18100`. |

The library page in the fixtures-and-judging checkout sets `abliterated` when the weight path starts with `abliterated/`. A note that says "abliterated" is not enough. The path is the flag.

Weights that are installed and deliberately have no llama.cpp preset include embedding, speech, and the ComfyUI image model. The afternoon screenshot below is from before `flash-next-strata` was the serving row for the GSQ pack. The pack's reason text in that shot is historical. The current row is `flash-next-strata`.

![Figure. Library list, 25 November 2026, about 1:31 pm Central. Four installed files with a reason each. The GSQ row says mainline llama.cpp cannot load it. Later the same day the Strata preset was added. bge, Qwen-Image, and NeuTTS remain outside the chat presets.](assets/shot-not-servable.png)

### What model-serve will not open

```text
halogen | strixfold | tensorfold | libstrix
  -> message, exit 2
llama.cpp or empty engine
  -> llama-server, after the GGUF check
strata
  -> Strata's OpenAI server, same unit name
anything else
  -> "Unknown engine", exit 2
```

![Figure. Which program is allowed to start each engine value. Drawn 28 November 2026 from `model-serve.sh` and from `aibenchmarksuite-fixtures-judging/fleet.py`.](assets/diagram-start-path.png)

A `boxes` value of 2 refuses to start unless `RPC` is set to `WORKER_IP:PORT`. The script checks that shape. It does not print a usable address in this manual.

Halogen's own script is `guide/scripts/halogen-serve.sh`. Usage, from the header opened for this edition:

```bash
halogen-serve start [PORT] [CHECKPOINT]
halogen-serve stop [PORT]
halogen-serve status [PORT]
halogen-serve logs [PORT]
```

Default port 18102. Default checkpoint `qwen38-flash-next-v2.hgn` beside its ngram table and drafter. The header says image 0.20.7 cannot read the local Unsloth UD-IQ4_XS because of tensor type 42. Do not point the Halogen preset at that GGUF. The script binds `127.0.0.1` and does not change host sysctls.

StrixFold's script is `guide/scripts/strixfold-serve.sh`. Its modes include `inputs`, `copy`, `deploy`, `verify`, `conf`, `up`, `down`, `status`, and `chat`. The changelog records a real up/down on both machines. The fixtures-and-judging pair load calls `up` for the StrixFold preset and `down` to unload it. `model-serve.sh` still exits 2 on that row. libstrix's script is `guide/scripts/libstrix-serve.sh`. `model-serve.sh` exits 2 on that row too. The lab page is the start path.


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


## Two-box serving

Column 6 equal to 2 is a preset that does not fit on one machine. The working copy has four such rows. Three are llama.cpp RPC: `deepseek41-flash`, `glm-flash-2box`, and `glm-flash-2box-fast`. The fourth is `strixfold-deepseek-v4.1-flash`. That row is not the RPC pair.

One host serves the API. The other runs `rpc-server` and lends its GPU. `fleet.pair_plan` keeps a pair that is already running. Otherwise it picks the host with the most free GTT that has the files. The arrangement described in `AGENTS.md` has strix2 serving and strix1 lending. The afternoon screenshot matches that sentence. A later plan can place the pair the other way. Read the card. Do not assume the afternoon direction forever.

![Figure. The llama.cpp RPC pair, and the separate StrixFold path. Drawn 29 November 2026 from `fleet.load_pair` and from `model-serve.sh`. No link address is printed. The button on the live page says "Review unloading both…". The drawing uses the request name, `evict: true`.](assets/diagram-two-box.png)

`rpc-server` has no authentication. `fleet.load_pair` refuses to start the worker unless all of these are true:

1. The worker's ufw is active.
2. It is enabled at boot.
3. It drops incoming traffic by default.
4. The main host's link address is in the worker's allowed list for port 50052.

Do not weaken those checks. Do not bind the worker to anything except the Thunderbolt address. The allow rule is added once per pair by a person with sudo, using `rpc.sh link` in the guide, or the command `fleet.py` prints when the rule is missing. Agents do not run sudo. This manual does not contain that command, because the command contains the link address.

Two-box llama-server units go in `llama-large.slice`. systemd-oomd watches `app.slice` and killed a DeepSeek load there. The transcript below is that kill, and a later start that landed in `llama-large.slice` with `--lazy-mode on`.

![Figure. Transcript checked 25 November 2026 at 1:30 pm Central. At 11:47 am, systemd-oomd marked `llama-server-18083` for killing because `app.slice` stayed above 50 percent memory pressure. A later start the same day is in `llama-large.slice`, and the server command line includes `--lazy-mode on`. The preset's column 7 is that flag. Without it, the iGPU's mmap report turns lazy reading off and the Engram table is read into RAM.](assets/shot-oomd.png)

`Clear both and load` is `evict: true`. It unloads every other llama-server on both machines before the load. Use it only when the operator asked for that model in this session. Other people use these machines.

`load_pair` in the fixtures-and-judging `fleet.py` checks the engine before it unloads anything. A StrixFold recipe calls `strixfold.load` and does not start `rpc-server`. Any other recipe whose engine is not llama.cpp raises: "`<preset>` is a `<engine>` preset. Two-box load only starts llama.cpp." Strata, Halogen, and libstrix are one box in the current recipe, so that raise is not how they start.

While a pair is up, do not start a GPU test on either host unless the operator said to. Build work can proceed. A GPU job cannot.

### What is pooled, and what is not

Each machine keeps its own 120 GiB GTT ceiling. The cable does not add those ceilings into one 240 GiB device. `load_pair` places about half the weights on each side and still wants headroom free on both. The loader's own note says it peaks around 20 GiB of RAM on the main. `AGENTS.md` says about half the weights plus 20 GiB free on each host. The recorded DeepSeek load below is one run's split, 60.8 GiB and 57.3 GiB, not a formula that every preset will repeat.

The library start is `fleet.load_pair` in the checkout that is serving the page. It probes and chooses main and worker. A StrixFold recipe leaves the RPC path and calls `strixfold.load`. Any other recipe whose engine is not llama.cpp is refused before anything is unloaded. For a llama.cpp pair it starts `llama-rpc-50052` on the worker only when that host's firewall is already on and the main host is already allowed to port 50052. The worker listens on the Thunderbolt address. It does not listen on `0.0.0.0`.

A direct `model-serve.sh start` of a two-box row exits 2 until `RPC` is set to `WORKER_IP:PORT`. The script's own error mentions `rpc.sh worker`. That mode binds the address of the route to the peer, which the script comment describes as the LAN path, and it can call sudo to add a firewall rule. The library path does not use it. The permanent cable rule is `rpc.sh link`, once per pair, by a person with sudo. This manual does not print that command: the command contains the link address. After the worker is up, the main host is:

```bash
RPC=<worker-address>:50052 bash ~/projects/bosgame/guide/scripts/model-serve.sh start PRESET
```

Type the address at the host. Leave it out of the manual, the receipt, and the screenshot.

Stopping a pair from the library unloads the llama-server on the main and stops `llama-rpc-50052` on the worker. `rpc.sh stop` also tries to delete a firewall rule that `rpc.sh worker` added. The permanent link rule is a different rule. Leave it in place. Before the next load, read free GTT and free RAM on both hosts. A worker unit that is still active is still holding that GPU.

### Recorded pair result, not a new run

`bosgame/docs/CHANGELOG.md` for 25 November 2026 records one `deepseek41-flash` load: about 110 seconds, 60.8 GiB GPU on strix1 and 57.3 GiB on strix2, then 130 tok/s prompt and 15.0 tok/s generation on a 297-token prompt. `glm-flash-2box` is in the same section as not loaded yet. This edition did not repeat the load.

The same changelog says the IQ1_M pack is the weight file for that preset. On the evening of 25 November the library showed the preset with the files missing on both hosts. This edition did not list the directories again. Leave the preset row in place. Restoring the pack is `models-sync.sh`, not a new recipe. Removing the pack drops llama.cpp serving of that file, image prompts that need its vision projector, and the RPC baseline recorded earlier that day.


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


## Failure modes

These rows are the cases the opened files and the 25 November notes already describe. A row is a procedure. It is not a new measurement.

| What you see | Where it is written | What to do |
| --- | --- | --- |
| The GPU busy meter sits at 100 while the machine is idle | `AGENTS.md`. The lab dropped that counter | Read package power, edge temperature, and GTT. The bench TUI crop in the next chapter prints the old counter during a real llama-bench run. That run's watts are not a cap |
| systemd-oomd kills `llama-server-*` in `app.slice` | The 25 November transcript. Two-box units belong in `llama-large.slice` | Stop the failed unit if this session started it. The next two-box start has to land in `llama-large.slice`. `deepseek41-flash` also needs `--lazy-mode on` |
| Strata's `auto` cache leaves about 1.2 GiB MemAvailable, then swap | `bosgame/docs/CHANGELOG.md`, 25 November, idle strix1. The preset row is the other setting: 47.3 GiB left, GTT 52.1 GiB | Keep `--resident-experts --expert-cache 24576`. A second model on that host has to fit in what is actually free. `fleet.load` refuses a llama.cpp or Strata load when the weight size plus 10 GiB exceeds free GTT |
| Halogen Load refuses even though the 10 GiB allowance would have fit | Fixtures-and-judging `fleet.py`. Halogen headroom is 0 | The row's GiB is the resident files. Free GTT has to cover that figure alone |
| `model-serve.sh` exits 2 on a Halogen, StrixFold, TensorFold, or libstrix row | The engine case in `model-serve.sh` | Halogen, libstrix, and StrixFold start from the fixtures-and-judging page. TensorFold still has no preset |
| libstrix Load names another engine, or says GPU memory is already in use | `fleet._load_libstrix`. Alone on the box, and at most 8 GiB of GTT already used | Unload the other engine first. The row's GiB is 80 percent of the GPU cap |
| A one-host unload of port 18100 | `fleet.unload` | StrixFold unloads as `both/<preset>`, which runs `strixfold-serve.sh down` |
| A second engine beside Halogen | `bench.halogen_sharing_warning` | The page warns and waits. On 26 November that arrangement stalled Halogen. Confirm only when that load is the request |
| Smoke, capture, or a scored run on a host marked for local coding | `bench.py` and `runner/session.py` | Benchmarks wait. Load and unload ask again, because a coding CLI may be using the model |
| A two-box start exits 2 and names `rpc.sh worker` | `model-serve.sh` when `RPC` is empty | Use the library load, or set `RPC` to the Thunderbolt worker that is already allowed on 50052. `rpc.sh worker` is the LAN path and can take sudo |
| `/health` never answers | `model-serve.sh` waits about 10 minutes, then points at `journalctl --user -u llama-server-<port>` | Read those lines. Stop that unit if this session started it. A reboot is not the first step |
| A second page and this one both change models | Two checkouts, two processes | One recorder. The other window is `--watch-only` on another port, with its own `BENCH_SSH_CONTROL` |
| A smoke or capture stops in the first sentence | Smoke is 96 tokens. Capture is 1024. The runner's limit is `--budget` | Leave those caps. A full task is `runner/run.py` against a model that is already up |
| Someone proposes `GGML_CUDA_ENABLE_UNIFIED_MEMORY=1` | Not set in `model-serve.sh`, `presets.tsv`, or either `fleet.py` opened for this edition | Leave it unset. The 120 GiB ceiling is `ttm.pages_limit=31457280`. `docs/manual/check-sources.sh` fails if that variable is added on the serve path |
| Someone proposes `amd_iommu=off`, or switching IOMMU off in BIOS | Measured on strix2 on 30 November 2026: no gain for Halogen or llama.cpp on ROCm, 2 to 6% for Vulkan. It costs the NPU and Thunderbolt DMA protection, and the BIOS switch broke both Thunderbolt links | Keep IOMMU Enabled in BIOS and `iommu=pt` on the boot line, as both boxes run now. See `docs/tuning/2026-11-30-iommu-on-vs-off.md` |

::: guardrail
Bind model servers to `127.0.0.1`. Bind `rpc-server` to the Thunderbolt address, never to `0.0.0.0`. Keep the link address out of files, receipts, and screenshots. Leave `GGML_CUDA_ENABLE_UNIFIED_MEMORY` unset.
:::

### A unit that is hung

On the host, for a llama.cpp or Strata unit this session started:

```bash
systemctl --user status llama-server-PORT --no-pager
journalctl --user -u llama-server-PORT -n 20 --no-pager
bash ~/projects/bosgame/guide/scripts/model-serve.sh stop PORT
```

For the RPC worker this session started, stop the unit and leave the permanent cable rule:

```bash
systemctl --user stop llama-rpc-50052
```

`rpc.sh stop` also removes a firewall rule that `rpc.sh worker` added. Use that only when this session added the worker that way. Halogen's stop is `halogen-serve.sh stop`, default port 18102. After any of these, read free GTT and free RAM on both hosts before the next start. Units outside `llama-server-*`, `llama-rpc-50052`, and that Halogen port stay untouched.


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


## Appendix: where a size comes from

The preset table in the presets chapter is the roster: seventeen rows, engine, boxes, and context, from `presets.tsv` opened for this edition. That file has no byte size. `model-serve.sh presets` on a host prints present or missing. It does not print bytes. This build did not stat the hosts.

These are the sizes already written in a caption or a changelog row above. They are that source's number on that date.

| Preset | What was written | Source |
| --- | --- | --- |
| `flash-next` | 88.1 GiB, and the screen labeled 64K | Library crop, 25 November 2026, 1:30 pm. The preset file lists context 131072 |
| `qwen27b-q6k` | 256K on that same screen | Matches context 262144 in the preset file. The crop's GiB was not copied into a caption |
| `deepseek41-flash` | 113.3 GiB on the loaded row. Changelog: 60.8 GiB GPU on strix1 and 57.3 GiB on strix2 | Afternoon crop, and `bosgame/docs/CHANGELOG.md`. Evening catalog: files missing. Not re-listed |
| `glm-flash-2box` | Not loaded | Changelog, 25 November 2026 |
| `flash-next-strata` | GTT 52.1 GiB and MemAvailable 47.3 GiB on the preset cache setting | Changelog cache test on idle strix1. The rejected `auto` setting left 1.2 GiB |
| `halogen-qwen3.8-flash-next` | 112.6 GiB on the library row | Evening crop, 25 November 2026. That figure is the resident set the page summed. This edition did not re-stat the four files |

Peak RAM for the other rows is not in those sources. The live catalog is the place to read it, on the day you load.


