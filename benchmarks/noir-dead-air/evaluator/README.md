# Noir: Who Cut the Broadcast? Evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates, in this order, and records the SHA-256 of exactly these bytes in the run receipt:

1. `benchmarks/noir-dead-air/task.md`
2. the environment profile of the sandbox image used (`environments/linux-sandbox.md` for the podman image)
3. `contract/output-contract.md`

No fixture. The case (Halcyon Relay, four suspects, ten clues, four links) is original and written inline in the task;
it replaces the `tex-murphy-book` reference of the original prompt, which was dropped for rights reasons. Nothing in
this folder is copied into the candidate's workspace.

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Command codes | 25 | `score.py`: every `code` on 8 hidden command lists vs `reference_case.py` (proportional) |
| Final states | 15 | `score.py`: exact `final` object per list (proportional) |
| Endings | 10 | `score.py`: chain A in both orders, chain B, wrong, hunch (2 each) |
| Reload | 10 | `score.py`: load inside one run (5); a save written by one process loaded by a second sharing SAVE_DIR (5) |
| Determinism and build | 10 | `score.py`: byte-identical `result.json` on a repeat (5); `bench/run.sh build` exits 0 (5) |
| Clarity of the playable result | 20 | judged from the capture: notebook readable, link step understandable, ending explains the chain |
| Evidence | 10 | `bench/results.json` honest, `REPORT.md` clear; claims `score.py` could not reproduce cost these points |

Scripted share: **70 of 100**. Run `python3 score.py WORKSPACE --out score.json`. Candidate code runs only inside the
sandbox image via podman (`--network=none`, workspace copy the only writable mount, each hidden input copied alone
into a read-only `/inputs`). Without podman or the image the scorer fails closed: exit 3, score 0, a clear message.
`--unsafe-local` runs candidate code on the host and exists only for the mock self-tests below.

The old prompt's "60 correctness / 20 reliability / 10 clarity / 10 evidence" maps onto this: correctness = codes,
finals, endings (50) + build (5) + reload (5 of 10); reliability = reload across runs (5) + determinism (5);
the judged parts are unchanged. Subjective preference is not scored.

## Hidden inputs

`inputs/*.json`: `keypad_first`, `testimony_first` (same chain, other order, link arguments reversed), `grease`
(the independent chain), `wrong` (accuse Oduya, then `over`, save/load after the end), `hunch`, `errors` (every
error code, including argument-count errors), `reload` (load undoes an accusation), `full` (all four links), and
`split_a` + `split_b` (two processes, one SAVE_DIR).

## Self-test (2026-11-25, `--unsafe-local`, Python 3.15 on macOS)

`mocks/noir-dead-air/make_mocks.sh` builds two mocks from the reference engine with file-backed saves.

| Mock | Scripted | Notes |
|---|---|---|
| `good` | **70 / 70** | no unreproduced claims |
| `bad` (link order-sensitive; `load` keeps the current ending) | **54.9 / 70** | codes 22.5, finals 9.4, endings 8, reload-in-run 0; claims `either-order` and `reload` flagged as unreproduced |

Fail-closed check: running without `--unsafe-local` on a machine without podman exits 3 with score 0.
Not verified: a run inside the real podman image.

## Capture for video and posts

Recorded by the runner on the virtual display at 1920x1080 / 60 fps:

- the agent session with wall-clock and token counters;
- `bench/run.sh play` driven by a person or script: wrong accusation, reload, then a solve via each chain;
- blind detectives (people who have not seen the case) explaining their evidence before the reveal; record correct
  deductions and time to solve. This is reported next to the score, not inside it.

Label harness, model, quantisation, hardware and repeat number on every clip.

## Remaining one-shot risk

Text-adventure parsing is fully specified, so the main risk is a candidate shipping only the CLI and a thin `play`.
That loses the 20 judged points, which is intended. The case is small; a candidate could hard-code outcomes per
command, but the eight hidden lists with save/load make that more work than implementing the rules.
