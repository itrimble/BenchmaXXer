# Subtitles That Survive the Arcade

## Candidate task

Build an offline caption workflow for a supplied noisy gameplay clip, with speakers, timing, a review screen and editable SRT export. Use the supplied public or cleared audio.

Deliver playable or runnable source, build and launch instructions, and a verification report. Use the supplied fixture and pinned toolchain when present. Work only in the candidate workspace. Report blocked checks and preserve the output at the run deadline.

## Acceptance checks

Compare against an evaluator transcript for word error rate, names and cue timing. Verify edits survive reload and are exported.

## Evaluation and capture

Play the original, then reveal both caption tracks. Save SRT, timing errors and audio processing time.

Score correctness of the checks (60), reliability and repeatability (20), clarity of the playable result (10), and evidence completeness (10). Evaluate subjective preference separately.

## Project reference

Kokoro-TTS-Local and bosgame informs the task. Use only material supplied in the run fixture.
