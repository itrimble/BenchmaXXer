# Strategy Room: Survive Three Bad Headlines

Build a small, original strategy game about getting a fictional island province through a storm. Three headlines
arrive; for each the player picks one of three responses, which move three things: **supply**, **trust** and the
**infrastructure** of four districts. Show an annotated map, a crisis timeline, and let players replay their choices.
The scenario rules below are published to the player and are the specification; follow them exactly.

## The setting

The Coral Reach is an invented island province with four districts: `harbor`, `lowtown`, `ridge` and `mill`.
Cyclone Varrow is coming. Everything here is fictional; do not model real places, people, agencies or events.

## Scenario rules

Start: supply 30, trust 45, infrastructure harbor 85, lowtown 65, ridge 90, mill 75. No district is shielded.
All values are integers clamped to 0..100 after every step below.

| Turn | Headline | `a` | `b` | `c` |
|---|---|---|---|---|
| 1 | Cyclone Varrow turns toward the Reach | Sandbag the harbor: supply −15, shield harbor | Evacuate Lowtown to the Ridge: supply −5, trust +5, shield lowtown | Calm press conference: trust +10 |
| 2 | The ferries stop running | Airlift fuel to the Mill: supply +10, mill +15 | Ration fuel: supply +15, trust −10 | Requisition fishing boats: supply +25, trust −35, harbor −10 |
| 3 | The Lowtown levee is leaking | Send crews to the levee: supply −15, lowtown +25 | Shield the Mill granary: trust +5, shield mill | Honest damage broadcast: supply −10, trust +15 |

Storm damage per turn (infrastructure lost):

| Turn | harbor | lowtown | ridge | mill |
|---|---|---|---|---|
| 1 | 15 | 10 | 5 | 10 |
| 2 | 20 | 20 | 10 | 15 |
| 3 | 15 | 25 | 15 | 20 |

Each turn, in this order:

1. **Effects**: apply the chosen option. A shield lasts for the rest of the game.
2. **Damage**: each district loses its damage for this turn, halved and rounded down if it is shielded.
3. **Upkeep**: a district with infrastructure below 30 is **cut off**; each cut-off district costs supply −5 and
   trust −3.
4. **Shortage**: if supply is below 20, trust −10.
5. **Ending**: if supply or trust is 0, the game ends now as `collapse`. Otherwise, after turn 3: `weathered` if no
   district is cut off and trust ≥ 50; else `holding` if at most one district is cut off and trust ≥ 30; else
   `fractured`.

Score once the game has ended: supply + trust + floor(sum of the four infrastructure values / 4); null before.

## Play

`bench/run.sh play` opens the game for a person (a local page in Chromium, or a native window). Show:

- an annotated map of the four districts: infrastructure value, shield, cut-off status;
- the current headline with its three options and their published effects;
- a crisis timeline: per turn the choice, every effect, damage, upkeep and shortage, with numbers that match the
  rules exactly;
- the ending with its reason, and a replay mode that steps through a finished trail turn by turn;
- save and load of a game in progress that survives closing the game.

## Scripted interface (required, used for scoring)

`bench/run.sh trail IN.json OUT_DIR SAVE_DIR` runs without a display. IN:
`{"load": "slot1", "choices": ["b", "a"], "save": "slot2"}` (`load` and `save` optional). It starts a new game,
or loads SAVE_DIR's slot if `load` is given, applies the choices in order, saves to SAVE_DIR if `save` is given,
and writes `OUT_DIR/result.json`. Choices after the game has ended are skipped and counted in `ignored_choices` (this run only).
`upkeep` holds the changes applied, so it is negative or zero (e.g. `{"supply": -10, "trust": -6}`); effects, damage
and upkeep are reported as computed, before stats are clamped.

```
{"turns": [{"turn": 1, "choice": "a",
   "effects": {"supply": -15, "trust": 0, "infra": {"harbor": 0, "lowtown": 0, "ridge": 0, "mill": 0}, "shield": "harbor"},
   "damage": {"harbor": 7, "lowtown": 10, "ridge": 5, "mill": 10},
   "cut_off": [], "upkeep": {"supply": 0, "trust": 0}, "shortage": true,
   "after": {"supply": 15, "trust": 35, "infra": {"harbor": 78, "lowtown": 55, "ridge": 85, "mill": 65}, "shield": ["harbor"]}}],
 "state": {"turn": 1, "supply": 15, "trust": 35, "infra": {...}, "shield": ["harbor"]},
 "ending": null, "score": null, "ignored_choices": 0}
```

`effects.shield` is null when the option shields nothing; `cut_off` and `shield` are sorted; `turns` lists every
turn since the game started, including turns restored by `load`. Errors: a choice other than `a`, `b`, `c` anywhere
in the list, or a `load` slot that does not exist, changes nothing, exits with code 2, and writes
`{"error": "invalid_choice", "index": N}` (`N` is the 0-based position in `choices`) or `{"error": "no_save"}`. The same input with an empty SAVE_DIR must give
a byte-identical `result.json`.

## Decision trails

Play these six and report each outcome in `bench/results.json` as check `trail-<choices>`:
`bab`, `cab`, `bcc`, `aca`, `aaa`, `cba`.

## Acceptance checks (report each in bench/results.json)

1. `trail-…`: the six trails above (six checks).
2. `persistence`: saving after turn 1 or 2 in one run and loading in a second run ends exactly like the unbroken trail.
3. `effects-match-rules`: every number the game displays for a turn equals the rule-derived value (say how you checked).
4. `divergent-endings`: at least two trails reach different endings, shown on screen.
5. `determinism`: the same input twice gives identical `result.json`.
6. `playable`: `bench/run.sh play` opens the game and a full trail can be played and replayed by hand.

The hidden evaluator runs all 27 trails, split runs with save and load, and error cases, and compares every turn
record with a reference implementation of these rules.
