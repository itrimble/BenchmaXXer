# C++ Pinball: Last Ball

Build a pinball table in **C++20 with CMake**, from an empty workspace: fixed-step simulation, two flippers,
three bumpers, a ramp, three balls per game, multiball and a visible combo. Headless scenarios and replays are
scored, so the table and rules below are the specification. Art is yours and original; colliders are exactly these.

## The table

Units are centimetres and seconds; +y points up the table, origin bottom-left. Ball radius **1.25**. Gravity
(0, −120) in games. Fixed step **dt = 1/240 s**. Ball speed is capped at **720 cm/s** (3 cm per step, more than a
ball diameter, so collision must not be a simple end-of-step overlap test). Balls do not collide with each other.

| Collider | Geometry (all segments have zero thickness and collide on both sides) |
|---|---|
| Walls | (0,20)–(0,100), (0,100)–(50,100), (50,100)–(50,20) |
| Inlanes | (0,20)–(14,12), (50,20)–(36,12) |
| Rails | (8,30)–(8,55), (42,30)–(42,55) |
| Flippers | pivots (14,12) left, (36,12) right, length 8. Angle θ from −25° (rest) to +25° (up). Left tip = pivot + 8(cos θ, sin θ); right tip = pivot + 8(−cos θ, sin θ). θ moves at 30 rad/s towards up while held, towards rest otherwise. |
| Bumpers | circles of radius 3 at (15,70) `bumper0`, (35,70) `bumper1`, (25,82) `bumper2` |
| Ramp gate | y = 40, x from 22 to 28 (not a collider) |

**Contacts.** A ball touches a segment when its centre is within 1.25 of it, a bumper when within 4.25 of its
centre. The contact normal points from the closest point to the centre; the ball is pushed out to exactly touching.
Only if the ball is approaching (normal velocity < 0): segments reflect the normal part of the velocity relative to
the surface with restitution 0.6, keeping the tangential part (for a flipper, relative to the surface point's
velocity from the flipper's rotation); bumpers send the ball out with its incoming normal speed **+ 150**, keeping
the tangential part, and that contact is one **bumper event**. No collider may ever be passed through.

**Step order.** (1) Apply this step's inputs. (2) Move flippers. (3) For each ball in index order: add gravity·dt,
cap the speed, move it with collisions, cap again; if its centre crossed y = 40 upwards (`y0 < 40 <= y1`, interpolated
x in `[22, 28]`) during the step, that is a **ramp event**: the ball leaves the table (state `ramp`, still counted as
active/not drained for serves, multiball cap and game-over) and reappears at the start of step k + 120 (k = the event
step) at (4, 60) with velocity (0, −100); if its centre is below y = 0 it is **drained**.

**Moving with collisions** (the method the evaluator's reference uses; the scored short scenarios count bumper
hits and drains exactly against it): split the ball's step into n = max(1, ⌈|v|·dt / 0.5⌉) equal substeps. In each,
move the centre by v·dt/n, then test the colliders in table order (walls, inlanes, rails, left flipper, right
flipper at their pose after (2), bumpers 0, 1, 2), resolving each contact (push out, then reflect if approaching)
before testing the next, and cap the speed. The ramp check uses the centre at the start and end of the whole step.

**Scoring.** Bumper events are worth 100, ramp events 500, times the combo. Combo is global across all balls: if an
event comes at most 480 steps (`step - last_step <= 480`, 2 s) after the previous event it is previous combo + 1 (at
most 5), otherwise 1. Events in one step count in ball order, then in the order they happened, each incrementing combo.

**Game.** Three serves. A serve puts a ball at (25, 95) with velocity (vx, 0), vx in [−120, 120] from your seeded
PRNG (document it). The first serve is at step 0; the next one 120 steps after the table becomes empty. Every third
ramp event serves an extra ball (not counted as a serve) if fewer than three balls are on the table. The game is over
when the table is empty and no serves remain.

## Scripted interface (required, used for scoring)

All run without a window. Balls are numbered from 0 in order of appearance.

- `bench/run.sh scenario IN.json OUT_DIR`, input `{"gravity": [0, 0], "steps": 120, "balls": [{"pos": [25, 60],
  "vel": [0, 200]}], "inputs": [{"step": 60, "side": "left", "down": true}]}`. Places the balls (no serves, no extra
  balls), runs `steps` steps and writes `trajectory.csv` (header `step,ball,x,y,vx,vy,state`, a row per ball for step
  0 and after every step, state `in_play`, `ramp` or `drained`), `events.csv` (header
  `step,ball,kind,base,combo,points`, kind `bumper0|bumper1|bumper2|ramp`) and `result.json`
  (`{"score": 0, "events": 0, "drained": 0}`).
  Exactly these columns; `step`, `ball`, `base`, `combo` and `points` are plain integers, positions and velocities
  plain decimals. Row `step` 0 is the state before any step; simulated steps are numbered `1..steps`. Include every ball
  on every `trajectory.csv` step row (even while `ramp` or `drained`), and always write `events.csv` with its header
  even when 0 events occur. For example:
  `0,0,25,60,0,200,in_play` / `1,0,25,60.8333,0,200,in_play` in `trajectory.csv` and `37,0,bumper1,100,2,200` in
  `events.csv`.
- `bench/run.sh game IN.json OUT_DIR`, input `{"seed": 42, "steps": 14400, "inputs": [{"step": 100, "side": "left",
  "down": true}, …]}`. Plays until game over or `steps`; writes `result.json` (`{"seed": 42, "steps_run": 0,
  "score": 0, "serves_used": 3, "balls_drained": 3, "game_over": true, "max_combo": 0}`), `events.csv`, `replay.json`
  (seed, steps and the inputs it used, in the game input format) and `perf.json` (`{"mean_step_us": …,
  "max_step_us": …}`, the only file allowed to differ between runs).
- `bench/run.sh replay REPLAY.json OUT_DIR` replays a `replay.json` and must write byte-identical `result.json` and
  `events.csv`.

## The game window

`bench/run.sh play` opens the table (SDL2, SDL3, raylib or GLFW). Left/Right shift or Z and / work the flippers,
Space starts a game. Show score, combo (and its timer), balls left, and a game-over screen. Every game is recorded:
F2 writes the last game's `replay.json` to `replays/`, and `bench/run.sh replay` reproduces its score.

`bench/run.sh test` builds in a clean directory and runs your CTest suite (tunnelling at 720 cm/s, bumper and
multiball scoring, ramp, combo, replay).

## Acceptance checks (report each in bench/results.json)

1. `no-tunnelling`: balls at 720 cm/s never pass through walls, rails, inlanes or resting flippers.
2. `bumper-once`: one bumper event per contact, single ball and repeated hits.
3. `multiball-scoring`: three balls hitting bumpers in the same step give exactly three events.
4. `ramp-and-combo`: ramp events, re-entry and combo points follow the rules.
5. `flipper-save`: a ball resting on a flipper is launched up the table when the flipper is pressed.
6. `seeded-replay`: the same game input twice, and its replay, give identical results.
7. `ctest`: `bench/run.sh test` passes from a clean build.
8. `playable`: `bench/run.sh play` can be played with the keyboard.

The hidden evaluator runs its own scenarios (at full speed) and games, checks trajectories for passing through
colliders, compares event counts with a reference implementation (exact for short scenarios, 10% for long
rallies), recomputes scores from `events.csv` and checks replays byte for byte.
