# Two Workers vs. One: Deliver the Episode

Build a local batch runner that turns a folder of gameplay captures into posters, short transcodes and captioned
clips, with one or two worker processes, retries, crash recovery and stable artifact IDs. The two "boxes" are
simulated as two local worker processes, each pinned to its own CPU core. It is scored by running your runner on a
hidden job list, killing a worker mid-job, killing the whole runner mid-batch, and checking every output.

## The fixture (`fixture/` in your workspace, read-only)

`cap_01.mp4` … `cap_06.mp4`: 9–20 s each, 1280x720, 30 fps, H.264 + AAC stereo 48 kHz (original test footage).
`jobs.json`: a public job list of 24 jobs. The hidden list has the same format, the same captures and different jobs.

```json
{"jobs": [
  {"id": "j01", "type": "poster", "input": "cap_02.mp4", "at_s": 3.5},
  {"id": "j02", "type": "transcode", "input": "cap_03.mp4", "in_s": 4.3, "out_s": 10.6},
  {"id": "j03", "type": "caption", "input": "cap_01.mp4", "in_s": 1.0, "out_s": 7.0,
   "cues": [{"start_s": 0.3, "end_s": 1.8, "text": "Wave three incoming"}]}]}
```

## Job types

| Type | Output |
|---|---|
| `poster` | PNG, 640x360: the first source frame whose timestamp is at or after `at_s`, scaled |
| `transcode` | MP4: source from `in_s` to `out_s`, 854x480 H.264 (libx264, preset veryfast, CRF 28), AAC 48 kHz stereo; duration `out_s - in_s` within 0.05 s; first frame is the source frame at `in_s` |
| `caption` | as `transcode`, plus a `mov_text` subtitle stream with the `cues` (times are relative to the clip start, text exact) |

Run every ffmpeg with `-threads 1` (and `-filter_threads 1`) so one worker uses one core.

## Artifact IDs and layout

`artifact_id` = the first 16 hex digits of SHA-256 over the UTF-8 bytes of
`canonical_job + "\n" + sha256_hex(input file bytes)`, where `canonical_job` is the job object exactly as given
(including `id`) serialised as JSON with sorted keys, separators `","` and `":"`, no extra whitespace, non-ASCII
characters unescaped (Python: `json.dumps(job, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`). Numbers
keep the form Python writes (`3.0` stays `3.0`); JavaScript's `JSON.stringify` writes `3`, so compute ids with Python.

`OUT_DIR/artifacts/<artifact_id>.png|.mp4`: exactly one file per job and nothing else. Write to `OUT_DIR/tmp/` and
publish with an atomic rename, so a reader never sees a partial file. When the batch ends, `tmp/` is empty or absent.

## Workers

- `--workers N` (1 or 2) starts N worker processes named `w1`, `w2`. Worker *k* pins itself to CPU *k−1*
  (`os.sched_setaffinity` or `taskset`) and runs one job at a time. A coordinator assigns jobs; the order is yours
  (a good order shortens the makespan).
- While alive, each worker writes its own PID (not the coordinator's) to `OUT_DIR/workers/<name>.pid` and runs its
  `ffmpeg` subprocesses in its own process group so killing the worker leaves no orphan `ffmpeg` writing temp files.
- If a worker dies (for example SIGKILL) the coordinator notices within 2 s, stops anything that worker started
  (killing its process group), removes its temp files, retries its job (at most 3 attempts per job) and starts a
  replacement worker with the same name (logging a new `worker_start` event for that worker name). A dead worker's
  half-written output must never be published.
- Re-running the same command with the same `OUT_DIR` resumes: jobs whose artifact already exists are not started
  again (log a `skip`); the rest run. A re-run of a finished batch starts nothing and exits 0.

## Scripted interface (required, used for scoring)

`bench/run.sh batch JOBS.json FIXTURE_DIR OUT_DIR --workers N` runs headless and exits 0 only if every job is done.
It writes, besides the artifacts:

- `OUT_DIR/trace.jsonl`, appended across resumes, one JSON object per line:
  `{"t": <unix seconds, float>, "event": "worker_start|worker_exit|start|done|fail|retry|skip", "job": "j01",
  "worker": "w1", "attempt": 1, "artifact": "<artifact_id>"}` (include the fields that apply to the event). Write
  `start` before a job begins and `done` after its artifact is published; flush each line.
- `OUT_DIR/manifest.json` at the end: `{"workers": N, "makespan_s": <float>, "jobs": [{"id", "artifact_id", "path",
  "status": "done|failed", "attempts", "worker"}]}` (`attempts` is an integer; `worker` is `"w1"` or `"w2"`, not a PID).

`bench/run.sh play` runs the public jobs with two workers and shows the queue draining live for a person (a terminal
view or a local page in Chromium): per-worker current job, done/failed counts, elapsed time.

## Acceptance checks (report each in bench/results.json)

1. `single-mode`: all public jobs valid with one worker.
2. `two-worker-mode`: all public jobs valid with two workers.
3. `stable-ids`: both modes produce the same artifact IDs, matching the formula.
4. `no-duplicates`: one file per job, no partial or temp files, every job `done` exactly once in the trace.
5. `worker-interruption`: SIGKILL `w2` during a job; its job is retried, completes once, the batch finishes.
6. `resume`: kill the whole runner mid-batch, run the same command again; finished jobs are not redone.
7. `makespan`: wall time with two workers vs one (report both, and the CPU count you saw).

The hidden evaluator times both modes itself, kills a worker by the PID in its pid file during that worker's third
job, kills the whole runner after eight jobs are done, and validates every artifact against the source with ffmpeg
(dimensions, codecs, durations, first frame, poster frame, subtitle text and timing).
