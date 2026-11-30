# ink100: Inkling 2 Mini to 100 tok/s for coding (strix1), started 29 Nov 2026

Target (Ian, 29 Nov): Inkling 2 Mini output at 100 tok/s, coding quality and accuracy kept, one or two machines.
Metric used: single-request decode on the code panel (wt_bench: 3 code prompts x 3 reps, greedy, thinking off,
384 tokens; tok/s from server usage counts). Prose and aggregate (concurrent) are reported beside it, never instead.
Engine: libstrix / strix-vllm 0.1.0 (image id 1fc33c2a30f7, = ghcr `latest` as of 29 Nov), hand-started container
`ink100` on 127.0.0.1:18131, lab GPU lock held (owner ink100-tuning). Ceilings: THEORY.md.

## Log

| time | config | code mean (med) | prose mean (med) | tokens/step | ~ms/step | verdict |
|---|---|---:|---:|---:|---:|---|
| 09:02 | ctl: recipe 0.1.0, DSpark k=2 at bs1, bf16 KV, int4 attention | 63.2 (66.2) | 52.9 (52.4) | 2.13 | 36 | baseline; matches strix2 27 Nov (66.4 / 52.5) |
| 09:05 | w4head: + STRIX_INKLING2_W4_HEAD=1 | 63.9 (61.2) | 54.9 (55.1) | 2.13 | ~35 | reject: +1 % code, inside noise; lossy (greedy outputs change) |
| 09:11 | k3: 3 drafts at bs1 | 67.1 (68.8) | 52.3 (51.8) | 2.44 | 40.5 | **accept**: +6 % code vs both controls, prose -1 % |
| 09:16 | k1 | 56.1 (56.5) | 50.7 (50.6) | 1.70 | 31.6 | reject |
| 09:19 | k4 | 66.1 (69.0) | 46.2 (46.1) | 2.51 | 44 | reject: prose -13 % |
| 09:26 | k0: no speculative decoding | 47.9 | 47.9 | 1.00 | 20.9 | reference: plain step (profile: 19.4 ms in graphs) |
| 09:29 | k0w4: no spec + int4 head | 50.1 | 50.1 | 1.00 | 20.0 | +4.6 % plain step, but see k3w4 |
| 09:38 | k3async: k3 + --async-scheduling | 67.0 | 52.3 | 2.44 | 40.5 | reject: 0 % |
| 09:43 | k3w4: k3 + int4 head | 61.6 | 50.8 | 2.26 | | reject: acceptance falls (the draft was trained on the bf16 head), lossy |
| 09:49 | k3seq1: k3 + max-num-seqs 1 | 67.1 | 52.4 | 2.44 | | reject: 0 % |
| 10:11 | k3prune: k3 + draft vocabulary 32,939 rows (ink100 overlay) | 71.8 (73.7) | 54.2 | 2.39 | ~34.6 | **accept**: +7.0 % code vs both controls (67.1 / 67.1) |
| 10:17 | k3prune16: 16,586 rows | 72.1 (73.8) | 52.4 | 2.33 | | as good on code; 32K kept for coverage |
| 10:27 | k4prune | 71.1 | 48.6 | | | reject: code flat, prose -10 % |
| 10:33 | k5prune | 55.0 | 41.9 | code 2.93 | 53 | reject: 6-row verify leaves the int4 attention path (<= 5 rows) |
| 10:39 | k7prune | 46.3 | 36.1 | code 2.91 | 62.6 | reject |
| 10:43 | k2prune | 67.9 | 55.5 | code 2.36 | 34.7 | reject on code (-5 %), +2 % prose |

Code-only probe on k3prune (wt_bench's client, metrics deltas per request; four runs identical to 0.1 tok/s):
code0 77.5 tok/s, 3.02 tokens/step; code1 73.6, 2.90; code2 64.1, 2.50; **38.9 ms per step** (draft + verify +
scheduling). The earlier "~34.6 ms" double-counted time to first token; 33.8 ms in the profile is the verify graph.

Expert union, measured (eager runs with a routing-log overlay, `union.py`): consecutive tokens of one request share
experts. Union per layer visit over W consecutive tokens: 1: 8.0, 2: 12.7, 3: 16.5, 4: 19.7, 5: 22.6, 8: 29.7
(independent routing would be 8 / 15.5 / 22.5 / 29.1 / 35.3 / 51.6). Real k3 verify forwards: 19.58 experts per
visit = 2.45x one token, the same ratio as the expert kernel's time (2.48x), so the kernel holds ~188 GB/s at 4 rows
too and the extra bytes are inherent to the model, not wasted.

k3 controls 09:35-10:20: code mean 67.0-67.1 on all seven runs, the same greedy hashes every time.

Profiles (torch profiler, kernels inside HIP graphs are traced), per decode step:

| | no spec (19.4 ms) | k3 (33.8 ms) |
|---|---:|---:|
| NVFP4 expert GEMV (layers 0-19, 44 visits) | 8.4 ms (~188 GB/s) | 21.0 ms |
| MXFP8 expert GEMV (layers 20-23) | 1.2 ms | 3.3 ms |
| attention projections, int4 | 3.4 ms | 3.6 ms |
| target head, int8 copy | 2.1 ms | 2.1 ms |
| draft head, int8 copy / draft layers / Markov fold | - | 2.1 / 1.2 / ~1.8 ms |
| ~48 small kernels per layer visit (norms, routing, conv, rel attention) | ~4.1 ms | ~2 ms |

The expert kernel streams each routed expert once for all rows (`csrc/moe/nvfp4_moe_gemv.hip`), so verifying 4 rows
really reads ~2.5x the expert bytes (union of the rows' routing). That union, not the draft, is the cost of speculation.

Two boxes: Thunderbolt link RTT measured 0.092 min / 0.434 avg ms (200 pings). TP=2 needs 2 all-reduces per layer
visit, 96 per step: >= 9 ms at the minimum RTT, so a split model is slower per stream than one box. Two boxes only add
aggregate throughput (two replicas). Not pursued for c1.

Greedy note: k3prune changed one prose output (prose2) while k3prune16 did not; spec decoding verifies with the
target, so this is the M=1 vs M=k numerics divergence the skill's methodology describes, to be checked at the
divergence point before any lossless claim.

Controls ctl at 09:08, 09:13, 09:22: code mean 63.3 / 63.3 / 63.2 (noise well under 1 % on this panel).

Step cost grows ~4.4 ms per extra draft row; a k=1 step costs ~10 ms more than a plain step. Graphs: FULL decode
graphs for the target and the DSpark drafter are captured (start log), so this is not launch overhead.

Dead ends checked without a run:
- No newer image: ghcr `latest` is the 0.1.0 build. libstrix's later commits (FP8 draft head, int8 KV kernels) target
  the newer strix-vllm fork paths (`vllm.v1.worker.gpu.spec_decode.dspark`), not 0.1.0's Inkling speculator.
- Adaptive verification exists in this vLLM, but the Inkling speculator asserts it off.

## Quality and realistic conditions (10:52-11:14)

- Greedy divergence against no-spec (k0), first differing token per prompt: upstream recipe (ctl) and k3prune both
  diverge only at near-ties (k0's own top-1 minus top-2 margin 0.034-0.241 nats). Kernel numerics, same profile.
- wt_quality (tools 20 turns, code 10 tasks, greedy, thinking off): k0, ctl and k3prune all 19/20 tool choice,
  16/17 tool turns, 13/13 round trips, 10/10 code. Tools wall time 103.1 / 79.0 / 68.7 s.
- Temperature 1.0 (the checkpoint's default), code probe: ctl 52.6 mean (1.94 tokens/step, 36.9 ms);
  k3 (3 drafts, NOT pruned: that config's overlay mount was mangled by zsh's `:r` modifier, found 11:20) 57.1 mean (2.37 tokens/step, 41.5 ms): +8.5 %. Pruned rerun queued.
- 4 concurrent requests (drafts off at batch >= 2 in both recipes): 90.3 (ctl) / 90.5 (k3prune) tok/s total.

## STATUS 11:15

Best lossless config: DSpark 3 drafts at one request + draft vocabulary pruned to 32,939 rows.
Code 71.7 tok/s greedy (best prompt 77.5), 57.1 at temperature 1.0; prose 54.2. Upstream recipe: 63.2 / 52.6 / 52.9.
Ceiling for this code panel (THEORY.md): 107 at 100 % bandwidth and no overhead, ~90 realistic. Remaining
lossless levers are kernel work (expert GEMV efficiency 78 %, ~3 ms between graphs). Two boxes cannot speed one
stream (link RTT); they give a second replica for aggregate throughput.

## Target redefined by Ian (11:16): 100+ tok/s total output across parallel sessions, lossless, one or both boxes

agg.py: N concurrent code requests (8-prompt code panel, rotated), 384 tokens each, thinking off; total completion
tokens / wall clock from first start to last end (includes prefill and TTFT); median of 3 rounds. k3prune draft unless
noted; SCHED = drafts per batch size.

| config | 1 | 2 | 4 | 6 | 8 | 16 | note |
|---|---:|---:|---:|---:|---:|---:|---|
| k3prune, 4 seqs, recipe schedule (no drafts at >= 2) | 70.5 | 67.2 | 93.5 | | | | c2 < c1 |
| k3prune, 8 seqs | 70.6 | 67.2 | 93.5 | | 112.0 | | |
| + 2048 batched tokens | | | 93.5 | | 112.1 | | no change |
| sched1: 1 draft at 2-4 | | 81.1 | 95.4 | | 112.0 | | c2 +21 % |
| sched2: 2 drafts at 2, 1 at 3-4 | | 79.0 | 96.8 | | 112.0 | | |
| sched3: 1 draft at 2-8 | | 79.3 | 97.0 | | **136.3** | | c8 +22 % |
| k3prune, 16 seqs, no drafts above 1 | | | | | 112.2 | 161.4 | |
| t=1.0, sched1 | 57.8 | 73.8 | 93.3 | | 112.3 | | |
| t=1.0, upstream recipe (8 seqs) | 53.2 | 66.8 | 93.8 | | 112.4 | | |

Single request at t=1.0, code probe (pruned rerun with the mount fixed): k3prune 60.8 mean (2.36 tokens/step,
38.7 ms), k3 unpruned 56.7 (41.5 ms), upstream recipe 52.6.
| sched3b: 1 draft at 2-8 (repeat x2) | | 79.3 | 97.0 / 96.3 | 115.5 / 116.3 | 136.3 / 136.1 | | |
| sched4: 1 draft at 2-16, 16 seqs | | | 96.4 | 116.6 | 136.4 | **201.3** | **chosen** |
| t=1.0, sched3 | 57.9 | 73.6 | 93.1 | 109.4 | 130.6 | | |

## Deployed 12:20 and verified through the preset (12:24-12:34)

`libstrix-serve.sh` (guide, all five copies: Mac, strix1 x2, strix2 x2; sha256 fdfebd5a...; backups in
`~/.local/state/bench-backups/20261129-ink100/`) now starts the tuned config by default: 3 drafts at one request, 1 at
2-16, 16 sequences, pruned draft vocabulary (`libstrix-ink100/` beside the script, checked against SHA256SUMS).
`LIBSTRIX_RECIPE=1` starts the plain 0.1.0 recipe. On strix1 it uses the loaded image by id (no registry digest there).

`verify-preset.sh` through `libstrix-serve.sh start 18130` on strix1, served name libstrix-inkling2-mini:

| requests | 1 | 2 | 4 | 6 | 8 |
|---|---:|---:|---:|---:|---:|
| total tok/s, greedy | 70.6 | 78.8 | 96.4 | **116.1** | **136.6** |
| total tok/s, t=1.0 | 53.9 | 76.3 | 91.8 | | **132.1** |

Code probe one request: greedy 77.6 / 73.7 / 64.0 (3.02 / 2.90 / 2.50 tokens per step, 38.9 ms); t=1.0 61.0 / 59.8 /
53.3. Quality: tools 19/20 choice, 16/17 tool turns, 13/13 round trips, parse and schema 100 %; code 10/10.
Container stopped and GPU lock released afterwards; nothing left running on strix1.

## STATUS (final, 12:40)

Goal as Ian set it at 11:16 (100+ tok/s total output across parallel sessions, lossless): met on one box from 6
concurrent code requests (116 greedy, 109 at t=1.0) and at 8 (137 / 132); 16 reach 201. Not met at 4 (96 / 92).
A single stream is 72 tok/s greedy on code (from 63), 61 at t=1.0 (from 53); its ceiling is ~90 realistic, 107 ideal.
Not done: strix2 as a second replica (Halogen is loaded there), int8 KV (needs a newer image), the expert GEMV kernel
(78 % of bandwidth), the presets.tsv note (still describes the 0.1.0 recipe).

## Review follow-up (12:39-13:05): long contexts, concurrency quality, opt-in

The tuned mode is now **opt-in** (`LIBSTRIX_TUNED=1 libstrix-serve.sh start`): the preset's default is the plain
0.1.0 recipe again, so scored benchmark runs of `libstrix-inkling2-mini` are unchanged until Ian decides (all five
copies, sha256 88585fa1...). The recipe default was started and probed: 66.3 / 67.1 / 56.3 tok/s, no overlay loaded.

KV pool with 16 sequences: 449,469 tokens (3.43 full 131K requests); 8 x 33K fits, 16 x 32K would queue.

agg2.py, each stream with its own cold real-code context (no shared prefix), 384 output tokens, greedy:

| context per stream | streams | decode-phase total tok/s | per stream | wall total incl. cold prefill | flags |
|---|---:|---:|---:|---:|---|
| ~18K tokens | 6 | 99.2 | 10.5 | 34.3 | none, 6 running at once |
| ~16K | 8 | 115.6 | 9.0 | 38.8 | none, 8 running |
| ~35K | 6 | 84.7 | 7.7 | 23.0 | none |
| ~33K | 8 | 100.8 | 5.1 | 21.8 | none |

Decode-phase = output tokens after the first / (last end - last first token). Cold prefill of 6-8 x 16-35K tokens
dominates wall time; in a session the context is mostly a prefix-cache hit after the first turn.

Concurrency quality (tuned, 8 streams at once, greedy, vs no-spec single runs): first divergence at tokens 31-71
(single requests: 52-202), reference margin 0.085-0.438 nats. Under a 4-stream background load: tools 19/20, 16/17,
13/13, parse and schema 100 %; code 9/10, the miss a 4,096-token runaway (finish=length). Control on the plain
recipe (no drafts when batched) running at 13:06 to separate batching numerics from drafting.

Control (13:06-13:29), 8 streams at once and quality under a 4-stream load:

| | first divergence vs k0 (tokens) | logit shift at it (ref margin + cand margin) | tools under load | code under load |
|---|---|---|---|---|
| recipe (no drafts when batched) | 11-272 | 0.06-0.49 nats | 19/20, 16/17, 13/13 | 9/10 (task 7 runaway to 4,096) |
| tuned (1 draft when batched) | 31-72 | 0.21-1.07 nats | 19/20, 16/17, 13/13 | 9/10 (same runaway), then 10/10 |

The code miss is batching/load, not drafting (the recipe has it too). Batched drafting moves logits more than batched
plain decoding; the likely cause is the verify's larger row counts taking different kernel paths (int4 attention only
at <= 5 rows), but that is not proven. If Ian wants the most conservative mode: drafts at one request only
(`[[1, 1, 3], [2, 64, 0]]`, 16 seqs) still gave 112 tok/s at 8 streams and 161 at 16 (table above).

## FINAL (13:30)

Ian's target (100+ tok/s total output across parallel coding sessions, lossless): met on strix1 alone with
`LIBSTRIX_TUNED=1`: 116 at 6 sessions, 137 at 8, 201 at 16 (short prompts); 99 / 116 at 6 / 8 sessions with ~17K
contexts, 85 / 101 with ~34K (decode phase); 132 at 8 at temperature 1.0. Below 100 at 2 (79) and 4 (96) sessions.
All with thinking off. Nothing left running; the GPU lock is free; the preset default is the unchanged recipe.

## 29 Nov evening: re-tune on code output, both boxes (16:11-18:09)

The morning panel measured mostly reasoning text (`enable_thinking` is ignored; `reasoning_effort` defaults to 0.9).
New probe `codeprobe.py`: chat-template prompt with thinking already closed, reply opened with a code fence, 8 code
prompts, 512 tokens; totals over N concurrent streams. Halogen on strix2 paused with Ian's approval; each box ran its
own control (current tuned) first and last. Single-request controls: 81.4-81.8 all evening.

| config (strix1 / strix2) | 1 req | 2 | 4 | 6 | 8 | 12 | 16 | note |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| upstream recipe (4 seqs) | 71.2 | 67.2 | 91.2 | 83.1 | 91.7 | | | strix2 |
| k3, 1 draft at 2-16 (morning settings) | 81.6-81.7 | 86.7 | 98.5-101.2 | 118.4-120.1 | 139.2-142.8 | 180.1-181.8 | 219.8-220.1 | controls |
| k2 | 74.0 | | 102.0 | | 142.1 | | | |
| k4 | 84.5 | | 101.9-102.3 | | 142.3-142.5 | | | both boxes |
| k5 | 77.6 | | 102.1 | | 142.4 | | | ms/step 52.5 |
| k3, no drafts at 2+ | 81.8 | | 91.2 | | 108.7 | | | |
| k3, 2 drafts at 2-4 | 81.6-81.7 | 88.6 | 109.7-112.8 | 119.3 | 140.3-142.1 | | | both boxes |
| k4, 2 drafts at 2-4 | 84.5-84.6 | 88.5-89.1 | 113.1-113.3 | 120.8-120.9 | 138.4-142.3 | | | both boxes |
| k4, 2 drafts at 2-8 | 84.5 | 89.6 | 112.7-113.1 | 137.8 | 163.4-163.7 | 183.8 | 219.8 | both boxes |
| **k4, 2 drafts at 2-16 (chosen)** | 84.5-84.6 | 89.4 | 112.7-113.0 | 138.7 | 163.6-163.9 | 206.6-207.3 | 245.4-246.8 | strix2 x2 |

Failures and surprises: one start refused and one quality run killed by strix-vllm's memory guard on strix1
(MemAvailable < 9 GiB with a 2.6 GB `mutagen-agent` and the desktop browser); temperature-1.0 runs are one fixed-seed
sample (vLLM seed=0); `pgrep -f` over ssh matched its own `bash -c`. Quality and divergence of the chosen config: see
the tuning record. Deployed to `libstrix-serve.sh` (all five copies) at 18:09; deployed-preset check at 8, 16 and
8 x 33K contexts on strix1 afterwards (results in the record).
