# The Last Shift

Build an original, playable single-player first-person sci-fi shooter. Thirty years after the surface was sealed, an underground city rations breathable air. You are a maintenance worker trying to reach the central air plant before your district is cut off. Use original or supplied cleared assets. Take the engine and starting commit from the run configuration. If the workspace is empty, use a local Three.js/TypeScript browser build with a reproducible launch command. Use fictional weapons and machinery.

## Playable route

- Start with a five-minute maintenance-station escape that teaches movement, aiming, firing, interaction, and checkpoint recovery through play. Provide keyboard/mouse and controller inputs, rebinding or input settings, restart, and subtitles.
- Cross a contested station with three viable approaches: fight fictional drones, slip through a service lane, or reroute power. Let the player switch off normal lighting mid-encounter. Emergency lights, bulkheads, patrols, and audio respond coherently. Restore power from an accessible position.
- Navigate a multi-level stairwell and identify drone position by sound. Closed bulkheads attenuate sound. Drones visibly adapt after repeated bolt distractions and still offer a readable opening.
- Ride a moving maintenance train, traverse cars, and reach a platform during braking. Provide predictable motion and a recoverable miss. In the next room, a valve raises the water and changes available routes. Both valve states must be playable.
- Decide whether the last spare air tank goes to the clinic or transit crew. Show a consequence at both places on return and after reload. Dispatch lies about a platform. Give players independently readable clues in a maintenance log, station clock, and witness dialogue.
- Reach the air plant before a readable ten-minute gameplay deadline. Face an excavation rig whose phases can be understood and beaten using conspicuously signaled fictional room machinery. Allow retry from a stable checkpoint.
- Make the underground city legible without HUD waypoints using signs, light, PA announcements, workspaces and homes. Provide optional hints and separate them from the scored no-HUD run. Preserve the starter sketch's cross-floor sightline and hidden shortcut when a sketch fixture is supplied. Include an adaptive score for quiet, detection, and recovery.

## Replay and maintenance tracks

- Provide a district generator with a visible seed, a deterministic layout signature, and a walkability check. Run seeds 1 through 20 and show the least readable passing layout in the showcase. Generated districts can be launched separately from the campaign.
- Save position, inventory, choice, objective state and breaker state. Supply a versioned save and a compatible level update. Resume the old save after installing the update.
- If the run provides the seeded repair branch, reproduce and repair all three regressions: lost blackout state on reload, drone detection through visibility-blocking glass, and a reloaded door trapping the player. Otherwise add replay scenarios for these failure modes and label the repair trial untested.
- Supply a five-minute onboarding route and a roughly ten-minute showcase cut. Both must run from the same deliverable.

## Output and verification

Deliver source, launch/build/test commands, a controller map, test results, save fixtures, a seed report, and local playable build. Run acceptance checks for both power states, three station routes, train miss/retry, both water states, both air-tank branches, the clue resolution, boss restart, save migration, and all 20 seeds. Report checks you actually performed. Do not expose evaluator-only fixtures to the candidate.

## Scoring and capture

100 points: launch and complete the campaign (15), input and combat feedback (10), blackout/drone/spatial audio (15), train and flood (10), three routes plus choice and detective clue (15), boss and time pressure (10), checkpoint/migration/repair (10), seed checks (5), readability and adaptive audio (10). A build that cannot launch or is impossible to finish is ineligible for the ranked showcase. Report blind preference separately. Capture cold launch, an uninterrupted no-HUD run, a blackout before/after, headphones-on sound test, train and flood clips, both air-tank outcomes, boss retry, the three repair replays, and a save migration. Record frame-time percentiles on the fixed route without capture overhead in the scored pass.
