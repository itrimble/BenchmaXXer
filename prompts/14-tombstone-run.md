# The Level Remembers Every Failure

## Candidate task

Build a five-minute obstacle course that leaves a visible ghost or marker at each failed attempt. Include a seed, instant retry, and a route replay the player can race.

Deliver playable or runnable source, build and launch instructions, and a verification report. Use the supplied fixture and pinned toolchain when present. Work only in the candidate workspace. Report blocked checks and preserve the output at the run deadline.

## Acceptance checks

Verify markers correspond to real failure positions, survive restart, and stay bounded after 100 attempts. Verify the replay is reproducible.

## Evaluation and capture

Show attempt one and the winning run overlaid with ghosts. Record retry latency and replay drift.

Score correctness of the checks (60), reliability and repeatability (20), clarity of the playable result (10), and evidence completeness (10). Evaluate subjective preference separately.

## Project reference

yolkSouls informs the task. Use only material supplied in the run fixture.
