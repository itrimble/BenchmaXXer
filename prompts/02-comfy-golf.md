# Comfy Golf: The Island Green

## Candidate task

Extend the supplied Comfy Golf snapshot with a playable par-three island green, a dry and windy preset, a visible caddie recommendation, and a replay camera. Keep three-click and TrueSwing, existing course selection, and existing scorecards working. Add a fixed tee shot fixture with known carry and a water-hazard drop.

Deliver playable or runnable source, build and launch instructions, and a verification report. Use the supplied fixture and pinned toolchain when present. Work only in the candidate workspace. Report blocked checks and preserve the output at the run deadline.

## Acceptance checks

Replay the same input with and without a crosswind; verify discrete shot count, one penalty stroke for the water drop, finish the hole, switch swing modes, and run the existing build, typecheck and test suite.

## Evaluation and capture

Capture both swings, shot tracer, wet miss and legal recovery, replay and scorecard. Record strokes, carry, lateral drift and p95 frame time.

Score correctness of the checks (60), reliability and repeatability (20), clarity of the playable result (10), and evidence completeness (10). Evaluate subjective preference separately.

## Project reference

Comfy Golf at golfprompt/minimax informs the task. Use only material supplied in the run fixture.
