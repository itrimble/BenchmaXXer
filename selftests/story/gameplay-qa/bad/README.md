# Vault Runner 0.9.3

A tiny side-view platformer used as a QA fixture. Grab the key, open the vault door, reach the exit.

- `game/sim.py`: the whole game rules, integer pixels, one step per tick (deterministic).
- `game/levels/vault.txt`: the level. `#` wall, `D` door (solid until you touch it holding the key), `k` key,
  `E` exit, `P` start.
- `game/headless.py`: runs a replay without a display (interface below).
- `game/play.py`: terminal viewer, live or replaying a file.
- `replays/`: two control replays that pass on 0.9.2 and 0.9.3.

## Replay format

`{"level": "vault", "inputs": [[COUNT, KEYS], ...], "expect": {"complete": true, "has_key": true}}`

Each `[COUNT, KEYS]` holds the key string for COUNT ticks. KEYS uses `L` left, `R` right, `J` jump, `D` dash, in
any combination, `""` for none. `expect` is optional and is checked against the final state.

## Headless interface

`python3 game/headless.py REPLAY.json TRACE.jsonl` writes one state per line, tick 0 first:
`{"complete": false, "dash": 0, "door_open": false, "facing": 1, "has_key": false, "on_ground": true, "t": 0,
"vx": 0, "vy": 0, "x": 34, "y": 66}` and prints the final state. Exit 2 if the replay cannot be run.

The player box is 12 x 14 px with its top-left corner at (x, y); tiles are 16 px.
