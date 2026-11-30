# Local AI Lab and BOSGAME M5

Technical manual. Edition 26 November 2026.

<div class="doc-meta">
<p><b>Built</b> {{BUILT_AT}}</p>
<p><b>Hardware</b> strix1 and strix2, each a BOSGAME M5: Ryzen AI Max+ 395, Radeon 8060S, 128 GB RAM, 120 GiB GTT ceiling</p>
<p><b>Stack in the sources</b> User ROCm 10.2.0 on the engines transcript of 25 November 2026. This build did not re-read the kernel</p>
<p><b>Suite</b> {{SUITE_REV}}</p>
<p><b>Bosgame</b> {{BOSGAME_REV}}</p>
<p><b>Web UI</b> {{WEBUI_REV}}</p>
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
