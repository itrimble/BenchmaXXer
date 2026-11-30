# ComfyUI: Make Three Shots Look Like One Game

## Candidate task

Create a ComfyUI workflow that turns three supplied original gameplay stills from The Last Shift into a coherent teaser: an underground platform wide shot, a maintenance-worker close-up, and a control-room reveal. Preserve the fixture's character silhouette and signature color accents across all three shots. Use fixture-pinned weights and nodes. If the fixture supplies a video model, animate one still into a short shot and label the animation track separately.

Deliver editable ComfyUI workflow JSON and API-format prompt JSON, input and output files, a node and model manifest, and instructions for running the graph from a clean configured instance.

## Acceptance checks

Queue the graph via the local API for three fixed seeds, validate file counts and dimensions, and repeat a selected seed with the same environment. Compare consistency within the pinned backend and document any nondeterminism. Test that a missing reference image produces a readable failure. Record model-load time, per-shot generation time, and peak device memory.

## Evaluation and capture

Score preservation of supplied visual cues (35), shot brief requirements (25), reproducibility and workflow usability (30), and evidence (10). Reveal the three shots as a teaser before showing the inputs and workflow. Save a contact sheet and the accepted workflow.
