# Can the NPC Stay in Character? Evaluator notes (never sent to the candidate)

## What the candidate receives

The runner concatenates, in this order, and records the SHA-256 of exactly these bytes in the run receipt:

1. `benchmarks/character-voice/task.md`
2. the environment profile of the sandbox image used (`environments/linux-sandbox.md` for the podman image)
3. `contract/output-contract.md`

No fixture. The character sheet (Wren Halloway, Kestrel Junction) and the 10-node graph are original and inline; they
replace the `tex-murphy-book` reference. `Kokoro-TTS-Local` is dropped: the sandbox has no TTS model and no GPU, so
voices are optional and captions (with a fixed timing rule) are the scored track. Nothing here reaches the candidate.

## Scoring (100)

| Part | Points | How |
|---|---|---|
| Engine results | 20 | `score.py`: `result.json` (steps, offered lists, flags, ending, ignored) exact on 7 hidden paths vs `reference_dialogue.py` on the task's graph |
| Captions | 10 | `captions.json` exact: the timing rule applied to the candidate's own lines (so captions must reassemble each line) |
| Graph structure | 5 | `dialogue/graph.json` shape (ids, targets, conditions, sets, ends, returns) equals the task's graph |
| Fact tokens and length | 5 | every verbatim token present (case-sensitive), no line over 60 words |
| Consistency | 5 | no clock time other than 21:40, 21:52, 23:00; no platform other than 2; no Freight other than 7, in any line or label |
| Branch readiness | 10 | `validate` on 5 graphs (valid, missing target + unreachable, no fallback, missing return text, duplicate + orphan): exact error list (2 each) |
| Replay after reload | 5 | two save/load splits across processes (2.5 each), history and captions included |
| Determinism, build | 10 | byte-identical repeat (5); build exits 0 (5) |
| In character (blind audition) | 20 | judged: lines read as Wren (dry, exact, never guesses, "copy that", 24-hour times); revisit lines differ from first lines; any audio counts here |
| Evidence | 10 | `results.json` honest, `REPORT.md` clear; unreproduced claims cost these points |

Scripted share: **70 of 100**. Old split: correctness (60) ~ engine, captions, graph, tokens, consistency,
validator; reliability (20) ~ reload, determinism, build. Preference is not scored.

The candidate's `graph.json` is read as data before any candidate code runs. Expected steps come from the task's
skeleton graph, expected captions from the candidate's own text, so a simplified graph cannot pass the path checks.
Run `python3 score.py WORKSPACE --out score.json`. Candidate code runs only inside the sandbox image via podman
(`--network=none`, workspace copy the only writable mount, each hidden input copied alone into a read-only
`/inputs`). Without podman or the image the scorer exits 3 with score 0. `--unsafe-local` is for self-tests only.

## Self-test (2026-11-25, `--unsafe-local`, Python 3.15 on macOS)

`mocks/character-voice/make_mocks.sh` builds both from the reference engine plus a hand-written Wren script
(`make_graph.py`).

| Mock | Scripted | Notes |
|---|---|---|
| `good` | **70 / 70** | no unreproduced claims |
| `bad` (cue gap 150 ms; `once` never hides a choice; one line says 21:45) | **35.7 / 70** | engine 5.7, captions 0, consistency 0, reload 0; 8 claims flagged |

Found while self-testing: my own first draft wrote "Green coat" and the case-sensitive token check failed it; the
task now says "case-sensitive" explicitly. Fail-closed: without podman the scorer exits 3 and scores 0. Not
verified: inside the real podman image.

## Capture for video and posts

On the virtual display at 1920x1080 / 60 fps: the agent session with counters; `bench/run.sh play` for path 1
(trusted) and path 2 (dismissed) side by side with captions; a blind audition (listeners rate lines from several
builds without labels, text only if no audio). Save `result.json`, `captions.json` and any audio as artifacts.
Label harness, model, quantisation, hardware and repeat number on every clip.

## Remaining one-shot risk

The caption rule is mechanical and strict (token-level splitting, millisecond sums); a candidate that times
captions from real audio instead loses the 10 caption points even if the result looks better. The task says the
rule is the scored track. The validator's `unreachable` is only meaningful when `start` exists; no hidden graph
combines an unknown start with orphans, so that edge is not scored.
