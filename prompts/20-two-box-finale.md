# Two Strix Boxes vs. One: Deliver the Episode

## Candidate task

Build a local batch runner for supplied gameplay captures and a fixed workload of captions, posters and short transcodes. Support single-worker and two-worker modes with retries and stable artifact IDs. Use only configured, authorized workers.

Deliver playable or runnable source, build and launch instructions, and a verification report. Use the supplied fixture and pinned toolchain when present. Work only in the candidate workspace. Report blocked checks and preserve the output at the run deadline.

## Acceptance checks

Run the same jobs from the same starting inputs in both modes; simulate one worker interruption and verify recovery without duplicate outputs. Compare artifact validity and makespan.

## Evaluation and capture

Film the queue draining live. Save per-job traces, valid output counts, wall time and measured energy if available.

Score correctness of the checks (60), reliability and repeatability (20), clarity of the playable result (10), and evidence completeness (10). Evaluate subjective preference separately.

## Project reference

bosgame and aimodels-site informs the task. Use only material supplied in the run fixture.
