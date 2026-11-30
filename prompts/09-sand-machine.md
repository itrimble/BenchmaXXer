# Sand Machine: Build a Working Factory

## Candidate task

Build a browser falling-material machine with sand, water, walls, a pump and a filter. The player must deliver only sand into a target bin using simple tools. Include deterministic reset, pause and single step.

Deliver playable or runnable source, build and launch instructions, and a verification report. Use the supplied fixture and pinned toolchain when present. Work only in the candidate workspace. Report blocked checks and preserve the output at the run deadline.

## Acceptance checks

Run three fixed constructions, including a leaky wall and a mixed feed. Verify material accounting and identical replay output.

## Evaluation and capture

Film the first machine that actually works, plus a failure in slow motion. Record throughput, contamination and p95 frame time.

Score correctness of the checks (60), reliability and repeatability (20), clarity of the playable result (10), and evidence completeness (10). Evaluate subjective preference separately.

## Project reference

hermesai/benchmarks/luke-coding informs the task. Use only material supplied in the run fixture.
