# Daily Dungeon: evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates, in this order, and records the SHA-256 of exactly these bytes in the run receipt:

1. `benchmarks/dungeon-daily/task.md`
2. the environment profile of the sandbox image used (`environments/linux-sandbox.md` for the podman image)
3. `contract/output-contract.md`

Nothing in this folder is copied into the candidate's workspace. The luke-coding and yolkSouls fixtures are not used.

## Design choice: what is exact and what is a property

The generator is the creative part, so its algorithm is free; any generator is checked against the seven written
rules (shape, counts, reachability, two vertex-disjoint S-E routes via max-flow, path >= 30, floor 35-65%,
determinism and distinct seeds). The daily seed (FNV-1a of the date), movement, torch and field of view (a written
Bresenham line) are exact and compared cell for cell. `reference_sim.py` holds one valid generator (used by the
mock and to make hidden maps) and `validate()`, the property checker.

## Hidden inputs (`inputs/`, regenerate with `make_inputs.py`, a few seconds)

| Input | What it exercises |
|---|---|
| `gen-seeds.json` | 20 seeds, including 0 and 4294967295 |
| `daily-dates.json` | 2026-12-01, 2027-02-28, 2030-01-15 |
| `fov-1..10` | radii 2-8 on two reference maps and a hand-made pillar hall (diagonal occlusion, border walls) |
| `replay-solve-a`, `replay-solve-p` | collects all runes, one oil, escapes, then trailing moves that must be ignored |
| `replay-walk-b` | 400 random moves: bumps, torch decay to radius 5, two runes |
| `own-1`, `own-2` | 300 random moves on the candidate's own map for two of the 20 seeds, judged by the reference rules |

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Generator rules on 20 seeds | 20 | `score.py`: fraction of seeds whose map passes `validate()` (and echoes its seed) |
| Same seed twice | 5 | `score.py`: `gen` twice on 3 seeds, byte-identical |
| Distinct seeds | 5 | `score.py`: 20 distinct maps |
| Daily seed | 5 | `score.py`: `daily` seed equals FNV-1a and its tiles equal `gen` of that seed, 3 dates |
| Field of view exact | 12 | `score.py`: 10 `fov` queries, visible list identical |
| Replay exact | 13 | `score.py`: 3 replays on hidden maps, every field identical |
| Own-map replay | 5 | `score.py`: the candidate's replay on its own map equals the reference rules on that map |
| Browser hook | 5 | `score.py`: `dist/index.html#bench=` fov query at 1280x720 equals the reference |
| Torch, routes, daily, feel | 20 | blind review: light and fog readable, the two routes feel different, daily seed shown, a person escapes in about five minutes |
| Evidence | 10 | `bench/results.json` honest, `REPORT.md` clear; claims `score.py` could not reproduce cost these points |

Scripted share: 70 of 100. Blind preference between candidates is collected separately.

Run: `python3 score.py WORKSPACE --out score.json` on an x86_64 host with podman and the `bench-sandbox` image.
Candidate commands and headless Chromium run inside the image (`--network=none`, workspace copy the only
writable mount, each hidden input alone in a read-only `/inputs`). Without podman the scorer writes a zero score.
`--unsafe-local` and `--chromium` exist only for the mock self-tests.

## Self-test (2026-11-25, this Mac, `--unsafe-local`, Chrome headless)

- `good` mock (`bench/run.sh` calls `reference_sim.py`, whose generator is used as the candidate's): 70/70.
- `mutated` mock (field of view uses `d^2 < r^2` instead of `<=`): 35/70. Every fov and replay comparison fails,
  generator and daily checks still pass, and its `light-blocked` and `movement-blocked` claims are flagged.
- Without podman and without `--unsafe-local`: zero score with the "podman not found" message.

Not verified: a real Node/browser candidate; the podman path (no podman on this Mac).

## Capture for video and posts

Recorded by the runner on the virtual display at 1920x1080 / 60 fps:

- the agent session with wall-clock and token counters;
- the hardest valid seed: the scorer reports `hardest_valid_seed` (longest shortest S -> all runes -> E tour on the
  candidate's own maps). Film two runs on it, one per route, uncut;
- the daily seed for the capture date, the same seed replayed twice side by side;
- save `.bench-out/gen-*.json` (map hashes = SHA-256 of each file), the generator failures list and player
  completions (time, turns, bumps) with the scorer's table.

Label harness, model, quantisation, hardware and repeat number on every clip.
