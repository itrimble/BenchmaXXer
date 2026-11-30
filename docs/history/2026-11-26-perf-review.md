# Performance review, 26 November 2026

Research note for the two Bosgame M5s. Written in the `perf-review` worktree at `5b21d35`. No host was contacted. No flag, preset, BIOS setting, or engine binary was changed. No commit.

The numbers below are either Ian's published measurements or other people's, on their boxes and their binaries. Nothing in this file is a new measurement from this session.

## What is worth doing

Ranked for this lab's job: one agent stream per GPU, long prompts and long answers, presets at one slot. Overnight wall-clock is already two hosts with one cell each. That design stays.

1. **Read the serving flags before swapping backends.** On Inkling-2-Mini at 8K, Ian measured stock ROCm at 16.55 tok/s and Vulkan at 25.53. The same thread says most of that gap is the settings: ROCm with flash attention and a q8_0 KV cache already reached 21.00 tok/s (+27%), and Vulkan with those settings added about another 22%. Match a comparison to the flags that were actually measured. A backend bake-off that leaves one side on stock settings will reprint this gap.

2. **Pick the backend per model, and split prompt time from decode time.** Ian's later posts on the same hardware:
   - GLM-5.3-Flash, one box, 4K: Vulkan decode 18.10 tok/s, stock ROCm 11.73. Prompt reading went the other way: Vulkan 177.9, stock ROCm 229.0.
   - Prefill at pp512, llama.cpp b12670, median of 3: ROCm led 5 of 7 same-quant models (24 Nov 2026 correction, post 2125440456452452430).
   - Decode, llama-bench, 128 tokens, median of 3, first M5, b12670 (24 Nov, post 2125240678829494390): Vulkan faster on 6 of 8. He later corrected the Gemma 4 bar: that bar was Q4_K_M on ROCm (59.8 tok/s) against Q8_0 on Vulkan (47.9). The same-quant decode exception he named is Mellum, 101.9 against 98.9.
   - Box two, as of 25 Nov: ROCm only in that thread. Qwen3.8 Flash-Next IQ4_XS 25.7 tok/s was a 512-token prompt from empty context; at 8K depth, 23.7. Longer contexts untested there. GLM-5.3 Flash IQ2_XXS 16.1. Do not copy the first box's ranking onto strix2.
   - A 26 Nov evening post in the Inkling thread says both machines are on llama.cpp b12779 and that Vulkan is the default he is serving (Inkling 28.24 tok/s over HTTP at 128K, Flash-Next 29.76 at 8K). The inventory in this tree still says b12670. This session did not read the running binary.

3. **Keep one box for any model that fits on one box.** Ian, 25 Nov, llama.cpp b12670 RPC, ROCm, layers split evenly, median of 3: Qwen3.8 Flash-Next IQ4_XS 23.7 tok/s across the pair against 26.0 on one box. GLM-5.3 Flash IQ2_XXS 15.7 against 16.9. Both fit on one machine. The 26 Nov thread adds that one box on Vulkan (19.23 tok/s on that GLM row) beat his earlier two-box figure (~15.7), and that the two-box run was stock ROCm. A tuned two-box Vulkan run is still unmeasured. Pair serving stays for weights that do not fit in one machine's GTT. It is a capacity tool. Two one-box copies still finish more suite cells per hour.

4. **Speculative decoding at one slot, then read the output.** Other people's single-stream decode gains on this APU are larger than a backend swap, and they show up on models that already have a next-token head. See the GitHub section. Halogen on strix2 already runs an MTP drafter; that is a different engine and those tok/s do not transfer to llama.cpp. Any llama.cpp trial stays at one slot. Acceptance and a known answer have to be checked. A counter that goes up while the text turns to noise has already happened to other people on this model.

5. **Gate every HIP speed number with a correctness check.** Through August and early September 2026, gfx1151 HIP builds could post a normal-looking completion and still be numerically broken. Upstream's workaround landed before the tag in our inventory. The check is still cheap, and a speed table without it is how those threads got bad numbers into print. Vulkan built from the same commit is the control they used.

6. **Leave rocWMMA flash attention off.** On gfx1151 it is a measured prefill regression in llama.cpp's own issue tracker, and a second public table on an EVO-X2 shows the same shape. Decode barely moved. Guides that enable it are describing a different result than the measurements.

7. **Small batch-size trial, same binary, same session, both legs written down.** Other repos publish `-ub` tables. Those tables come with kernel command lines this lab does not use. The experiment on our binary is a paired change of the prefill batch only.

8. **Loom, later, on one model.** A 21 Nov 2026 r/LocalLLaMA post reports AMD Loom well ahead of llama.cpp ROCm and Vulkan on Inkling-2-Mini on a Strix Halo, with the author's own correctness gates. That page was a search excerpt. Loom is not installed here. It is a candidate after a local golden check, not a suite engine swap.

Halogen's recorded strix2 session (2026-11-25, engines.json, own checkpoint v2, image 0.20.7, GPU lock held) stays the Halogen baseline: decode code 92.4 / prose 56.1 tok/s, TTFT 0.18–0.19 s, prefill about 1,350 tok/s at 6.5K and 1,448 at 25.7K. Those are Halogen numbers. Package power during that session is not in this note. strix1's BIOS power mode was not changed. Old strix2 charts from before 25 Nov can be the previous cap.

## What the tree already records

Inventories `hosts/strix1.json` and `hosts/strix2.json`, both `checked_at` 2026-11-25T17:43Z:

- llama.cpp tag `b12670`, commit `239242322dc24e8c15a458b1beae5064e3358cf8`
- HIP binaries under `~/.local/src/llama.cpp/build/bin`
- Vulkan binaries under `~/.local/src/llama.cpp/build-vk/bin`
- hipconfig `7.2.53211-9999` at `/opt/rocm` on both
- kernel `7.2.15-4-omarchy`

The cmake flags of those two builds are not in the inventory. The GitHub release page for `b12670` is 24 Nov 2026, commit `2392423`. A 26 Nov post says the machines moved to `b12779` and that a rebuild bug had swapped ROCm 10.2 and 7.2.4. Which toolchain the running server was built against is a `BUILT_ROCM` fact on the host. It was not read this session.

`hosts/engines.json` at this commit: Strata is built and not loaded; no hipBLASLt tuning table for gfx1151 on ROCm 7.2.4 hipBLASLt 1.2.2, so its prompt GEMMs use plain hipBLAS. TensorFold and StrixFold are built against TheRock ROCm 10.2.0 and had not run a model on the GPU at that snapshot. Mirai S is removed. Halogen's numbers are the ones quoted above.

Presets stay one slot. Raising the slot count shares the clock between streams and, on other people's MTP runs, made the drafter slower.

## GitHub

Opened and read on 26 Nov 2026:

- [Discussion #20856](https://github.com/ggml-org/llama.cpp/discussions/20856). March 2026 "known-good" HIP recipe (`GGML_HIP_ROCWMMA_FATTN=ON`, `GGML_HIP_NO_VMM=ON`, and a public bind). The same author, 23 Jul 2026: they left HIP for mainline Vulkan/RADV. Their box is 96 GB unified in an LXC, not these machines. Their launch line binds a public address. Do not copy it. Their original `-np 16` is the opposite of this lab's one-slot rule. They also reported that a newer build regressed decode against the commit they pinned, which is a reason to record the commit next to any number.
- [Issue #24437](https://github.com/ggml-org/llama.cpp/issues/24437), closed stale. `GGML_HIP_ROCWMMA_FATTN=ON` plus flash attention on gfx1151: prefill down as much as 41% at pp8192 (Qwen3.6-35B-A3B Q8_0, llama.cpp 9586, ROCm 7.2.1). A later comment: about 51% at pp16384 on Qwen3.5-122B-A10B, tg128 unchanged. Decode is not the loser. The author says community guides recommend the flag as a speedup. A comment treats the regression as MoE and long context; small dense Llama-2-7B reports had gone the other way. Re-measure only as a paired build on the current commit if Ian asks. Do not flip the lab build on in the meantime.
- [Issue #27506](https://github.com/ggml-org/llama.cpp/issues/27506), closed 5 Oct 2026. HIP perplexity explodes starting at llama.cpp `b10040` (21 Aug 2026): Llama-3.2-3B Q4_0 went from PPL 7.72 to about 3000. Short context (`-c 512`) stayed normal; from `-c 2048` it did not. A second gfx1151 machine reproduced it on other models and quants. rocWMMA did not avoid it. `GGML_HIP_NO_VMM=ON` did not avoid it. Vulkan on the same files was clean. The change they bisected turns the HIP device's `integrated` flag back on, which opens a host-buffer path. Forcing it false restored PPL. Another comment: corruption tracked `n_ubatch < n_batch` while that path was on, and a greedy canary stayed clean for forty minutes on a backend whose perplexity was already thousands. Upstream reverted the integrated-flag change on 8 Sep 2026 ([#28604](https://github.com/ggml-org/llama.cpp/pull/28604), reverting [#24233](https://github.com/ggml-org/llama.cpp/pull/24233)). The closing comment says the workaround is in the code and a scheduler redesign had no consensus. `b12670` and `b12779` are both after that revert. That is a date comparison. It is not a perplexity run on our binary.
- [Discussion #27950](https://github.com/ggml-org/llama.cpp/discussions/27950), opened in full. drluoto, Strix Halo, ROCm 7.1, Qwen3.8-Flash-Next UD-IQ4_XS, greedy, their fork: file rewrite at 8K context 16.8 tok/s with no speculation, 47.1 with GPU TOP_K plus native MTP plus ngram-mod. New code at 8K was 31.7. At 24K the same stack was about 28.6 and 25.4. They warn that an earlier MTP port posted a healthy rate while emitting multilingual noise past about 1K prompt tokens. A Windows follow-up in the same thread says MTP without the checkpoint mechanism in PR 28118 dropped them from 21.4 to 5.1 tok/s. A Vulkan follow-up with an experimental FP4 quant reported 46.9 tok/s at 24K on a fork, and the same binary swung 25–36 tok/s on an identical row across two days. Same-session A/B, both legs, or the delta is noise. Their extra-slot tip (`-np 3` so each chat keeps a warm cache) is a serving idea for interactive TTFT. It fights a one-cell benchmark. Recurrent layers on this model need checkpoints to roll back; they say a slot saved to disk still re-prefills from zero.

Search excerpts, pages not opened in full. Treat the figures as leads:

- [#27856](https://github.com/ggml-org/llama.cpp/issues/27856) and [#27466](https://github.com/ggml-org/llama.cpp/pull/27466). Qwen3.8-Flash-Next on HIP/gfx1151 fell from about 19–21 tok/s to about 5.5–6.1 once context passed ~1K, because TOP_K/ARGSORT dropped to the CPU past 1024 columns when CUB was absent. Radix TOP_K for long rows merged 31 Aug 2026 (`f8dbcd6`). A hipCUB alternative exists and defaults off unless cmake is given `GGML_CUDA_USE_CUB=ON`. Our recorded tag is newer than that merge. A depth sweep on the HIP binary we actually run will show whether the cliff is gone. Rebuilding only to chase this fix is premature until that sweep says the cliff is still there.
- [#27021](https://github.com/ggml-org/llama.cpp/issues/27021). The same missing kernel aborted an RPC worker once the row was past 1024 columns, which blocked long-context DeepSeek on a dual gfx1151 setup. The author's later comment says the upstream radix fix cleared their matrix. Relevant to the two-box path. Still their binary.
- [#27579](https://github.com/ggml-org/llama.cpp/issues/27579). On ROCm 7.2.4, someone else's gfx1151 HIP build corrupted Llama-3.1-8B and Qwen3.8-27B while Vulkan on the same weights and flags was clean. One MoE they tried was unaffected. They tie it to the same integrated-flag window as #27506. Dense models are the ones to put on the correctness gate.
- [nabe2030/hip-vs-vulkan-evo-x2](https://github.com/nabe2030/hip-vs-vulkan-evo-x2). EVO-X2, ROCm 7.2.2, llama.cpp b8966. Their summary pattern is HIP ahead on long prefill and Vulkan ahead on long generation. Their rocWMMA appendix, Qwen 3.5-35B-A3B Q4_K_M: pp16384 425 with rocWMMA on, 1092 with it off; tg128 61.7 against 61.9. Their BIOS memory split is theirs.
- [halo-box/strix-llama.cpp](https://github.com/halo-box/strix-llama.cpp). Community fork. README: batched HIP inference on gfx1151 can return wrong output (perplexity about 88 against about 9.4). Their release table is someone else's Strix Halo and their fork. One slot avoids the batched path they describe. Their flags stay on their fork until measured here.
- [bkpaine1/halo-llamacpp](https://github.com/bkpaine1/halo-llamacpp). Sets rocWMMA on and `ROCBLAS_USE_HIPBLASLT=1`, and calls hipBLASLt the largest win, on ROCm 7.2.4. That conflicts with #24437 and with this tree's Strata note that gfx1151 has no hipBLASLt tuning table in ROCm 7.2.4's hipBLASLt 1.2.2. Do not set the variable expecting their result.
- [Lychee-Technology/llama-cpp-for-strix-halo](https://github.com/Lychee-Technology/llama-cpp-for-strix-halo). Recommends rocWMMA off, which agrees with #24437, and `GGML_HIP_UMA=ON`. That cmake flag is a different switch from `GGML_CUDA_ENABLE_UNIFIED_MEMORY`. Leave the environment variable unset. Ian's 26 Nov thread: with the variable set, Inkling-2-Mini on ROCm 10.2 aborted. The kernel already exposes 120 GiB through `ttm.pages_limit`.
- [LucRoot/Strix-Halo-Linux-Llama_cpp-ROCm](https://github.com/LucRoot/Strix-Halo-Linux-Llama_cpp-ROCm). Build recipe enables rocWMMA and shows about 96 GiB visible to the GPU. Different memory map. The rocWMMA flag loses to #24437.
- A 26 Nov search of open llama.cpp pull requests listed [#32224](https://github.com/ggml-org/llama.cpp/pull/32224) (HIP few-row MMQ with WMMA for RDNA 3.5) as recently updated. The page was not opened. It is a watch item, not a build instruction.

GitHub MCP was not connected. These pages came from web search and page fetch.

## Reddit and X

Reddit hits are search excerpts, not full threads.

- r/LocalLLaMA, 21 Nov 2026, Inkling-2-Mini on a Strix Halo 8060S, Debian 13, 128 GB. Their table: llama.cpp ROCm decode 23.8, Vulkan 20.8, AMD Loom 44.8; prefill near 1K tokens 356 / 289 / 1427. They say single-stream llama.cpp at one slot with their KV flag nearly doubled ROCm short-prompt prefill against four slots. Their correctness claim (token goldens, a tool loop) was not re-run here. A 13 Nov Loom post says kernels for 51 models beat llama.cpp Vulkan and ROCm on Strix Halo. Same caution.
- Older LocalLLaMA threads that advertise a sudden prefill jump of 50–100% describe a bug being fixed, and comments there already said ROCm tended to win prefill and lose decode. They are not a current recipe.
- French MTP notes from May 2026, excerpt only: at full context an empty-context ROCm lead shrank, and MTP had to be retested at the slot count used in production. Dense 27B was much slower than a MoE because every parameter stays active. Other people's numbers.

X, read this session, Ian's own posts:

- [2126035822918930830](https://x.com/itrimble/status/2126035822918930830) and the replies under it (26 Nov 2026). Inkling and GLM figures in the first section. The settings split is the part to keep.
- [2125240678829494390](https://x.com/itrimble/status/2125240678829494390) (24 Nov) and his correction [2125440456452452430](https://x.com/itrimble/status/2125440456452452430). Decode chart, then the quant correction and the prefill direction.
- [2125606954840293789](https://x.com/itrimble/status/2125606954840293789) (25 Nov). One box faster than the pair for two models that fit.
- [2125965908321697815](https://x.com/itrimble/status/2125965908321697815) (26 Nov). Box two's 25.7 tok/s was empty-context decode after a 512-token prompt; 23.7 at 8K; longer contexts untested. ROCm 7.2.4, b12670, `-ngl 99`, 120 GiB GPU limit.

Other X posts in the same search advertise IOMMU command lines, public binds, a 96 GB carve-out, NPU stacks, and image-pipeline swaps. Those stay out of this lab. YanissAmz's published +54.4% is a DeepSeek drafter duel on their serving stack (15.57 to 24.04 tok/s). It is a different experiment from Ian's Vulkan post, and the matching percentage is a coincidence.

## Leave these alone

- Kernel command line. IOMMU stays as it is. No `amd_iommu=off`. No framebuffer change. UMA is already 1024 MiB.
- `GGML_CUDA_ENABLE_UNIFIED_MEMORY`. Unset. His ROCm 10.2 run with it set aborted.
- `GGML_HIP_ROCWMMA_FATTN=ON` as a default.
- `ROCBLAS_USE_HIPBLASLT=1` copied from a blog. This tree already records that the gfx1151 hipBLASLt table is missing on the system ROCm Strata uses.
- A public bind. Model servers and the web server stay on 127.0.0.1. The RPC worker stays on the Thunderbolt address, and only after the existing firewall checks.
- More than one slot on a suite server.
- Two-box RPC for a model that fits on one GPU.
- ComfyUI, HaloDiffuse, NPU, and ROCmFPX weight conversion. Out of scope for this pass. ComfyUI stays the pinned build.
- Rebuilding llama.cpp until the depth sweep and a perplexity (or known-answer) check say the current binary is the thing that is slow.

## What this session did not do

No SSH, no probe, no load, no llama-bench, no perplexity, no cmake cache read. The running tag may already be `b12779`; the files in this worktree still say `b12670`. strix2's BIOS power mode is Performance as of 25 Nov; strix1 was not changed; idle watts do not confirm either cap. Reddit threads and several GitHub repos were excerpts. The four llama.cpp pages listed as opened were fetched in full.
