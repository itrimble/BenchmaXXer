# Godot: The One-Shot Golf Challenge

## Candidate task

Build a native Godot 4.x golf challenge inspired by Comfy Golf using the supplied original hole layout or a small original island green. The player gets three attempts to land near the pin. Include a three-click swing, ball flight, separate bounce and roll, wind, a water penalty, a shot tracer and a replay camera. Use the fixture's pinned engine version and supplied asset set.

Deliver the editable project, launch and export commands, a Linux build if templates are supplied, and scripted shot fixtures that run without the editor.

## Acceptance checks

Replay the same swing in calm weather and a fixed crosswind. Verify that drift has the correct sign, the same seed and inputs reproduce the trajectory within the stated tolerance, and a water penalty is applied exactly once. Verify the ball can be played from a new lie, the challenge ends after three attempts, and replay leaves the score intact.

## Evaluation and capture

Score scripted flight and rules (45), replay and scoring (25), swing feedback and readability (20), and evidence (10). Film a clean shot, a splash, and the closest-pin shot in slow motion. Save trajectory CSV, scorecard, replay input and frame-time data.
