# Kanban: Run My Actual Shoot

Build a local Kanban board for the shoot schedule below: a web page served from your own small local server
(Node or Python, no packages that are not already in the sandbox). Card create, edit and delete; move cards by drag
and by keyboard; reorder columns; search and label filter; keyboard shortcuts; and everything survives a reload.
The same rules must be scriptable without a browser.

## The schedule (seed board)

A two-day shoot for an invented short film, *Low Tide at Gull Point*. Columns, in order: `prep` "Prep", `shoot`
"Shoot day", `post` "Post", `done` "Done". Labels (this order is canonical): `cast`, `gear`, `location`, `permit`,
`urgent`.

| id | column | title | labels | notes |
|---|---|---|---|---|
| c1 | prep | Confirm pier permit with harbour office | permit, urgent | Office shuts Friday 16:00 |
| c2 | prep | Book tide-safe call time | location | Low tide 06:40 on day 1 |
| c3 | prep | Fit wetsuit for Ana | cast | |
| c4 | prep | Charge six camera batteries | gear | |
| c5 | shoot | Scene 4: rowboat at dawn | cast, location | Needs flat water |
| c6 | shoot | Scene 7: lighthouse stairs | location | Caretaker has the keys |
| c7 | shoot | Drone plate of the bay | gear, permit | Ceiling 120 m |
| c8 | post | Sync day 1 dailies | gear | |
| c9 | post | Temp score for the rowboat scene | | Try library cue 12 |
| c10 | done | Cast read-through | cast | |
| c11 | done | Scout Gull Point | location | |
| c12 | done | Insurance certificate | permit | |

## Board file and rules

The board lives in `STATE_DIR/board.json`; if it is missing, start from the seed and write it:
`{"columns": [{"id": "prep", "title": "Prep", "cards": [{"id": "c1", "title": "...", "labels": ["permit",
"urgent"], "notes": "..."}]}], "next_id": 13}`. Empty notes are `""`. `board.json` and every result have exactly the
keys shown, no others (`"..."` stands for text).

Operations (JSON objects). Each returns a result; a failed operation changes nothing.

- `{"op": "create", "column": C, "title": T, "labels": [...], "notes": N, "index": I}`: labels, notes, index
  optional. New id is `"c" + next_id`, then next_id + 1 (ids are never reused). Result `{"ok": true, "id": "c13"}`.
- `{"op": "update", "id": X, "title"?, "labels"?, "notes"?}`: replaces only the given fields.
- `{"op": "delete", "id": X}`.
- `{"op": "move", "id": X, "to": C, "index": I}`: index is the position in the destination after the card is
  taken out; default: the end.
- `{"op": "move_column", "id": C, "index": I}`: index required; position after the column is taken out.
- `{"op": "search", "q": Q, "label": L}`: both optional. Matches cards whose title or notes contain Q (trimmed,
  case-insensitive; empty matches all) and that carry label L. Without `label` there is no label filter; a `label`
  that is not one of the labels above (an empty string included) is `invalid`. Result `{"ok": true, "matches":
  [ids]}` in board order (columns left to right, cards top to bottom).

Successful non-search results are `{"ok": true}`. Indexes are integers clamped to `[0, valid_max]` (negative indexes
clamp to `0`; out-of-range high clamps to the end). Titles are
trimmed and must be 1 to 120 characters. Labels are stored de-duplicated in canonical order.
Errors: `{"ok": false, "error": "not_found"}` for an unknown card or column id (checked first);
`{"ok": false, "error": "invalid"}` for a bad title, an unknown label, a non-integer index, a non-string notes or q,
a missing `index` on `move_column`, or an unknown `op`.

## Interfaces (required, used for scoring)

- `bench/run.sh ops IN.json OUT_DIR STATE_DIR`: IN is `{"ops": [...]}`. Load or seed the board, apply the
  operations in order, write `STATE_DIR/board.json` and `OUT_DIR/result.json`:
  `{"results": [...], "board": <the board after the last operation>}`. Same input, fresh STATE_DIR: byte-identical
  output.
- `bench/run.sh serve PORT STATE_DIR`: create `STATE_DIR` and write the seeded `board.json` on startup if missing (not
  lazily on the first edit), then serve the board at `http://127.0.0.1:PORT/` until killed, using the same rules and the
  same `board.json`. Every change in the page is saved there before the UI shows it as done, so a reload, the CLI, and
  a second browser tab all see it.
- `bench/run.sh play`: start `serve` on a free port with a state folder under your workspace and open Chromium on it.

Page contract (used by automated browser tests):

- each column: `data-testid="column" data-column-id="<id>"`, in board order, and accepts card drops directly on the
  column element; its header `data-testid="column-header"` is focusable (`tabindex="0"`);
- each card: `data-testid="card" data-card-id="<id>"`, focusable (`tabindex="0"`), draggable directly on the card
  element, in column order (no duplicate `[data-testid="card"]` elements outside columns); filtered-out cards are removed
  or `hidden`;
- search box `data-testid="search"`; label filter `data-testid="label-filter"` (a `<select>`, `value=""` = all,
  every other `<option value>` an exact lowercase label id; both apply live within < 250 ms as you type or select, no
  Enter or button);
- with a card focused: Shift+ArrowLeft/Right move it to the end of the neighbouring column, Shift+ArrowUp/Down move
  it one place, Delete deletes it immediately with no confirmation dialog, Enter opens it for editing; focus stays on
  the moved card (restore focus after any async save/re-render);
- with a column header focused: Shift+ArrowLeft/Right move the column one place;
- `/` focuses search; `n` starts a new card in the first column; Escape closes any dialog;
- dragging a card onto a column (or between two cards) moves it there.

## Acceptance checks (report each in bench/results.json)

1. `crud`: create, edit and delete a card, in the page and with `ops`.
2. `move-card`: move a card by drag and by keyboard; positions match the rules.
3. `reorder-column`: move the populated `shoot` column to the first position.
4. `search-filter`: text search and label filter, alone and combined.
5. `reload`: every change above survives a page reload and a server restart.
6. `errors`: each error case returns the right error and changes nothing.
7. `determinism`: the same `ops` input twice gives identical output.

The hidden evaluator runs its own operation lists through `ops` and compares them with a reference implementation,
then drives `serve` with an automated browser using the page contract above.
