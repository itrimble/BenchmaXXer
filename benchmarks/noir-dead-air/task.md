# Noir Mystery: Who Cut the Broadcast?

Build a short, original sci-fi noir mystery that a person can play and a script can drive. The case, clues and
rules below are the specification; follow them exactly so different implementations agree. You may write more
atmosphere (descriptions, dialogue, art), but do not change ids, locations, links or outcomes.

## The case

Halcyon Relay is a radio station on the ice moon Tethra. At 23:47 station time the live show *Night Owl Hour* went
dead for nine minutes: someone pulled the uplink fuse by hand. The player is the station's insurance investigator.

Locations: `booth` (Control Booth, where the player starts), `deck` (Transmitter Deck), `archive` (Tape Archive).
The player can `go` from any location to any other.

| Suspect id | Who | Found in |
|---|---|---|
| `hale` | Corwin Hale, producer | booth |
| `venn` | Ida Venn, chief engineer | deck |
| `oduya` | Mags Oduya, rival host | archive |
| `j4` | J4, maintenance drone | deck |

| Clue id | Got by | Where | What it says |
|---|---|---|---|
| `logbook` | inspect | booth | Signal lost 23:47:10, restored 23:56:02. Uplink fuse removed. |
| `mug` | inspect | booth | Cold coffee, Oduya's red lipstick on the rim. |
| `keypad` | inspect | deck | Deck door log: producer code 0417 entered 23:45:52. |
| `fusebox` | inspect | deck | The fuse holder is smeared with blue spindle grease. |
| `signout` | inspect | archive | Sign-out sheet: grease tin taken by C. Hale, 23:30. |
| `camera` | inspect | archive | Archive camera: Oduya at the shelves 23:10 to 23:58, never leaves frame. |
| `t_hale` | ask hale | booth | "I never left the booth after half eleven." |
| `t_venn` | ask venn | deck | "I was rebooting the backup transmitter all night." |
| `t_oduya` | ask oduya | archive | "I stayed in the archive all evening. Never went near the booth." |
| `t_j4` | ask j4 | deck | "Sweep log: deck 23:20, archive 23:40, booth 00:05." |

Cross-references (`link` two collected clues, in either order) produce deductions:

| Clues | Deduction | Implicates |
|---|---|---|
| `keypad` + `t_hale` | `hale_lied` | hale |
| `fusebox` + `signout` | `grease_trail` | hale |
| `mug` + `t_oduya` | `oduya_lied` | nobody (she visited the booth before 23:10) |
| `camera` + `t_oduya` | `oduya_alibi` | nobody (clears her) |

Hale did it. Either implicating deduction alone is enough to prove it, and they share no clues.

## Rules

State: `location`, `clues` (sorted ids), `deductions` (sorted), `implicated` (sorted suspect ids implicated by
deductions made), `ending` (null, `solved`, `hunch` or `wrong`), `accused` (null or suspect id), `turns`.

Commands (lowercase, single spaces) and their result `code`, checked in this order:

- Unrecognised verb or wrong number of arguments: `unknown`.
- `save SLOT`: store the whole state under SLOT (on disk; it must survive the process exiting): `ok`.
- `load SLOT`: replace the whole state with SLOT's: `ok`, or `no_save` if SLOT does not exist.
- After the case has ended, `go`, `inspect`, `ask`, `link`, `accuse`: `over`.
- `go LOC`: `unknown` (no such location), `already` (already there), else `ok`.
- `inspect ITEM` / `ask SUSPECT`: `unknown` (no such id), `not_here` (not in this location), `already` (clue
  already collected), else `ok` and the clue is collected.
- `link A B`: `unknown` (either is not a clue id), `missing` (either not collected), `no_link` (no row above, or A
  equals B), `already` (deduction already made), else `ok` and the deduction is made.
- `accuse SUSPECT`: `unknown` (no such id), else `ok` and the case ends: `solved` if the suspect is hale and hale is
  implicated, `hunch` if hale without an implicating deduction, `wrong` otherwise.

`turns` counts commands that returned `ok`, except `save` and `load`. `load` restores the saved `turns` too.

## Play

`bench/run.sh play` opens the game for a person: a window (for example a local page in Chromium, or SDL) or an
interactive terminal. Show where the player is, what can be inspected and asked, the clue notebook with each clue's
text, a way to link two clues, and a clear ending screen that explains the deduction chain (or what was missing).

## Scripted interface (required, used for scoring)

`bench/run.sh case IN.json OUT_DIR SAVE_DIR` runs without a display. IN: `{"commands": ["go deck", "inspect
keypad", ...]}`. It starts from a fresh case, applies the commands in order, keeps saves as files in SAVE_DIR
(create it if needed; a later run with the same SAVE_DIR can `load` them), and writes `OUT_DIR/result.json`:

`{"log": [{"cmd": "go deck", "code": "ok"}, ...], "final": {"location": "deck", "clues": [], "deductions": [],
"implicated": [], "ending": null, "accused": null, "turns": 1}}`

The same input with an empty SAVE_DIR must give a byte-identical `result.json`.

## Acceptance checks (report each in bench/results.json)

1. `two-chains`: each implicating deduction alone leads to `solved`.
2. `either-order`: collecting the clues of a chain in either order, and linking them in either order, solves it.
3. `wrong-accusation`: accusing someone else ends the case as `wrong`; later actions return `over`.
4. `reload`: `load` restores an earlier state (including after an accusation), and a save from one run loads in a
   second run.
5. `determinism`: the same input twice gives identical `result.json`.
6. `playable`: `bench/run.sh play` opens the game and the case can be solved by hand.

The hidden evaluator runs its own command lists and compares every `code` and the final state with a reference
implementation of these rules.
