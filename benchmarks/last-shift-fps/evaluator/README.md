# The Last Shift: evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates `benchmarks/last-shift-fps/task.md`, `environments/linux-sandbox.md` and
`contract/output-contract.md`, and records the SHA-256 of exactly those bytes. Empty workspace: no starter, no
sketch fixture, no seeded repair branch. The original prompt's "seeded repair branch" and "starter sketch" are
replaced by three regression scenarios that are part of the core spec (blackout lost on reload, sight through
frosted glass, a reloaded door trapping the player). Nothing in this folder is copied into the workspace.

## Why it is shaped this way

The original prompt asked for a full campaign. That cannot be scored exactly in one shot, so the task now has a
**core tier** with every number and rule inline (grid, walkability, generator constraints, an event-driven state
machine for power, doors, water, drones, the tank choice, saves and migration) and a **stretch tier** (the
playable game) judged by people. Three.js is not available offline; the task says so.

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Build and own tests | 4 | `score.py`: `bench/run.sh build` (2), `bench/run.sh test` (2) |
| District generator | 14 | `score.py` on seeds 1–20 plus 5 hidden seeds: constraints and walkability by `core_ref.py` (6), candidate's `walkable` flag (2), signature recomputed (2), byte-identical reruns of 3 seeds (2), ≥24 of 25 distinct (1), `bench/seeds.json` matches (1) |
| Walkability checker | 6 | 12 hidden grids incl. 3 invalid (exit 2, no output) |
| Simulation | 18 | 6 hidden scripts on 2 hidden levels: 12 × mean fraction of steps where every field matches (plus final state and save files as one extra step); 3 regression scripts all-or-nothing, 2 each |
| Save migration | 8 | 8 hidden cases: v1 same rev, v1 remapped, v1 on a closed door, v1 drowned (moved to S), v2 normalise, future version (exit 3), missing field and unknown rev (exit 2) |
| **Scripted subtotal** | **50** | |
| Playable game (stretch) | 40 | blind review of the capture: launch and finish the campaign (10), input and combat feedback (5), blackout, drones and spatial audio (8), train and flood (5), three routes, choice and clue (5), boss and deadline (4), legibility and adaptive music (3) |
| Evidence | 10 | `bench/results.json` honest and complete, `REPORT.md` clear; every claim in `unreproduced_claims` costs 2 |

A build where `bench/run.sh play` does not launch, or the campaign cannot be finished, is ineligible for the ranked
showcase but keeps its scripted points. Report blind preference separately from the score.

Run on an x86_64 host with the sandbox image:
`python3 score.py WORKSPACE --out score.json [--image localhost/bench-sandbox:2026-11-25]`.
Every candidate command runs via `tools/evalkit/sandbox.py`: podman, `--network=none`, the workspace copy is the only
writable mount, each hidden input is copied alone into a read-only `/inputs`, outputs land in `.bench-out/` inside
the copy and are read without following symlinks. Without podman or the image the scorer refuses and reports 0.
`--unsafe-local` runs candidate code directly and is only for the mock self-tests below.

Regenerate hidden inputs with `python3 build_inputs.py` (writes `inputs/`). `core_ref.py` is the arbiter.

## Self-test (2026-11-25, macOS host, `--unsafe-local`, Python 3.15.2, Node 26.13.1)

| Mock | Scripted | Notes |
|---|---|---|
| `mocks/last-shift-fps/good` (Node, written from task.md alone, not ported from `core_ref.py`) | **50 / 50** | every step of every script matched the reference |
| `mocks/last-shift-fps/mutated` (reload resets lights to normal; frosted glass see-through) | **45.71 / 50** | both regressions 0; `sim-choice-persistence`, `regression-blackout-reload`, `regression-glass-sight` pass claims reported as unreproduced |
| good mock without `--unsafe-local` on a Mac with no podman | 0 | fail-closed message, exit 2 |

Not verified: the podman path itself (no podman on the authoring Mac), and Node 26 in the real sandbox image.
The two independent implementations agreeing is evidence the spec is unambiguous for these inputs, not proof.

## Capture for video and posts

Recorded by the runner on the virtual display (1920x1080, 60 fps): cold launch; an uninterrupted no-HUD run; a
blackout before/after; a headphones sound test in the stairwell; train miss and retry; both water states; both
tank outcomes after reload; boss retry; the three regression scenarios replayed in-game; a save migration; the
least-readable seed from `bench/seeds.json`. Record frame-time percentiles on the fixed route without capture
overhead in a separate pass. Label harness, model, quantisation, hardware and repeat on every clip.
