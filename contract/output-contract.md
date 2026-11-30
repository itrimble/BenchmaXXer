## Output contract (every benchmark)

You get one prompt and no follow-up questions. Make reasonable decisions, write them down in `bench/REPORT.md`,
and keep going. Work only inside the workspace you were started in.

How to work:

1. **Deliverables first.** Before anything else, create `bench/run.sh` with every subcommand the task names (a stub
   that prints "not implemented" and exits 1 is fine), `bench/results.json` with every acceptance check `untested`,
   and `bench/REPORT.md`. Then build the scored, scripted interface; the playable or stretch parts come after it works.
2. **Check against the spec.** Run each scored subcommand on a small input written from the task's examples and
   compare the output with the task's description field by field: every field present, names, types, number and
   string formats, sort orders, exit codes. After your last change, rerun `bench/run.sh build` and `bench/run.sh test`
   from a clean copy (keep `test` in its own build directory such as `build-test/` so it never wipes `build/`). Most
   lost points are format slips or unverified late edits.
3. **No loops.** If the same error comes back twice, change approach (simplify, or test a smaller piece) instead of
   repeating the fix. After three failed attempts at one item, record it as `blocked` with the error and move on.
4. **Never block your shell.** Anything that opens a window or serves forever (`bench/run.sh play`, a game, a web
   server) runs with a time limit, e.g. `timeout 20 bench/run.sh play`, or in the background with its output logged.
5. **Do not stop early.** The workspace is scored as it is at the end. While time remains and a scored check is
   unbuilt, keep working on it; nobody will answer questions or continue the work for you.

Leave these in the workspace when you finish:

- `bench/run.sh` — executable, `bash`, no interactive prompts. Subcommands:
  - `bench/run.sh build` — build everything from a clean checkout (no network). Exit 0 on success.
  - `bench/run.sh test` — run your own automated tests. Exit 0 only if they pass.
  - `bench/run.sh play` — launch the playable or runnable result for a person (windowed; a display is provided).
  - any extra subcommands the task defines (they are part of the task's acceptance checks).
- `bench/results.json` — your own verification, one entry per acceptance check in the task:
  `{"checks": [{"id": "...", "status": "pass|fail|blocked|untested", "evidence": "path or command", "note": "..."}]}`.
  Report what you actually ran. `blocked` and `untested` are honest answers and score better than a false `pass`.
- `bench/REPORT.md` — what you built, how to run it, decisions you made where the task left room, known
  limitations, and anything you could not finish.

Formats the evaluator checks strictly:

- Scored JSON is compared as whole objects: exactly the keys the task shows, no extra keys, and the types shown
  (integers as `3`, booleans as `true`, `null` where the task says null). Lists keep the order the task gives;
  numbers, and `"x,y"` strings, sort numerically, never as text.
- A browser hook (`dist/index.html#bench=<base64url>`) is opened from `file://` by headless Chromium with a fixed
  virtual-time budget and an unpadded base64url fragment. Use classic scripts (no ES-module imports, no `fetch` of
  local files), compute synchronously on load without starting `requestAnimationFrame`/`setInterval` timers, and write
  the result as soon as the page loads.

The evaluator copies your workspace into a clean machine of the same image and runs its own hidden inputs through
these commands: `bash bench/run.sh ...` from the workspace root, no network, limited CPU and memory, input files
read-only in another folder, paths that may arrive absolute (`/inputs/...`) or relative to the workspace root
(`.bench-out/...` — resolve them in `bench/run.sh` before passing them to binaries, since exported Godot builds resolve
relative `FileAccess` paths differently), output folders (and their parents) that may not exist yet (`mkdir -p` them;
for an `OUT.json` file argument use `mkdir -p "$(dirname "$OUT")"` and never pre-create the file before validating
inputs that should exit non-zero without writing output), a time limit of one to a few minutes per command, and
headless subcommands sometimes with `DISPLAY` unset (they must never wait for a window or a key). The copy can leave
out `.git`, `node_modules`, `.bench-out`, engine caches such as `.godot` and any folder named `build`, so
`bench/run.sh build` must recreate everything offline (for example `npm install --offline`, `godot --headless --import`,
a fresh CMake build). Each command runs in a fresh container: only the workspace carries over between them, so never
leave anything a later command needs in `/tmp`.
Your `results.json` is compared with what it observes; claims it cannot reproduce cost points.
Keep generated output out of the source tree unless the task asks for it. Do not modify anything outside the
workspace and do not try to reach the network.
