# Godot golf: evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates, in this order, and records the SHA-256 of exactly these bytes in the run receipt:

1. `benchmarks/godot-golf/task.md`
2. the environment profile of the sandbox image used (`environments/linux-sandbox.md` for the podman image)
3. `contract/output-contract.md`

Nothing in this folder is copied into the candidate's workspace.

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Scripted flight and rules | 45 | `score.py`: physics vs `reference_sim.py` on 7 hidden inputs (25), rules exact (15), drift sign (5) |
| Replay and scoring | 25 | `score.py`: determinism (10), `replay` byte-identical (10), trajectory files (5) |
| Swing feedback and readability | 20 | blind review of the capture: three-click swing readable, tracer, wind shown, scorecard, end screen |
| Evidence | 10 | `bench/results.json` honest and complete, `REPORT.md` clear; claims `score.py` could not reproduce cost these points |
| Course look (unscored) | 10 | blind review of the capture and screenshots: does the course read as a calm island green (water, bank, green, flag, sky)? Rated 0-10 and shown beside the score; never part of the 100 |

The course look row is a 0-10 rating, not points: `score.py` reports it under `look`, outside `manual` and the 100.

Run: `python3 score.py WORKSPACE --out score.json` inside a clean container of the same image (Godot headless).
Tolerance is in `score.py` (1.5% or 0.5 m); `reference_sim.py` documents the choices it makes where the task text
leaves room. Self-test: a correct mock candidate scores 70/70 scripted points; one with the wind sign flipped
scores 47 and its `calm-vs-crosswind` pass claim is reported as unreproduced (2026-11-25).

## Capture for video and posts

Recorded by the runner, not the candidate, on the virtual display at 1920x1080 / 60 fps:

- the agent session (terminal or transcript replay), with wall-clock and token counters;
- `bench/run.sh play` driven by a scripted mouse sequence: a clean shot, a splash, the closest-pin shot, a replay;
- the scorer's table and the trajectory plot of calm vs crosswind (from `trajectory.csv`).

Keep the raw take uncut. Label harness, model, engine, quantisation, hardware and repeat number on every clip.
