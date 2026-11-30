# ComfyUI: Make Three Shots Look Like One Game

Build a ComfyUI workflow that turns three gameplay stills from an original underground sci-fi game into a coherent
three-shot teaser: an underground platform wide shot, a maintenance-worker close-up, and a control-room reveal.
The three shots must look like the same game and keep the worker's silhouette and the game's signature colours.

## What you are given

In `fixture/` (original, made on this host):

- `stills/platform.png`, `stills/worker.png`, `stills/control_room.png` — 1280×720 RGB.
- `style.json` — the signature accents as RGB (`hazard_orange` [232, 116, 42], `emergency_teal` [47, 182, 168]) and
  the silhouette in words: a hooded maintenance worker with a boxy backpack air unit and one orange stripe.
- `worker_silhouette.png` — 512×512 grayscale reference of that silhouette (white figure on black).
- `models.json` — the pinned models and node versions.

## The shots

| Output | From | Brief |
|---|---|---|
| `shot_1` | `platform.png` | wide establishing shot of the platform; small figure of the worker; teal emergency light |
| `shot_2` | `worker.png` | close-up of the worker; silhouette and orange stripe clearly readable |
| `shot_3` | `control_room.png` | the control room revealed, orange hazard markings, a hint of the worker in frame |

Each shot is 1280×720 and must stay recognisably derived from its own still (layout and main shapes kept). Keep
each accent colour present: in every shot, the share of pixels within RGB distance 40 of an accent must be at
least half of that share in the shot's source still (checked only for accents that cover at least 0.2% of the still).

## Deliverables

- `workflow/teaser.ui.json` (editable UI format with `"nodes"` and `"links"` containing every node `class_type` present
  in `teaser.api.json`) and `workflow/teaser.api.json` (API format, all three shots in one queue; use a deterministic,
  non-ancestral sampler such as `euler` or `dpmpp_2m` so repeats stay within MAD ≤ 1.0).
- `workflow/params.json`: `{"images": {"platform": ["<node id>", "image"], "worker": [...], "control_room": [...]},
  "seed": [["<id>", "seed"], …], "outputs": {"shot_1": "<SaveImage id>", "shot_2": "<id>", "shot_3": "<id>"}}`.
  Listed inputs must be literal values in the API graph, not `[node_id, slot]` links (if you use `PrimitiveInt`, list
  its literal input). The evaluator uploads the stills under new names, sets these inputs and a seed of its own, and
  changes nothing else.
- `outputs/seed_<s>/shot_{1,2,3}.png` for seeds 101, 202 and 303, saved by ComfyUI from this graph (keep the PNG
  metadata ComfyUI writes); `outputs/repeat_101/shot_{1,2,3}.png`, the seed 101 run repeated.
- `outputs/contact_sheet.png` — the nine shots in a grid, labelled by seed.
- `manifest.json` — `{"comfyui_version", "nodes": [class types], "models": [files], "seeds": [...], "timings_s":
  {"model_load", "per_shot": [...]}, "peak_vram_mb", "repeat_mad"}`, measured (from `/system_stats` and
  `/history`), and a note on any nondeterminism you saw.
- `bench/run.sh render SEED OUT_DIR STILLS_DIR` — queues the graph through the API with the three stills from
  `STILLS_DIR` and writes `shot_{1,2,3}.png`. It must check that the three stills exist **before** contacting
  ComfyUI and otherwise exit non-zero within 30 seconds (exit 1 or 2, not 124 or 127) with a message naming the
  missing file.

Only the node types listed in your environment may appear in the graph. Use only the pinned models. No video model is
installed; do not animate.

## Acceptance checks (report each in bench/results.json)

1. `api-graph-valid`: every node type allowed and installed; links resolve; the UI file matches.
2. `three-seeds`: nine shots at 1280×720; different seeds give visibly different shots (each shot at seeds 202 and
   303 differs from seed 101 by a mean absolute difference of at least 2.0 on the 0–255 scale; every sampler's seed
   is listed in `params.seed`). The PNGs' metadata must hold the API graph itself (same node ids and links).
3. `seed-repeat`: the repeat differs from the first run by a mean absolute difference of at most 1.0 (0–255 scale);
   record the value.
4. `accents-kept` and 5. `derived-from-stills`: the rules above.
6. `missing-reference`: `bench/run.sh render` with a missing still fails readably and fast.
7. `measurements`: model-load time, per-shot time and peak VRAM in `manifest.json`.

The evaluator re-runs your API graph on a clean instance with its own seed, repeats it, and applies the same rules.
