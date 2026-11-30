# ComfyUI: The Same World Before and After the Flood

Build one reusable ComfyUI image-editing workflow that shows a game environment in three states: untouched,
flooded, and restored-but-damaged. It must work on any source image and mask set without editing the graph,
and it must leave everything outside the edit masks alone.

## What you are given

In `fixture/` (all original, made on this host):

- `sources/station.png` — an underground metro station; `sources/greenhouse.png` — a hydroponics lab. 1024×768 RGB.
- `masks/<env>_flood.png` and `masks/<env>_restore.png` — 1024×768 grayscale; white (255) = may change, black = keep.
- `models.json` — the pinned models and node versions.

## The states

- **baseline**: the source, unchanged (mean absolute difference ≤ 0.5 on the 0–255 scale).
- **flooded**: knee-to-waist-deep murky water inside the flood mask, with reflections and floating debris; outside
  the flood mask, unchanged.
- **restored**: water gone, damage left: a tide line, silt, stained or peeling surfaces inside the flood mask, and
  repair work (fresh panels, temporary lights, tape) inside the restore mask; outside both masks, unchanged.

"Unchanged" is measured on RGB, ignoring a 4-pixel band around each mask edge: mean absolute difference ≤ 1.5 and
at least 99.5% of pixels within 24 levels on every channel. A VAE round trip alone usually breaks this; composite
the original back outside the mask. Inside the masks the change must be visible: flooded must differ from the
source by a mean of at least 10 inside the flood mask, and restored must differ from flooded by at least 6 inside the
restore mask.

## Deliverables

- `workflow/damage.ui.json` — the editable workflow (ComfyUI UI format with `"nodes"` and `"links"` containing every
  node `class_type` present in `damage.api.json`, opens in the ComfyUI editor).
- `workflow/damage.api.json` — the same graph in API format, producing all three states in one queue. Use a
  deterministic, non-ancestral sampler (e.g. `euler`, `dpmpp_2m`) so same-seed repeats stay within MAD ≤ 1.0.
- `workflow/params.json` — where to plug values in, so a new environment needs no graph edits:
  `{"source": ["<node id>", "image"], "flood_mask": ["<id>", "image"], "restore_mask": ["<id>", "image"],
  "seed": [["<id>", "seed"], …], "strength": [["<id>", "denoise"], …], "default_strength": 0.8,
  "outputs": {"baseline": "<SaveImage id>", "flooded": "<id>", "restored": "<id>"}}`. Every listed input must be a
  literal value in the API graph, not a `[node_id, slot]` link (if you wire a `PrimitiveInt` into `KSampler.seed`, list
  the `PrimitiveInt`'s literal input). The evaluator uploads its own images and sets these inputs; nothing else.
- `outputs/<env>/{baseline,flooded,restored}.png` for `station` and `greenhouse` with seed 1234 and your default
  strength, saved by ComfyUI from this graph (keep the PNG metadata ComfyUI writes), at the source size. The graph
  in the PNGs' metadata must be `damage.api.json` itself (same node ids, class types and links): do not renumber or
  edit the graph after rendering.
- `outputs/station_repeat/flooded.png` — the station flooded again, same seed and strength.
- `outputs/<env>/diff_flooded.png`, `diff_restored.png` — pixel-difference overlays against the source.
- `outputs/contact_sheet.png` — both environments, three states side by side, labelled.
- `manifest.json` — `{"comfyui_version", "nodes": [class types], "models": [files], "seeds": [...],
  "strength": n, "timings_s": {"model_load", "per_run": [...]}, "peak_vram_mb", "repeat_mad"}`, measured, not
  estimated (use `/system_stats` and `/history`; say how you measured).
- `bench/run.sh render ENV_SOURCE FLOOD_MASK RESTORE_MASK SEED OUT_DIR` — queues the graph through the API and writes
  the three PNGs. It must check that the three input files exist **before** contacting ComfyUI and otherwise exit
  non-zero within 30 seconds (exit 1 or 2, not 124 or 127) with a message naming the missing file.

Only the node types listed in your environment may appear in the graph. Use only the pinned models.

## Acceptance checks (report each in bench/results.json)

1. `api-graph-valid`: every node type is allowed and installed; links resolve; the UI file matches.
2. `baseline-matches`, 3. `containment`, 4. `visible-change`: the rules above, for both environments.
5. `second-environment`: the greenhouse ran through the same graph with only `params.json` inputs changed.
6. `seed-repeat`: the repeat differs from the first run by a mean of at most 1.0; record the measured value.
7. `missing-input`: `bench/run.sh render` with a missing file fails readably and fast.
8. `measurements`: timings and peak VRAM in `manifest.json`.

The evaluator re-runs your API graph on a clean instance with a hidden third environment and masks, its own seed
and your default strength, and applies the same rules.
