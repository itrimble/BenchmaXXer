# ComfyUI: The Same World Before and After the Flood

## Candidate task

Build a reusable ComfyUI image-editing workflow for an original underground station and a second supplied game environment. For each source, export an untouched baseline, a flooded version and a restored-but-damaged version. Use supplied masks to preserve architectural outlines and signage outside edit regions. Use the same graph for both environments and expose seed and edit strength. Keep the model and node versions pinned to the run fixture.

Deliver editable graph JSON, API-format prompt JSON, both original sources, masks, six outputs, a comparison contact sheet, and rerun instructions.

## Acceptance checks

Validate that the baseline matches the input, every output matches the required dimensions, and a second environment can be queued without editing graph topology. Measure changes outside the allowed edit mask and check the visible flood and restoration cues. Repeat one seed and record divergence, elapsed time, and peak device memory.

## Evaluation and capture

Score change containment (35), readable state changes (30), batch reuse and reproducibility (25), and evidence (10). Film a synchronized before/flooded/restored wipe and reveal the mask afterward. Save pixel-difference overlays and the failed outputs alongside the best take.
