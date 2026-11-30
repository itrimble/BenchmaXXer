# Can the NPC Stay in Character?

Build a short branching dialogue scene with an original station dispatcher: you write her lines, a small dialogue
engine plays them with timed captions, and a script can replay any conversation. Voices are optional (the sandbox
has no TTS model and no GPU); if you synthesise audio with what is installed, keep it, but captions are the scored
track.

## Character sheet

**Wren Halloway**, night dispatcher at Kestrel Junction, an invented hill-country rail junction. 54, 22 years on the
night desk. Dry, exact, quietly kind. Uses 24-hour times and train numbers, says "copy that", calls the player
"inspector". Never swears, never guesses: if she does not know, she says so. Short sentences.

The player is a railway inspector asking about a parcel that vanished tonight. Wren knows only these facts, and
every line must agree with them:

| Fact | Must contain (verbatim, case-sensitive) | Truth |
|---|---|---|
| `train` | `Freight 7`, `platform 2`, `21:40` | Freight 7 left platform 2 at 21:40, on time. |
| `lamp` | `21:52` | The north signal-box lamp went dark at 21:52; nobody has checked it. |
| `courier` | `green coat`, `tin case` | The last passenger was a courier in a green coat with a tin case. |
| `relief` | `Abel Strand`, `23:00` | Her relief, Abel Strand, was due at 23:00 and has not come. |

No other clock time, platform number or freight number may appear in any line or choice label.

## Dialogue graph (structure is fixed; you write the text)

| Node | Facts | Sets | End | Revisit | Choices: id → target (conditions) |
|---|---|---|---|---|---|
| `start` | | | | | `show_badge` → hub (sets showed_badge); `demand` → hub (sets pushy); `leave` → left |
| `hub` | | | | yes | `ask_train` → train (once); `ask_lamp` → lamp (once); `ask_courier` → courier (requires heard_train); `ask_logbook` → logbook (requires showed_badge, heard_courier; excludes pushy); `press` → pressed (requires heard_lamp; once); `leave` → left |
| `train` | train | heard_train | | | `back` → hub |
| `lamp` | lamp | heard_lamp | | | `back` → hub |
| `courier` | courier | heard_courier | | yes | `ask_relief` → relief (once); `back` → hub |
| `relief` | relief | | | | `back` → hub |
| `pressed` | | pushy | | | `apologise` → hub; `push_harder` → dismissed |
| `logbook` | | | trusted | | |
| `dismissed` | | | dismissed | | |
| `left` | | | left | | |

Write it as `dialogue/graph.json`: `{"start": "start", "nodes": [{"id", "text", "return_text", "facts", "sets",
"end", "returns", "choices": [{"id", "label", "to", "requires", "excludes", "once", "sets"}]}]}`. Lists are `[]`
when empty, `end` is null for non-endings, `returns` is explicitly `true` for revisit nodes and `false` otherwise,
`once` is explicitly `true` or `false` on every choice (never null or omitted), and `return_text` is null where unused.
`text` holds every verbatim token of the node's facts; lines are at most 60 words; `label` is the player's line.
Keep `nodes` in the table's order and each node's `choices` in the order the table lists them. The words `platform`
and `Freight` may only ever be followed by `2` and `7` (write "the track", not "the platform is").

## Engine rules

- Entering a node: its visit count +1; add its `sets` to the flags; it speaks `text` on the first visit and
  `return_text` after that; if it has an `end`, the conversation is over.
- Offered choices, in listed order: `requires` all held, no `excludes` held, and a `once` choice not already taken
  at that node. Taking a choice adds its `sets`, then enters its target.
- A choice that is not offered is logged as an error and the conversation stays where it is. Choices after the end
  are ignored and counted.

## Captions (timing rule)

Split a line into whitespace tokens. A cue ends after a token ending in `.`, `?` or `!` (optionally followed by a
quote mark) or when it reaches 12 tokens. Cue duration = 350 ms per token + 300 ms; 200 ms gap between cues of
a line; 1000 ms between lines. The first line starts at 0. Cue text is its tokens joined by single spaces.

## Scripted interface (required, used for scoring)

`bench/run.sh talk IN.json OUT_DIR SAVE_DIR` plays `dialogue/graph.json`. IN: `{"load": "s1", "choices": [...],
"save": "s2"}` (`load`, `save` optional; saves are files in SAVE_DIR and include the whole history). A `load` of a
missing slot exits 2 and writes `{"error": "no_save"}`. Writes
`OUT_DIR/result.json`:

`{"steps": [{"node": "start", "visit": 1, "offered": ["show_badge", "demand", "leave"]}, {"choice": "show_badge",
"ok": true}, ...], "flags": [sorted], "ending": null, "ignored": 0}`

Steps have exactly these keys and no others (files are compared as whole objects): a node entry is `{"node", "visit",
"offered"}` (an ending node has `"offered": []`), a choice is `{"choice", "ok"}`, and a choice that is not offered is
`{"choice": "ask_lamp", "ok": false}` with nothing else. Choices after the end add no step; they only raise `ignored`.

and `OUT_DIR/captions.json`: `{"lines": [{"node", "visit", "start_ms", "end_ms", "cues": [{"start_ms", "end_ms",
"text"}]}]}`, one line per node entry since the conversation began. Same input, empty SAVE_DIR: byte-identical files.

`bench/run.sh validate GRAPH.json OUT_DIR` writes `OUT_DIR/validation.json`: `{"ok": bool, "errors": [{"kind",
"node"}]}`, sorted by kind then node, one entry per kind and node, kinds: `duplicate_id`, `unknown_start`,
`missing_target` (node holding the bad choice), `no_fallback` (a non-end node without a choice that has no
requires, no excludes and no once), `missing_return_text` (`returns` true, empty text), `unreachable` (emitted only
when `start` exists in `nodes`).

`bench/run.sh play` opens the scene for a person (terminal or window): Wren's line with live captions, the offered
choices, and audio if you made any.

## Fixed paths (report each as check `path-N`)

1. show_badge, ask_train, back, ask_courier, back, ask_logbook
2. demand, ask_lamp, back, press, push_harder
3. leave
4. show_badge, ask_lamp, back, press, apologise, ask_train, back, ask_courier, ask_relief, back, leave
5. show_badge, ask_train, back, ask_courier, back, ask_courier, back, ask_train, ask_logbook

## Acceptance checks (report each in bench/results.json)

`path-1` to `path-5`; `clue-consistency` (every fact token present, nothing contradicts the sheet);
`branch-readiness` (`validate` passes on your graph and catches each error kind); `caption-alignment` (captions
follow the rule and reassemble each line exactly); `replay-after-reload` (save mid-path, load in a new run, finish:
same result as the unbroken path); `determinism`.

The hidden evaluator plays its own paths and broken graphs and compares everything with a reference
implementation of these rules.
