# Local AI Lab and BOSGAME M5

Technical manual. Edition 28 November 2026.

<div class="doc-meta">
<p><b>Built</b> {{BUILT_AT}}</p>
<p><b>Hardware</b> strix1 and strix2, each a BOSGAME M5: Ryzen AI Max+ 395, Radeon 8060S, 128 GB RAM, 120 GiB GTT ceiling</p>
<p><b>Stack in the sources</b> User ROCm 10.2.0 on the engines transcript of 25 November 2026. This build did not re-read the kernel</p>
<p><b>Suite</b> {{SUITE_REV}}</p>
<p><b>Bosgame</b> {{BOSGAME_REV}}</p>
<p><b>Lab page</b> {{WEBUI_REV}}</p>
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
