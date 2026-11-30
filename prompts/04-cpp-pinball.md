# C++ Pinball: Last Ball

## Candidate task

Build a C++20 pinball table with CMake, a fixed-step simulation, two flippers, bumpers, a ramp, three balls, and a visible combo. Use original geometry and recordable controls.

Deliver playable or runnable source, build and launch instructions, and a verification report. Use the supplied fixture and pinned toolchain when present. Work only in the candidate workspace. Report blocked checks and preserve the output at the run deadline.

## Acceptance checks

Verify a ball cannot tunnel through the table boundary at the fixture maximum speed, multiball scores once per collision event, and a seed plus replay produces the same score.

## Evaluation and capture

Capture a tight save, combo and a full replay. Record score divergence and physics step time.

Score correctness of the checks (60), reliability and repeatability (20), clarity of the playable result (10), and evidence completeness (10). Evaluate subjective preference separately.

## Project reference

qix-swift and gameengine informs the task. Use only material supplied in the run fixture.
