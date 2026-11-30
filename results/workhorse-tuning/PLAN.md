# Workhorse tuning: Halogen (strix2) and StrixFold (strix1 + strix2)

Method: sybil-solutions inference-optimisation skill (read 2026-11-25 from GitHub HEAD; MIT). Ceiling first, one change
per run, a control on both sides of each candidate, every attempt in `ledger.jsonl` (failures too), gates before a win.

## Targets and constraints (from the task)

- Metrics: single-user decode (code and prose separately), cold prefill at 2K/8K/32K, warm-turn TTFT (agent turns),
  startup; plus agent quality: tool-call reliability over 20 scripted turns, coding pass@1 on 10 functions,
  thinking-token cost per turn, long-context needles.
- Quality changes allowed: lossless (BITWISE flags) by default; NUMERIC flags only as labelled trades, gated on
  needles + the quality suite instead of byte equality.
- Memory: 128 GB unified per box; nothing else may run on the GPU while measuring; lab GPU lock owner
  `workhorse-tuning`, held only while measuring.
- No sudo. Host changes (BIOS power mode, iommu=pt, memlock) are Ian's, applied one at a time; each is measured
  separately (coordinator, 2026-11-25 ~20:15).

## Machine inventory (2026-11-25)

| | strix1 | strix2 |
|---|---|---|
| Board / BIOS | AXB35-02, 3.11 | AXB35-02, 3.11 |
| Kernel | 7.2.15-4-omarchy | 7.2.15-4-omarchy |
| GTT | ttm.pages_limit=31457280 (120 GiB) | same |
| IOMMU | translated (29 groups DMA-FQ) | translated (29 groups DMA-FQ) |
| memlock hard limit | 8 MiB | 8 MiB |
| Sustained PPT under GPU load | ~110-115 W (runner's llama.cpp, 20:00) | **~55 W** (halogen session 19:37-19:55, p50 55.0 W, p90 55.1, bursts to 86) |
| Platform profile in sysfs | none (amd-pmf bound, no platform-profile class) | none |
| USB4 link to the other box | one cable, thunderbolt0, Gen 2, MTU 1500 | same |

The 55 W on strix2 is the BIOS Power Mode Select; nothing exposes it to software without root. Reported to the
coordinator at ~20:05; Ian is changing it. All Halogen numbers before that change are at 55 W.

## Experiment log

(timestamped entries appended as runs finish; the ledger has the raw lines)
