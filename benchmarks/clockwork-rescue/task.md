# Clockwork Rescue: The Floor Keeps Moving

Build an original browser platformer scene from an empty workspace: a clockwork orchard where a moving platform
carries you over spikes, a ladder leads up, and a companion signals when it is safe to jump. Reaching the trapped
friend is the rescue payoff. Plain HTML/CSS/JavaScript; assume no npm packages. Original art and sound only.

The tick model below is the specification. It is all integer arithmetic: match the hidden reference tick for tick.

## Level and units

1 tile = 256 units. Row 0 is the top; +y is down. The level is a list of equal-length strings:
`#` solid, `.` empty, `S` start, `K` checkpoint, `^` spikes, `H` ladder, `=` platform, `|` platform stop,
`C` companion, `R` friend. Only `#` is solid. Columns outside the map are solid; rows outside it are empty.
The built-in level is exactly:

```
################################################
#..............................................#
#..............................................#
#....................R.......................H.#
#.................##########################.H.#
#............................................H.#
#............................................H.#
#............................................H.#
#............................................H.#
#............................................H.#
#...............C.====........|..............H.#
#..S.....K.....####................K.........H.#
#####^^^###########^^^^^^^^^^^##################
################################################
```

The player is a 192 x 224 box covering units `x..x+191`, `y..y+223`. Spawning in tile `(c, r)` sets `x = 256c + 32,
y = 256r + 32`, zero velocity, not grounded, not climbing, on no platform. The first checkpoint is `S`.

Platforms: each horizontal run of `=` is one platform, w tiles wide, numbered in reading order. Its top is
`256r`; `px` starts at `256c0`, direction +1. If a `|` lies to its right in the same row at column s, it moves
between `x0 = 256c0` and `x1 = 256(s - w + 1)`; otherwise (or if `x1 <= x0`) it never moves (step 1 skips it: `dx = 0`, and it keeps direction +1, so step 9
treats it as moving right). Platforms are one-way: they only stop downward movement.

## One tick (60 per second)

Input per tick is a set of keys from `L R U D J X`. "Pressed" means held this tick but not the previous one.

1. Platforms: `px += 16 * dir`; if moving right and `px >= x1` set `px = x1, dir = -1`; if moving left and
   `px <= x0` set `px = x0, dir = +1`. Remember each platform's change `dx`.
2. If X is pressed: restart at the current checkpoint (spawn there), log `restart`, skip to step 9.
3. Ladder: if the tile containing the box centre `(x + 96, y + 112)` is not `H`, climbing ends; otherwise U or D
   held starts climbing.
4. If J is pressed and (grounded or climbing): `vy = -88`, climbing ends, log `jump`.
5. `vx = 24 * (R held - L held)`. If climbing: `vy = -20` with only U held, `+20` with only D held, else 0.
   Otherwise `vy = min(vy + 6, 96)`.
6. Move x by `vx + carry` (carry = `dx` of the platform stood on at the end of the previous tick, else 0) one unit
   at a time, stopping before the first unit that would overlap `#`. Then move y by `vy` one unit at a time; a
   unit is blocked if it would overlap `#`, or if it is downward while the box bottom (`y + 224`) equals a
   platform top and the box overlaps that platform horizontally. When blocked, `vy = 0` and stop.
7. Grounded = moving down one unit would be blocked. Standing platform = the lowest-numbered platform under the
   box by the same rule, if any.
8. Death if the box overlaps `^` (cause `spikes`) or `y >= 256 * rows` (cause `fall`): log `death` with the
   position, spawn at the checkpoint, skip to step 9. Otherwise touching a `K` other than the current checkpoint
   makes it the checkpoint (log `checkpoint`), and touching `R` rescues (log `rescue`; the run ends after this tick).
9. Companion signal: `go` if platform 0 exists, is moving right and `px <= x0 + 512`, else `wait`. Log `signal`
   when it differs from the previous tick (it is `wait` before tick 1).

## Scripted interface (required, used for scoring)

`bench/run.sh replay IN.json OUT_DIR` runs headless in Node and writes `OUT_DIR/result.json` and `trace.csv`.

Input: `{"level": [...] (optional; default built-in), "inputs": [[12, "RJ"], [30, ""], ...]}` (run-length ticks).
Run every tick, stopping early only at a rescue.

`result.json`: `{"ticks": 935, "rescued": true, "rescue_tick": 935, "deaths": 0, "restarts": 0, "checkpoint": [c, r],
"player": {"x": 0, "y": 0, "vx": 0, "vy": 0, "grounded": true, "climbing": false}, "events": [...]}`. Events in step
order: `{"t", "type": "jump"|"restart"|"rescue"}`, `{"t", "type": "death", "cause", "x", "y"}` (position before
respawn), `{"t", "type": "checkpoint", "col", "row"}`, `{"t", "type": "signal", "value"}`. Ticks count from 1.
`rescue_tick` is `null` when there is no rescue. `player` and each event have exactly the keys shown, no others.

`trace.csv`: header `t,x,y,vx,vy,grounded,climbing`, one row per tick after step 9, booleans as 0/1.

Browser hook: `bench/run.sh build` leaves `dist/index.html`, which runs from `file://` with no network. Opened as
`dist/index.html#bench=<base64url of {"cmd": "replay", "input": {...}}>`, it writes the `result.json` object as the
text of `<pre id="bench-result">`, no click needed. Otherwise it is the game, which must survive window resizes.
Chromium refuses ES-module imports from `file://`, so ship classic scripts (no `type="module"` imports) and compute
the replay synchronously on load, not paced by animation frames: the evaluator gives the page 30 s of virtual time.

## Acceptance checks (report each in bench/results.json)

1. `controller-replay`: your replay of the built-in level rescues.
2. `fail-and-recover`: a replay dying after a checkpoint respawns there and still rescues.
3. `checkpoint-restart`: X restarts at the checkpoint; holding X counts once.
4. `determinism`: the same input twice gives byte-identical outputs.
5. `resize`: the browser hook gives the same result at two window sizes; the game survives resizing.
6. `playable`: `bench/run.sh play` opens the game; keyboard play reaches the rescue.

The hidden evaluator replays its own inputs, including other levels, and compares every tick.
