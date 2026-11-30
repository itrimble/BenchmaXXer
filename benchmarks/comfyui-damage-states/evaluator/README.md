# ComfyUI damage states: evaluator notes (never sent to the candidate)

## What the candidate receives

- Prompt bytes: `benchmarks/comfyui-damage-states/task.md` + `environments/comfyui-host.md` +
  `contract/output-contract.md` (record the SHA-256).
- Workspace: `fixture/` as written by `make_fixtures.py --fixture-out` (two sources, four masks, `models.json`).
  The hidden third environment (`foundry`) stays in the evaluator's `--hidden-out` folder.
- A GPU host with ComfyUI 0.46.3 on 127.0.0.1:8188 and the pinned models. This is **not** the podman sandbox;
  it is a separate environment profile. One-shot: yes, provided the host exists and the fixtures were generated.

## Before the first run (host operator, once per host and model set)

**Measured 28 Nov (strix2, `~/bench-data/artifacts/qwen-image-timing-20261128/`), one 1024×1024 image, 20 steps, cold:**
GGUF Q4_K_M + int8 convrot encoder 148 s with ComfyUI's defaults, 132 s with Comfy Kitchen attention; bf16 model +
bf16 encoder (`Comfy-Org/Qwen-Image-2.1@aacf31a6`, in `hosts/media-pins.tsv`) 116 s and 98 s (4.4 s/step, peak 34 GiB).
Same scene per seed. `runner/comfyhost.py` now starts this tree with Comfy Kitchen attention. The pins switched to
bf16 with the fixture rebuild of 28 Nov (seeds picked by Ian from reviewed renders; mocks rebuilt, scores unchanged).

1. Install ComfyUI 0.46.3 and the three bf16 model files in
   `environments/comfyui-host.md`; record the commit and SHA-256s (`make_fixtures.py --models-dir`).
2. Verify the text-to-image settings in `tools/evalkit/pinned.py` (CLIPLoader `type`, shift, steps, cfg, sampler)
   with one test render. They come from the Qwen-Image template and are **unverified for Qwen-Image 2.1**;
   `pinned.preflight()` refuses to queue when a node type or a CLIPLoader option is missing.
3. `python3 make_fixtures.py --comfy http://127.0.0.1:8188 --fixture-out FIX --hidden-out HID --models-dir M`.
   Look at the three sources before using them: the prompts ask for clean, readable architecture and signage, and a
   bad generation should be regenerated with a new fixed seed (record it), not scored. Cite
   `HID/fixture_hashes.json` in the run receipt.
4. Start a second ComfyUI 0.46.3 process for scoring: its own empty `--input-directory` and
   `--output-directory`, models read-only, listening on 127.0.0.1 only. Wipe both folders between candidates.

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Change containment | 35 | `score.py`: baseline equals source (5), delivered flooded/restored outside the masks (15), the same on the hidden third environment re-run by the scorer (15) |
| Readable state changes | 30 | scripted floor: inside-mask change ≥ 10 / ≥ 6 (8); blind review of the before/flooded/restored wipe: water reads as water, restoration reads as repair with lasting damage, signage and outlines intact (22) |
| Batch reuse and reproducibility | 25 | API graph allowed, links resolve, UI file matches (4); hidden environment runs with only `params.json` inputs set (8); scorer's own repeat ≤ 1.0 MAD (5); delivered repeat ≤ 1.0 (4); `render` with missing files fails readably within 45 s in the sandbox (4) |
| Evidence | 10 | `manifest.json` fields present (3); measurements plausible and explained, diff overlays and contact sheet honest (7, manual); each unreproduced claim costs 2 |

Delivered containment and visible-change points are halved if the delivered PNGs lack ComfyUI's embedded prompt or
its topology differs from `damage.api.json` (provenance). Thresholds live at the top of `score.py`:
4-pixel edge band, MAD ≤ 1.5 and ≤ 0.5% of pixels off by > 24 outside masks, MAD ≤ 0.5 for baseline, ≤ 1.0 for
repeats. **Calibrate MAD_REPEAT on the real host**: GPU nondeterminism at a fixed seed is usually 0 for
ComfyUI's default deterministic settings but is not guaranteed; run the reference graph 5 times and set the
threshold above the observed spread before the first scored run.

Run on the GPU host:
`python3 score.py WS --fixture FIX --hidden HID --comfy http://127.0.0.1:<scoring port> --out score.json`.
Without `--comfy` the 28 host points score 0 and the report says so. Candidate code runs only for the
missing-input check, through `tools/evalkit/sandbox.py` (podman, no network, fail closed). The host part does not
run candidate code: the scorer queues the candidate's graph (data) after rejecting any node outside
`comfy.ALLOWED` or any model outside the pinned list, so no candidate-controlled node can read the evaluator's
files or reach the network; the scoring instance's input folder holds only the uploaded hidden images.

## Self-test (2026-11-25, macOS, no GPU, `--unsafe-local`, fake ComfyUI from `tools/evalkit/fake_comfy.py`)

`mocks/comfyui-damage-states/build_mocks.py` starts a fake ComfyUI, runs `make_fixtures.py` against it (fake
"generated" images), builds both mocks by queueing their graphs, and the scorer then re-runs them on a second fake
instance.

| Mock | Scripted (of 71) | Notes |
|---|---|---|
| `good` (inpaint per mask, composite the original back) | **71** | host containment and repeat exact |
| `mutated` (no composite; runner contacts ComfyUI before checking files) | **40** | outside-mask MAD 1.71 (flooded) and 5.07 (restored): containment 0 delivered, 3/15 host; missing-input 0; `containment` and `missing-input` pass claims flagged |

Also checked: the validator rejects a `LoadImageFromPath` node, an unpinned model file and a dangling link.
**Not verified:** anything on a real ComfyUI (node names and inputs for 0.46.3, Qwen-Image 2.1 settings, real VAE
drift size, real repeat noise), the PNG metadata layout of 0.46.3's SaveImage, and the podman path.

## Capture for video and posts

Film a synchronized before/flooded/restored wipe per environment, then reveal the mask; show the hidden-environment
re-run; save the pixel-difference overlays and failed outputs next to the best take. Record model-load time,
per-run time and peak VRAM from `/system_stats`.
