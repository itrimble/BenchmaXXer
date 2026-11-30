# Sand Machine: Build a Working Factory

Build an original browser falling-material machine from an empty workspace: sand, water, walls, filters and pumps
on a grid, where the player uses simple tools to deliver only sand into a bin. Include deterministic reset, pause
and single step, and show throughput, contamination and frame time. Plain HTML/CSS/JavaScript; assume no npm
packages. Original art and sound only.

The rules below are the specification. They are exact: a correct build matches the hidden reference cell for cell.

## Cells

`.` empty, `#` wall, `s` sand, `w` water, `f` filter, `P` pump, `B` bin, `X` drain. Row 0 is the top. Anything
outside the grid behaves as `#`. A construction is
`{"grid": [rows], "feeders": [...], "actions": [...], "ticks": N, "snapshots": [ticks]}` (`feeders`, `actions` and
`snapshots` may be missing: treat each as `[]`; ignore keys you do not know, such as `name`).

A feeder `{"x", "y", "material": "sand"|"water"|"mix", "every": k, "count": n}` emits into its own cell. An action
`{"t", "tool": "wall"|"filter"|"pump"|"sand"|"water"|"erase", "x", "y"}` happens at the start of tick t.

## One tick (ticks count from 1)

1. Actions for this tick, in list order. Placing needs an empty cell. Erase empties any cell except `.`, `B`, `X`
   (erasing an outer border `#` is allowed; erasing an empty `.` cell is ignored and counted).
   Anything else (occupied cell, empty cell on erase, bin, drain, unknown tool, outside the grid) is ignored and counted.
2. Feeders, in list order: if `(t - 1) % every == 0`, fewer than `count` emitted, and the cell is empty, emit.
   `mix` emits sand, water, sand, water... counting only successful emissions.
3. Particles. Let `d = +1` on odd ticks, `-1` on even ticks. Scan rows from the bottom up; within a row scan left to
   right when `d = +1`, right to left when `d = -1`. A particle that already moved this tick is skipped. Try the
   targets in order and take the first allowed one:
   - sand: down `(x, y+1)`, then `(x+d, y+1)`, then `(x-d, y+1)`. Allowed: empty, water (even if that water already moved
     this tick; they swap and the water is marked moved), bin or drain (the sand is absorbed and counted).
   - water has its own direction `e` (+1 when created, reset to +1 whenever a cell is cleared/emitted/placed). Targets:
     down, `(x+e, y+1)`, `(x-e, y+1)`, `(x+e, y)`, `(x-e, y)`. Allowed: empty, bin, drain. If down is a filter, the down
     target becomes `(x, y+2)` (passing through one filter cell). If the water ends up at either `(x - e, y + 1)` or
     `(x - e, y)`, `e` flips. Water keeps `e` when it is swapped, pumped or not moving.
4. Pumps, in reading order (top row first, left to right): if the cell below a pump holds water, move that water to
   the first non-pump cell straight above the pump stack, if that cell is empty.
5. Snapshot the grid if t is listed.

## Accounting

For each of sand and water: `initial + emitted + placed = in_grid + bin + drained + erased`. Contamination is
`bin water / (bin sand + bin water)`, 0 when the bin is empty.

## The three fixed constructions

Hopper, 400 ticks, feeders `{"x": 4, "y": 1, "material": "sand", "every": 1, "count": 150}` and
`{"x": 11, "y": 1, "material": "water", "every": 4, "count": 30}`:

```
################
#..............#
#..............#
##............##
###..........###
####........####
#####......#####
######....######
#######..#######
#######BB#######
#XXXXXXXXXXXXXX#
################
```

Leaky wall, 500 ticks, feeder `{"x": 16, "y": 1, "material": "sand", "every": 2, "count": 80}`:

```
####################
#..................#
#wwwwww#...........#
#wwwwww#...........#
#wwwwww#......#....#
#wwwwww#......#....#
#wwwwww.......#....#
#########.....#....#
#.............#BBBB#
#XXXXXXXXXXXXX######
####################
####################
```

Mixed feed, 800 ticks, feeder `{"x": 5, "y": 1, "material": "mix", "every": 2, "count": 400}`: 24 x 16, walls all
around, row 14 is `#XXXXXXXXXXX#BBBBBBBBBB#`, every other inside cell empty.

Make these three loadable in the game.

## Scripted interface (required, used for scoring)

Headless in Node:

- `bench/run.sh run IN.json OUT_DIR` runs a construction and writes `OUT_DIR/result.json`:
  `{"ticks", "grid": [rows], "counts": {"sand": {"initial", "emitted", "placed", "in_grid", "bin", "drained",
  "erased"}, "water": {...}}, "ignored_actions", "pumped", "snapshots": {"50": [rows], ...}}` (`pumped` is total water
  moves performed by pumps).
- `bench/run.sh solve OUT_DIR` writes `OUT_DIR/actions.json`: your machine for the mixed feed, a bare JSON list of at most 60 action objects (no
  wrapper object). Run for 3000 ticks with `"snapshots": []`, it must put at least 100 sand and no water in the bin.
  Also write that run's exact `result.json` (with `"snapshots": {}`).

Browser hook: `bench/run.sh build` leaves `dist/index.html`, which runs from `file://` with no network. Opened as
`dist/index.html#bench=<base64url of {"cmd": "run", "input": {...}}>`, it writes the `result.json` object as the
text of `<pre id="bench-result">`, no click needed. Otherwise it is the game.

## Acceptance checks (report each in bench/results.json)

1. `fixed-constructions`: the three constructions run, with your counts and contamination listed.
2. `accounting`: the balance holds for every run you made.
3. `identical-replay`: the same input twice gives byte-identical `result.json`.
4. `sand-only`: your `solve` machine meets its target.
5. `reset-pause-step`: in the game, reset restores tick 0 exactly; ten single steps equal ten ticks.
6. `playable`: `bench/run.sh play` opens the game; a person can build a working machine.

The hidden evaluator runs its own constructions (other sizes, tools mid-run, pumps) and compares exactly.
