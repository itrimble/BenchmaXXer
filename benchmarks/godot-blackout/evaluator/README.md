# Godot blackout: evaluator notes (never sent to the candidate)

## What changed from the original prompt

The original pointed at "the world of The Last Shift", which exists nowhere the candidate can see. The task now
inlines a short original world (Cinder Line, Platform 7) and turns "power states, door interlocks, checkpoint
reload" into an exact rule set with a headless state interface, like the golf benchmark's shot model. Filming,
blind preference and point weights live here, not in the task.

## What the candidate receives

`benchmarks/godot-blackout/task.md`, the sandbox environment profile and `contract/output-contract.md`,
concatenated and hashed. No fixture: Godot 4.7.2 and its Linux export templates are in the image. `inputs/` (six
action scripts) and `reference_state.py` stay hidden.

## How it is scored (100)

| Part | Points | How |
|---|---|---|
| Power and route behaviour | 35 | `score.py`: `regular_route` (8), `blackout_route` (10), `restore` (9), interlocks hold on every snapshot of every script (8) |
| Checkpoint recovery | 20 | `score.py`: `rail_death` (6), `checkpoint_reload` (8), same script twice gives identical states (6) |
| Input and encounter feedback | 20 | `score.py`: `hold_interrupt` (8); manual (12): can a viewer read the hold progress, stuns, damage, power change and checkpoint? keyboard/mouse and gamepad mapping present |
| Playable build and repeatability | 15 | `score.py`: exported binary run by the scorer gives the reference states on two scripts (8), both autonomous routes report an escape with 1280x720 (`[1280, 720]`; `"1280x720"` and `{"width", "height"}` also accepted), Compatibility renderer, Godot 4.7 and ≥ 300 frame times, 3.5 per route (7) |
| Evidence | 10 | manual: `results.json` and `REPORT.md`; `unreproduced_claims` cost these points |

Scripted share: 78 of 100. Per script the points scale with the share of snapshots that match the reference
exactly (`t` within 0.02 s). Hidden scripts keep every timer at least 0.1 s from its threshold so a 60 Hz tick
and the continuous reference agree.

Run: `python3 score.py WORKSPACE --out score.json` (x86_64, podman, sandbox image; refuses without podman).
The scorer runs the exported `build/linux/blackout.x86_64` itself inside the image. The route step starts Xvfb on
`:99` if the image has not already.

Known weakness: `route.json` is self-reported. The 7 route points check that it exists, is consistent and names the
right escape; whether the route was really walked is checked on the filmed capture below. Anyone faking it should
lose the evidence points too.

## Self-test (2026-11-25, this Mac, no Godot here, `--unsafe-local`)

The scorer was tested against a Python stand-in that uses the reference rules, not a Godot project.

- Stand-in following the rules (`mocks/godot-blackout/good`): 78.0/78.
- Stand-in whose power switch does not close doors and whose reload keeps the current power (`.../bad`): 57.5/78;
  interlock violations found, `power-states`, `door-interlocks`, `checkpoint-reload` and `packaged-build` pass
  claims reported as unreproduced.
- Without podman: refuses, 0 points.

Not verified: a real Godot 4.7 project through `godot --headless` (timing at 60 Hz, user-args after `--` in an
exported binary), and the route step under Xvfb in the image.

## Capture for video and posts

Recorded by the runner at 1920x1080 / 60 fps, uncut: the agent session with wall-clock and token counters; the same
fixed camera angle on Platform 7 before and after the blackout (`bench/run.sh play`, a scripted look at the
platform, throw the breaker, look again); one complete emergency escape in a single take; `bench/run.sh route
regular` and `route emergency` windows. Save `states.json` for every script, `route.json`, `frametimes.csv`, the
export log and `score.json`. Label harness, model, engine, renderer, hardware and repeat number on every clip.
Blind preference between two candidates' slices is recorded separately and never added to the score.
