# Reactive Arcade: Hear the Combo

Build an original browser rhythm-puzzle arena from an empty workspace: a board of gems where matches, combos and
clears drive a three-layer soundtrack, with a timing calibration panel and a two-minute challenge round. All music
and sound must be synthesised in your code (Web Audio in the game; your own sample generator for export). No
recorded or third-party audio. Plain HTML/CSS/JavaScript; assume no npm packages.

The board design is yours. The music engine below is the specification; the hidden evaluator replays board events
through it and listens to your exported audio.

## The reference schedule

Input: `{"bpm": 120, "duration_ms": 30000, "calibration_ms": 0, "events": [...], "taps": [ms, ...]}`. Events are
`{"t_ms", "type": "match", "size": 3..6}`, `{"t_ms", "type": "combo"|"clear"|"miss"}`, `{"t_ms", "type": "tempo",
"bpm": 60..180}`, `{"t_ms", "type": "mute"|"unmute", "layer": "pulse"|"groove"|"lead"|"cues"}`. Process events in
time order (input order breaks ties). For snapping, bar membership and tempo, use `e = t_ms - 0.5`.

1. Beats: beat 0 is at 0 ms; `beat[i+1] = beat[i] + 60000 / bpm`, summed in double precision. Four beats make a
   bar; bar lines are beats 0, 4, 8... A tempo event takes effect at the first bar line at or after its `e`: the
   gap after that bar line uses the new bpm. If several tempo events reach the same bar line, the last one wins.
   List the beats before `duration_ms`.
2. Cue grid: every listed beat plus the midpoint between each listed beat and the next beat (including the midpoint
   between the last listed beat and the next beat at or after `duration_ms`).
3. Cues: each board event (`match`, `combo`, `clear`, `miss`) snaps to the first grid point at or after its `e`.
   Events snapping to the same point make one cue whose type is the highest of clear > combo > match > miss,
   with `events` = how many merged. Cues at or after `duration_ms` are dropped.
4. Energy E starts at 0. `match` adds size - 2, `combo` +2, `clear` +4, `miss` -3; clamp to 0..8 after each event.
   At each bar line after bar 0: apply all board events with `e` before the line; then, if no `match`, `combo` or
   `clear` had `e` inside the bar that just ended, E -= 1 (not below 0). The new bar's layers are `pulse` always,
   `groove` if E >= 2, `lead` if E >= 5. Bar 0 is pulse only.
5. Mutes take effect at their exact `t_ms`. Muting a muted layer, or unmuting an unmuted one, does nothing. A mute
   still open at the end closes at `duration_ms`.
6. Taps: for each tap, `x = tap - calibration_ms`; find the nearest listed beat (earlier beat on a tie);
   `offset = x - beat`. `|offset| <= 50` is perfect (300 points), `<= 100` good (100), otherwise miss (0).

## Audio export rules

Export 22050 Hz, mono, 16-bit PCM WAV, exactly `round(duration_ms * 22.05)` samples:
`stems/pulse.wav`, `stems/groove.wav`, `stems/lead.wav`, `stems/cues.wav` and `mix.wav`.

- A layer plays in a bar only if the bar lists it. A sound started in a bar may ring at most 250 ms past the bar's
  end; otherwise an inactive layer's stem is exactly 0 (no dither, DC offset or global reverb tail). Every playing,
  unmuted layer must sound continuously/densely enough (e.g., on every beat) that every unmuted span of at least
  200 ms within an active bar has RMS of at least 0.02 of full scale.
- A muted layer is exactly 0 from 20 ms after the mute until the unmute.
- Each unmuted cue is one contiguous sound (no internal silent gaps of 20 ms or more) that starts within 5 ms of the
  cue time with a crisp attack (reaching at least 0.01 of full scale within 20 ms and at least 0.25 peak), and lasts
  40 to 140 ms (60–120 ms is safest at 180 bpm). Everywhere else `cues.wav` is exactly 0. Give each cue type its own
  sound.
- `mix.wav` is the sum of the stems times one constant gain (you may soft-limit peaks).

Use the same engine live in the game, with the calibration panel setting `calibration_ms`.

## Scripted interface (required, used for scoring)

`bench/run.sh export IN.json OUT_DIR` runs headless in Node and writes the five WAVs and `OUT_DIR/schedule.json`:
`{"samples", "beats": [ms], "cues": [{"t_ms", "type", "events"}], "bars": [{"bar", "t_ms", "energy", "layers"}],
"mutes": [{"layer", "from_ms", "to_ms"}] (sorted by from_ms, then layer), "taps": [{"t_ms", "beat", "offset_ms",
"grade"}], "tap_score"}`. Times may be rounded to 0.001 ms. `cues` are sorted by `t_ms`; a bar's `layers` follow the
order pulse, groove, lead; a tap's `beat` is the index of the matched beat in `beats` (not its time) and `t_ms` is
the tap time as given.

Browser hook: `bench/run.sh build` leaves `dist/index.html`, which runs from `file://` with no network. Opened as
`dist/index.html#bench=<base64url of {"cmd": "schedule", "input": {...}}>`, it writes the `schedule.json` object as
the text of `<pre id="bench-result">`, no click needed. Otherwise it is the game.

## Acceptance checks (report each in bench/results.json)

1. `cue-onsets`: your own event replay's exported cues start within 50 ms of the reference schedule.
2. `tempo-transition`: a tempo change mid-round lands on the next bar line, and cues follow the new grid.
3. `mute`: muting each layer silences its stem and the mix contribution, and unmuting restores it.
4. `calibration`: changing `calibration_ms` changes tap grades as specified.
5. `determinism`: the same input twice gives byte-identical `schedule.json` and `mix.wav`.
6. `playable`: `bench/run.sh play` opens the game; the two-minute challenge can be played with sound.

The hidden evaluator replays its own events and checks the schedule (1 ms tolerance) and the WAVs.
