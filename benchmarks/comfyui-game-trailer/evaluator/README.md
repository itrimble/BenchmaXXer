# ComfyUI game teaser: evaluator notes (never sent to the candidate)

## What the candidate receives

- Prompt bytes: `benchmarks/comfyui-game-trailer/task.md` + `environments/comfyui-host.md` +
  `contract/output-contract.md` (record the SHA-256).
- Workspace: `fixture/` from `make_fixtures.py --fixture-out` (three stills, `style.json`, silhouette, `models.json`).
- A GPU host with ComfyUI 0.46.3 on 127.0.0.1:8188 and the pinned models (see `environments/comfyui-host.md`).

## What changed from the original prompt and why

The original asked for "supplied original gameplay stills from The Last Shift" and "fixture-pinned weights", none
of which existed, and allowed an optional video track. Now: the stills are generated on the host by
`make_fixtures.py` from fixed original prompts and seeds; the signature accents are numbers (`style.json`); the
silhouette is a drawn reference; the models are pinned in the environment profile; there is no video model, so
animation is out of scope (see `last-train-below-trailer` for the video case). The teaser reveal, contact sheet and
blind review moved here.

## Before the first run

Same host preparation as `comfyui-damage-states/evaluator/README.md` (pinned install, verify `pinned.py` settings,
separate scoring instance). Then
`python3 make_fixtures.py --comfy http://127.0.0.1:8188 --fixture-out FIX --hidden-out HID --models-dir M`, and
**look at the stills**: each must show its scene, and the accents must actually appear (the scorer only checks an
accent where it covers at least 0.2% of the still). Regenerate with a new recorded seed if a still is unusable.
There is no hidden image set here; the hidden part is the scorer's own seed (4242) and the re-upload under new names.

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Preservation of visual cues | 35 | accent retention on the 9 delivered shots (6) and on the scorer's re-run (6); silhouette and cross-shot consistency by blind review (23) |
| Shot briefs | 25 | 12 shots at 1280×720 (4); each seed-101 shot's 64×36 thumbnail is nearest its own still (3); wide/close-up/reveal briefs met, by blind review (18) |
| Reproducibility and usability | 30 | API graph allowed and UI file matches (4); seeds change the shots (3); delivered repeat MAD ≤ 1.0 (4); delivered PNGs carry ComfyUI's prompt with the delivered topology (3); scorer's run with only `params.json` inputs set succeeds (6); scorer's repeat ≤ 1.0 (5); `render` with missing stills fails readably within 45 s in the sandbox (5) |
| Evidence | 10 | `manifest.json` fields (3); measurements plausible and explained, contact sheet honest (7, manual); each unreproduced claim costs 2 |

Scripted: 52. Run on the GPU host:
`python3 score.py WS --fixture FIX --comfy http://127.0.0.1:<scoring port> --out score.json`. Without `--comfy`
the 17 host points score 0. Candidate code runs only for the missing-reference check (podman sandbox, fail
closed). The host part queues the candidate's graph as data after the allowlist and pinned-model checks in
`tools/evalkit/comfy.py`, on a scoring instance whose input folder holds only the uploaded stills.

**Calibration still needed on a real host:** the accent rule (RGB distance 40, keep ≥ 50% of the still's share)
and the "nearest still" layout proxy were tuned on nothing real. Before the first scored run, run a reasonable
img2img reference graph at denoise 0.4, 0.6 and 0.8 and check that the rules pass for plausible teasers and fail
for a text-to-image graph that ignores the stills; adjust `ACCENT_KEEP` and record the change.

## Teaser review (blind)

Show the three shots as a teaser (1.5 s each, cut, no music) before showing the stills and the workflow. Ask:
is it the same game in all three shots, is the worker recognisable, which shot is weakest. Then show inputs, the
contact sheet and the accepted workflow. Keep the preference separate from the score.

## Self-test (2026-11-25, macOS, no GPU, `--unsafe-local`, fake ComfyUI)

`mocks/comfyui-game-trailer/build_mocks.py` runs `make_fixtures.py` against the fake server, renders both mocks
through their own graphs, and the scorer re-runs them on a second fake instance.

| Mock | Scripted (of 52) | Notes |
|---|---|---|
| `good` (img2img per still, shared seed) | **52** | |
| `mutated` (scales to 1024×576; runner contacts ComfyUI before checking files) | **26** | sizes 0, missing-reference 0, host part 0 (wrong size); `three-seeds` and `missing-reference` pass claims flagged |

**Not verified:** everything against a real ComfyUI 0.46.3 and Qwen-Image 2.1 (node names, CLIPLoader type, sampler
settings, embedded PNG metadata, real repeat noise), the accent and layout thresholds on real images, the podman path.

## Capture for video and posts

Teaser first, then inputs, the contact sheet, the workflow graph in the editor, and model-load time, per-shot time
and peak VRAM.
