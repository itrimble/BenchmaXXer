# Inkling 2 Mini decode ceilings on one Strix Halo box (strix1), 29 Nov 2026

## Hardware (measured on strix1 today, in the strix-vllm 0.1.0 container, 4 GiB buffers)

- GPU read (fp16 sum): 242.1 GB/s median of 5 x 10. Copy (read + write): 209.3 GB/s.
- Decode reads weights, so 242 GB/s is the bandwidth used below.

## Model (tensor sizes from the checkpoint headers)

- 24 layers, hidden 2304, 128 routed experts (intermediate 1152), top-8, no shared expert.
- Looped core: layers 6-17 run 3 passes (`loop_config.num_passes = 3`), so a token makes 6 + 12 x 3 + 6 = 48 layer visits.
- Experts: 15.67 GB (NVFP4 + MXFP8 in layers 20-23): 0.653 GB per layer, 40.8 MB per visit at 8/128.
- Attention: 1.50 GB bf16 (62.5 MB per layer); decode reads libstrix's int4-g32 copies (`STRIX_INKLING2_W4=1`): ~17.6 MB a visit.
- Head: `model.llm.unembed.weight` bf16 [201024, 2304] = 0.93 GB, read in full every target step (int4 copy: ~0.26 GB with `STRIX_INKLING2_W4_HEAD=1`).
- DSpark draft (`mtp.safetensors`): 0.64 GB bf16 (4 dense layers + Markov head), plus the shared head for its base logits (int8 copy in 0.1.0: ~0.47 GB). One draft forward drafts all k tokens.

## Bytes per target step at short context (c1)

| Component | No spec | Note |
|---|---:|---|
| Experts, 48 visits x 40.8 MB | 1.96 GB | verify of k+1 rows reads the union of routed experts |
| Attention, int4 copies, 48 visits | 0.84 GB | |
| Head (bf16) | 0.93 GB | 0.26 GB as int4 |
| Norms, routers, loop gates | ~0.05 GB | |
| **Total** | **3.78 GB** | **3.11 GB with the int4 head** |

Ceilings at 242 GB/s:

| Mode | GB per emitted token | c1 ceiling |
|---|---:|---:|
| No spec, bf16 head (upstream measured 46.9 = 73 % of this) | 3.78 | 64 tok/s |
| No spec, int4 head | 3.11 | 78 tok/s |
| DSpark k=2, upstream's measured step (~38 ms, 2.18 tokens a step) | - | 57 tok/s measured |

Speculation: tok/s = accepted tokens per step / step time. With independent routing, k+1 rows would touch
128 x (1 - (120/128)^(k+1)) experts per visit (k=2: 22.5, k=3: 29.1, k=7: 52), but upstream's measured k=2 step implies
about 14, so consecutive tokens share experts. Reaching 100 tok/s at c1 needs (tokens per step) / (step ms) >= 0.1,
e.g. 3.0 tokens in a 30 ms step. That needs both a cheaper step (int4 head, cheaper draft) and higher acceptance (code
drafts better than prose). Above-physics check: the experts alone cap a plain step at 242 / 1.96 = 123 tok/s.

Two boxes: two replicas double aggregate throughput but not one stream's speed; expert parallelism over USB4 would
need 48 network round trips a token, which no engine here implements.

## Refined with measurements (29 Nov, 10:55)

k3 + pruned draft, bytes per step: NVFP4 experts 1.576 GB x 2.45 = 3.86; MXFP8 experts 0.263 x 2.45 = 0.64;
attention (int4) ~0.84; target head (int8 copy) 0.47; draft layers (int8) 0.32 + pruned head 0.15 + Markov fold 0.05.
Total 6.33 GB = 26.2 ms at 242 GB/s. Code panel accepts 2.81 tokens per step, so:

| | ms per step | code tok/s |
|---|---:|---:|
| measured now | 38.9 | 71.7 |
| every kernel at 100 % of 242 GB/s, zero overhead | 26.2 | 107 |
| kernels at 90 %, 2 ms overhead | 31.1 | 90 |
| needed for 100 | 28.1 | 100 |

100 tok/s on this code panel needs 93 % of measured read bandwidth in every kernel and almost no scheduling gap.
Lossless levers left: expert GEMV 78 % -> ~90 % of bandwidth (~3 ms, kernel work), ~3 ms between graphs, small kernels.
