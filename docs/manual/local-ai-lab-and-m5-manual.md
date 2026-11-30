# Local AI Lab and BOSGAME M5

Technical manual. Edition 26 November 2026.

<div class="doc-meta">
<p><b>Built</b> 26 November 2026, 19:10 UTC</p>
<p><b>Hardware</b> strix1 and strix2, each a BOSGAME M5: Ryzen AI Max+ 395, Radeon 8060S, 128 GB RAM, 120 GiB GTT ceiling</p>
<p><b>Stack in the sources</b> User ROCm 10.2.0 on the engines transcript of 25 November 2026. This build did not re-read the kernel</p>
<p><b>Suite</b> main 5b21d35-dirty</p>
<p><b>Bosgame</b> strix1-setup 8978dd2-dirty</p>
<p><b>Web UI</b> web-ui-improvements e5a74be-dirty</p>
</div>

This manual is the operator's description of two repositories and the two BOSGAME M5 machines they drive. It is a procedure and a map. It is not a benchmark report, and it does not add a score.

The edition was written from the files named in the last section. The hosts were not probed again on 26 November 2026. A figure that shows a speed, a watt reading, or a free-memory reading is copying a screenshot or a table that already existed. The caption says which one.

## What the three trees are

| Tree | Role |
| --- | --- |
| `~/projects/bosgame` | Setup guide and scripts for an M5. Recipes live in `guide/models/presets.tsv`. Serving lives in `guide/scripts/model-serve.sh`. |
| `~/projects/aibenchmarksuite` | The 25-task catalog, the runner, and the lab program in this checkout. This manual's lab commands refer to this tree unless a sentence names the other one. |
| `~/projects/aibenchmarksuite-web-ui` | A separate checkout of the library page. Its `fleet.py` can start Halogen. The library screenshots in this manual were taken from that page. |

The header above is filled in by `docs/manual/build-manual.sh` from `git describe --always --dirty` and the branch name. A `-dirty` suffix means that checkout had uncommitted changes when the file was built. The working copies are what the manual describes, including uncommitted edits. `HANDOVER.md` in the suite tree is a session note and stays untracked. This build does not commit it and does not ignore it.

`AGENTS.md` now says to trust `git status` for the branch and for uncommitted files. The live git command remains the check. One sentence in that file still says there is no agent runner. `runner/run.py` is in the tree. Trust the file over that sentence.

![Figure. The three trees and the two machines. Drawn 26 November 2026 from the repository layout. The drawing is not a network diagram and it contains no addresses.](assets/diagram-repositories.png)

## How to read a figure

Screenshots are crops of a real screen or a real terminal transcript. The clock in the caption is the time of that capture, not the edition date.

Diagrams were drawn for this edition. They omit link addresses on purpose. The Thunderbolt cable uses link-local addresses. Those addresses stay out of this manual.

Charts copy numbers from `HANDOVER.md` or from `bosgame/docs/CHANGELOG.md`. Each bar is labeled with the condition that source row actually wrote: host, engine build, sample size, or the word approximate. The handover table does not record one shared prompt length, a KV-cache type, or a Vulkan-versus-ROCm flag on every row, so the chart does not add those. A taller bar is a different run. It is not a winner.

## Words this manual uses

| Word | Meaning here |
| --- | --- |
| GTT | GPU-addressable memory borrowed from system RAM. Each machine has its own 120 GiB ceiling. The page's "120G free" pill is free GTT on that machine. Two machines do not become one 240 GiB pool. |
| Preset | One row of `presets.tsv`. The name is the model id clients see. |
| Strata | The engine in column 8 for `flash-next-strata`. `model-serve.sh` starts Strata's own server for that row, one box, and refuses `RPC`. |
| RPC / two-box | Column 6 equal to 2. One host serves `llama-server`. The other runs `rpc-server` as `llama-rpc-50052` and lends its GPU. The library binds that worker to the Thunderbolt address. The address stays out of this manual. |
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

The machine cards do not show GPU busy percent. That counter reads 100 on an idle Strix Halo. The cards show CPU, RAM, GTT, package power, and edge temperature. Package power on the card fills its meter at 120 W. Edge temperature fills at 100 °C. The number beside the meter is the reading. Package power is the sensor reading, not a wall meter.

![Figure. How to read the 120 GiB figure. Drawn 26 November 2026 from `m5-ai.sh`'s page limit and from the lab's own description of GTT. Disk is not on this bar.](assets/diagram-memory.png)

![Figure. Library header, 25 November 2026, about 9:36 pm Central, from the web-ui lab. Both hosts show 0 models loaded, 119.9G of 120G GTT free, and RAM free at 113.2G and 112.8G of 124.4G. The thin bars are empty because nothing is loaded. This crop does not say "disk".](assets/shot-memory-bars.png)

The same evening's catalog, fetched from that lab and not re-fetched for this edition, reported two disk facts: strix1 root about 93.5 percent used with 120.7 GiB free, and strix2 root with 324.2 GiB free. Those numbers are not in the header pills. A later boot can change them. Read the catalog or the host before acting on them.

![Figure. strix1 machine card, 25 November 2026, about 1:30 pm Central. The card says it is lending its GPU to strix2 for `deepseek41-flash`. RAM is 79.5 of 124.4 GiB and GPU memory is 61 of 120 GiB. Package power on this card reads 24.1 W and the edge reads 39 °C. That is this moment, not a power cap.](assets/shot-lending.png)

### Power mode

`HANDOVER.md`, updated 25 November 2026, records strix2 package power near 55 W on the runs in its results table, and strix1 near 110 W. Software cannot read the BIOS menu. The operator set strix2 BIOS Power Mode Select to Performance at the console that evening, and reported that IOMMU was already enabled. This manual does not claim the menu was read back.

`HANDOVER.md` also contains optional memlock steps and an optional `iommu=pt` boot line. They were not applied. This manual does not repeat them as commands to run. Do not set `amd_iommu=off`.

### Locks

Before loading a model or starting other GPU work, check free GTT and free RAM on both hosts, and check whether `/run/user/1000/bench-gpu.lock` is held. A held lock means leave that machine alone. A model loaded across both GPUs blocks GPU tests on both hosts.

Do not stop, restart, or unload a service this session did not start. Units outside `llama-server-*` and `llama-rpc-50052` are out of scope for the suite's unload path. Halogen's own stop path is the exception named in the web-ui checkout: port 18102. Ask before unloading a model that is already running.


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

`stop` is `systemctl --user stop llama-server-<port>`. Strata uses that same unit name. The script refuses `halogen`, `strixfold`, and `tensorfold` before it opens the file.

Halogen, on the host that has the checkpoint:

```bash
bash ~/projects/bosgame/guide/scripts/halogen-serve.sh start
bash ~/projects/bosgame/guide/scripts/halogen-serve.sh stop
bash ~/projects/bosgame/guide/scripts/halogen-serve.sh status
```

The default port is 18102. The web-ui checkout's Load is the path that applies the Halogen fit check and then calls this script. The suite checkout's `fleet.py` has no Halogen start.

StrixFold is `guide/scripts/strixfold-serve.sh`. The library table does not call it. Leave it down unless the operator asked for that run.

### The lab page, and which checkout

The evening page on port 8767 was started from the web-ui checkout. That checkout can load Halogen. Start it only when that port is free:

```bash
cd ~/projects/aibenchmarksuite-web-ui
BENCH_SSH_CONTROL=~/.ssh/bench-cm-ui python3 bench.py web --port 8767 --no-recorder
```

`--no-recorder` leaves manual Load, Smoke, and Capture enabled and turns the background recorder off. This suite checkout is the catalog and the runner. Its default page is:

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

![Figure. Column order in `presets.tsv`. Drawn 26 November 2026 from the header comments and from `model-serve.sh`. Column 8 is why columns 6 and 7 cannot be left empty on an engine row: the shell `read` used by the script collapses empty fields.](assets/diagram-preset-columns.png)

### Rows in the working copy

Seventeen data rows were in the file opened for this edition. Context is the number in column 4. "One box" means column 6 is 1 or absent.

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

The library page in the web-ui checkout sets `abliterated` when the weight path starts with `abliterated/`. A note that says "abliterated" is not enough. The path is the flag.

Weights that are installed and deliberately have no llama.cpp preset include embedding, speech, and the ComfyUI image model. The afternoon screenshot below is from before `flash-next-strata` was the serving row for the GSQ pack. The pack's reason text in that shot is historical. The current row is `flash-next-strata`.

![Figure. Library list, 25 November 2026, about 1:31 pm Central. Four installed files with a reason each. The GSQ row says mainline llama.cpp cannot load it. Later the same day the Strata preset was added. bge, Qwen-Image, and NeuTTS remain outside the chat presets.](assets/shot-not-servable.png)

### What model-serve will not open

```text
halogen | strixfold | tensorfold
  -> message, exit 2
llama.cpp or empty engine
  -> llama-server, after the GGUF check
strata
  -> Strata's OpenAI server, same unit name
anything else
  -> "Unknown engine", exit 2
```

![Figure. Which program is allowed to start each engine value. Drawn 26 November 2026 from `model-serve.sh` and from `aibenchmarksuite-web-ui/fleet.py`.](assets/diagram-start-path.png)

A `boxes` value of 2 refuses to start unless `RPC` is set to `WORKER_IP:PORT`. The script checks that shape. It does not print a usable address in this manual.

Halogen's own script is `guide/scripts/halogen-serve.sh`. Usage, from the header opened for this edition:

```bash
halogen-serve start [PORT] [CHECKPOINT]
halogen-serve stop [PORT]
halogen-serve status [PORT]
halogen-serve logs [PORT]
```

Default port 18102. Default checkpoint `qwen38-flash-next-v2.hgn` beside its ngram table and drafter. The header says image 0.20.7 cannot read the local Unsloth UD-IQ4_XS because of tensor type 42. Do not point the Halogen preset at that GGUF. The script binds `127.0.0.1` and does not change host sysctls.

StrixFold's script is `guide/scripts/strixfold-serve.sh`. It is not a preset start. Its modes include `inputs`, `copy`, `deploy`, `verify`, `conf`, `up`, `down`, `status`, and `chat`. The changelog records a real up/down on both machines. The library table does not call this script.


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


## Two-box serving

Column 6 equal to 2 is a preset that does not fit on one machine. The working copy has two such rows: `deepseek41-flash` and `glm-flash-2box`.

One host serves the API. The other runs `rpc-server` and lends its GPU. `fleet.pair_plan` keeps a pair that is already running. Otherwise it picks the host with the most free GTT that has the files. The arrangement described in `AGENTS.md` has strix2 serving and strix1 lending. The afternoon screenshot matches that sentence. A later plan can place the pair the other way. Read the card. Do not assume the afternoon direction forever.

![Figure. The two roles. Drawn 26 November 2026 from `AGENTS.md` and from `model-serve.sh`. No link address is printed.](assets/diagram-two-box.png)

`rpc-server` has no authentication. `fleet.load_pair` refuses to start the worker unless all of these are true:

1. The worker's ufw is active.
2. It is enabled at boot.
3. It drops incoming traffic by default.
4. The main host's link address is in the worker's allowed list for port 50052.

Do not weaken those checks. Do not bind the worker to anything except the Thunderbolt address. The allow rule is added once per pair by a person with sudo, using `rpc.sh link` in the guide, or the command `fleet.py` prints when the rule is missing. Agents do not run sudo. This manual does not contain that command, because the command contains the link address.

Two-box llama-server units go in `llama-large.slice`. systemd-oomd watches `app.slice` and killed a DeepSeek load there. The transcript below is that kill, and a later start that landed in `llama-large.slice` with `--lazy-mode on`.

![Figure. Transcript checked 25 November 2026 at 1:30 pm Central. At 11:47 am, systemd-oomd marked `llama-server-18083` for killing because `app.slice` stayed above 50 percent memory pressure. A later start the same day is in `llama-large.slice`, and the server command line includes `--lazy-mode on`. The preset's column 7 is that flag. Without it, the iGPU's mmap report turns lazy reading off and the Engram table is read into RAM.](assets/shot-oomd.png)

`Clear both and load` is `evict: true`. It unloads every other llama-server on both machines before the load. Use it only when the operator asked for that model in this session. Other people use these machines.

`load_pair` in the web-ui `fleet.py` checks the engine before it unloads anything. If the recipe engine is not llama.cpp, it raises: "`<preset>` is a `<engine>` preset. Two-box load only starts llama.cpp." Strata is one box in the current recipe, so that path is not how Strata starts.

While a pair is up, do not start a GPU test on either host unless the operator said to. Build work can proceed. A GPU job cannot.

### What is pooled, and what is not

Each machine keeps its own 120 GiB GTT ceiling. The cable does not add those ceilings into one 240 GiB device. `load_pair` places about half the weights on each side and still wants headroom free on both. The loader's own note says it peaks around 20 GiB of RAM on the main. `AGENTS.md` says about half the weights plus 20 GiB free on each host. The recorded DeepSeek load below is one run's split, 60.8 GiB and 57.3 GiB, not a formula that every preset will repeat.

The library start is `fleet.load_pair` in the checkout that is serving the page. It probes, chooses main and worker, and refuses a recipe engine other than llama.cpp before it unloads anything. It starts `llama-rpc-50052` on the worker only when that host's firewall is already on and the main host is already allowed to port 50052. The worker listens on the Thunderbolt address. It does not listen on `0.0.0.0`.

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


## Failure modes

These rows are the cases the opened files and the 25 November notes already describe. A row is a procedure. It is not a new measurement.

| What you see | Where it is written | What to do |
| --- | --- | --- |
| The GPU busy meter sits at 100 while the machine is idle | `AGENTS.md`. The lab dropped that counter | Read package power, edge temperature, and GTT. The bench TUI crop in the next chapter prints the old counter during a real llama-bench run. That run's watts are not a cap |
| systemd-oomd kills `llama-server-*` in `app.slice` | The 25 November transcript. Two-box units belong in `llama-large.slice` | Stop the failed unit if this session started it. The next two-box start has to land in `llama-large.slice`. `deepseek41-flash` also needs `--lazy-mode on` |
| Strata's `auto` cache leaves about 1.2 GiB MemAvailable, then swap | `bosgame/docs/CHANGELOG.md`, 25 November, idle strix1. The preset row is the other setting: 47.3 GiB left, GTT 52.1 GiB | Keep `--resident-experts --expert-cache 24576`. A second model on that host has to fit in what is actually free. `fleet.load` refuses a llama.cpp or Strata load when the weight size plus 10 GiB exceeds free GTT |
| Halogen Load refuses even though the 10 GiB allowance would have fit | Web-ui `fleet.py`. Halogen headroom is 0 | The row's GiB is the resident files. Free GTT has to cover that figure alone |
| `model-serve.sh` exits 2 on a Halogen, StrixFold, or TensorFold row | The engine case in `model-serve.sh` | Halogen goes through `halogen-serve.sh` or the web-ui Load. StrixFold stays out of the library table |
| A two-box start exits 2 and names `rpc.sh worker` | `model-serve.sh` when `RPC` is empty | Use the library load, or set `RPC` to the Thunderbolt worker that is already allowed on 50052. `rpc.sh worker` is the LAN path and can take sudo |
| `/health` never answers | `model-serve.sh` waits about 10 minutes, then points at `journalctl --user -u llama-server-<port>` | Read those lines. Stop that unit if this session started it. A reboot is not the first step |
| A second page and this one both change models | Two checkouts, two processes | One recorder. The other window is `--watch-only` on another port, with its own `BENCH_SSH_CONTROL` |
| A smoke or capture stops in the first sentence | Smoke is 96 tokens. Capture is 1024. The runner's limit is `--budget` | Leave those caps. A full task is `runner/run.py` against a model that is already up |
| Someone proposes `GGML_CUDA_ENABLE_UNIFIED_MEMORY=1` | Not set in `model-serve.sh`, `presets.tsv`, or either `fleet.py` opened for this edition | Leave it unset. The 120 GiB ceiling is `ttm.pages_limit=31457280`. `docs/manual/check-sources.sh` fails if that variable is added on the serve path |
| Someone proposes `iommu=pt` or `amd_iommu=off` | `HANDOVER.md` lists `iommu=pt` as optional. It was not applied. The operator reported IOMMU already enabled in BIOS | Leave the boot line as `m5-ai.sh` wrote it. This manual does not add either parameter |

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


