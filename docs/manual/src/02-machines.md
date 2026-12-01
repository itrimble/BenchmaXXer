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
