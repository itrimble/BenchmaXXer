# C++ Voxel Storm: Dig to Shelter

## Candidate task

Build a C++20 seeded voxel terrain viewer with first-person navigation, removable blocks, chunk streaming, and a storm that rolls in during a short shelter-building challenge. Provide save/reload and a headless terrain test.

Deliver playable or runnable source, build and launch instructions, and a verification report. Use the supplied fixture and pinned toolchain when present. Work only in the candidate workspace. Report blocked checks and preserve the output at the run deadline.

## Acceptance checks

Verify chunk boundaries, deterministic terrain hashes, neighbor mesh updates and persistence. Run a fixed walk with an edit at a chunk border.

## Evaluation and capture

Capture the storm reveal and the border edit, plus p95 frame time, memory and worst chunk stall.

Score correctness of the checks (60), reliability and repeatability (20), clarity of the playable result (10), and evidence completeness (10). Evaluate subjective preference separately.

## Project reference

yolkSouls and gameengine informs the task. Use only material supplied in the run fixture.
