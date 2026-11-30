# Catch the Bug With a Replay

## Candidate task

Build a local replay and triage tool for the supplied original game fixture. Find a reported collision or state regression, record a minimal replay, fix the game in its workspace, and show the replay passes.

Deliver playable or runnable source, build and launch instructions, and a verification report. Use the supplied fixture and pinned toolchain when present. Work only in the candidate workspace. Report blocked checks and preserve the output at the run deadline.

## Acceptance checks

Confirm the replay reproduces the original failure, passes after the repair, distinguishes tool errors, and leaves two passing control replays intact.

## Evaluation and capture

Film the broken and fixed replay in sync. Preserve failing/passing traces, test logs and the diff.

Score correctness of the checks (60), reliability and repeatability (20), clarity of the playable result (10), and evidence completeness (10). Evaluate subjective preference separately.

## Project reference

gamevalidator and gameengine informs the task. Use only material supplied in the run fixture.
