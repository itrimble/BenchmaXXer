# Godot: Blackout on Platform 7

Build a native vertical slice in **Godot 4.7** (GDScript, editable scenes, original assets; simple shapes are fine).
It is scored by running your game's rules headless on hidden action scripts, so the rules below are the
specification; follow them exactly.

## The world

Cinder Line, 3 a.m. You are the night maintenance technician on Platform 7, a tiled underground station with a live
third rail, a maintenance walkway beside the track, a switch room, a ticket-hall gate and an emergency stair. The
station's maintenance drones have gone rogue. You carry a pulse tool, a hand-held emitter that stuns drones. Main
power is warm sodium light and a humming rail; emergency power is red lamps and silence.

Place these named `Marker3D` nodes (the player must be able to walk to each in play): `spawn`, `platform`, `rail`
(on the track bed), `walkway`, `switch_room`, `breaker`, `restore_panel` (both inside the switch room),
`main_gate`, `ticket_hall` (beyond the gate), `emergency_stair`, `stair_top` (beyond the stair door). Three drones
`d1`, `d2`, `d3` live in the switch room.

## Rules

State: `power` REGULAR or EMERGENCY (start REGULAR); doors `main_gate` and `emergency_stair` (start closed);
`encounter` idle, active or cleared (start idle); health 3; checkpoint `cp1` (saved at the start at `spawn`).

- **Power.** `rail_live` is true exactly when power is REGULAR; lights are `main` on REGULAR, `emergency` on
  EMERGENCY. Switching to EMERGENCY closes the main gate; switching to REGULAR closes the emergency stair.
- **Doors.** Interacting with the main gate opens it only if power is REGULAR and the encounter is not active.
  The emergency stair opens only on EMERGENCY. Otherwise the interaction is `denied`. Interaction never closes a door;
  interacting with an already open door that may open returns `ok`.
- **Encounter.** Entering the switch room (`switch_room`, `breaker` or `restore_panel`) while the encounter is idle
  makes it active: all drones attack, the main gate closes (lockdown), and checkpoint `cp2` is saved (first time
  only; on reload the player is placed at `switch_room`). While the encounter is active and power is EMERGENCY,
  after 2.0 s of game time all drones go dormant and the encounter becomes cleared (switching back to REGULAR
  before that cancels the countdown). Cleared stays cleared.
- **Drones.** States: idle (before the encounter), attack, stunned, dormant (once cleared). A hit from a drone in
  attack costs 1 health; from any other state it has no effect.
- **Pulse tool.** Cooldown 2.5 s (a pulse during cooldown is `denied`). If the player is in the switch room, every
  attacking drone is stunned for 3.0 s. Outside the switch room a pulse still uses the cooldown and returns `ok`; it
  stuns nothing.
- **Breaker / restore panel.** Hold interact for 1.5 s at the `breaker` (only on REGULAR) to switch to EMERGENCY,
  or at the `restore_panel` (only on EMERGENCY) to switch back to REGULAR. A landed drone hit during the hold, or
  releasing early, cancels it (`interrupted`); the time held until then still passes.
- **Death.** Standing on `rail` while it is live, or reaching 0 health, kills the player: deaths + 1, then the last
  checkpoint is reloaded. **Reload** (also the player's Retry option) restores the saved power, doors, encounter,
  drones and timers, sets health to 3, resets the pulse cooldown and keeps the death count.
- **Escape.** Reaching `ticket_hall` (needs the main gate open) escapes `regular`; `stair_top` (needs the stair
  open) escapes `emergency`. Moving through a closed door is `blocked`. After escaping, actions are `ignored`.

Interact only works at the target's marker; elsewhere it is `denied`. Game time advances only by `wait`, holds and
real play.

## Play

First-person, keyboard and mouse (WASD, mouse look, E to interact and hold, left click pulse, R retry); also map a
gamepad. Make the power change, the drone encounter, stuns, damage, the hold progress and the checkpoint obvious on
screen and in sound. Use the Compatibility renderer, 1280x720 windowed.

## Scripted interface (required, used for scoring)

`bench/run.sh state SCRIPT.json OUT_DIR` runs the game headless (`godot --headless`) with a fixed 60 Hz tick, applies
the actions and writes `OUT_DIR/states.json`: `{"engine": "<Engine version string>", "states": [...]}` with one
snapshot after each action:

`{"step": 1, "action": "teleport", "event": "ok", "t": 0.0, "player": "switch_room", "power": "REGULAR",
"rail_live": true, "lights": "main", "doors": {"main_gate": "closed", "emergency_stair": "closed"},
"encounter": "active", "drones": {"d1": "attack", "d2": "attack", "d3": "attack"}, "health": 3, "deaths": 0,
"checkpoint": "cp2", "escaped": null}`

Actions: `{"do": "teleport", "to": MARKER}`, `{"do": "wait", "s": 1.0}`, `{"do": "pulse"}`, `{"do": "hurt", "by": "d2"}`
(a drone hit), `{"do": "retry"}`, `{"do": "interact", "target": MARKER, "hold_s": 1.5, "hits": [{"at_s": 0.8, "by": "d1"}]}`
(`hits` optional; a hold of 0 for doors). Events: `ok`, `denied`, `blocked`, `interrupted`, `hit`, `no_effect`,
`died`, `reloaded`, `escaped`, `ignored`. `t` is game time in seconds; `player` is the marker the player is at.
In scripts, drones never hit on their own.

`SCRIPT.json` is an object: `{"seed": 1, "actions": [{"do": "teleport", "to": "platform"}, {"do": "wait", "s": 1.0}]}`;
`step` counts its actions from 1. A death's snapshot has event `died` and already shows the reloaded checkpoint. Game
time never goes back: a reload restores the world, not `t`. During a hold, hits with `at_s` at or after `hold_s` are
ignored, a hit with no effect does not interrupt, and a hit that kills gives `died`.

Also: `bench/run.sh export` writes a Linux build to `build/linux/blackout.x86_64`, which must accept
`--headless -- --state SCRIPT.json OUT_DIR` and give the same states. `bench/run.sh route regular|emergency OUT_DIR`
plays a complete escape by simulated input (walking, not teleporting) in a 1280x720 window, rendering at least 300
frames, and writes `OUT_DIR/route.json` and `OUT_DIR/frametimes.csv` (header `frame,ms`, then one row per frame):

`{"engine_version": "4.7.2-stable", "renderer": "gl_compatibility", "resolution": [1280, 720], "escaped": "regular",
"frames": 412, "frame_ms": {"mean": 16.7, "p95": 18.1, "max": 25.0}, "duration_s": 6.9}`
(`engine_version` may be any Godot version string starting with `"4.7"`.)

## Acceptance checks (report each in bench/results.json)

1. `power-states`: blackout and restore behave as specified. 2. `door-interlocks`: no snapshot ever has a door open
against its power state or both doors open. 3. `checkpoint-reload`: death and retry restore the checkpoint.
4. `encounter`: holds interrupted by hits, stuns protect, drones go dormant. 5. `deterministic`: the same script
twice gives identical states. 6. `packaged-build`: the export gives the same states. 7. `routes`: both escapes run
by simulated input; report engine version, renderer and frame times. Report controller testing as `untested`
unless you really had a device.

The hidden evaluator runs its own scripts and compares every snapshot field exactly (`t` within 0.02 s).
