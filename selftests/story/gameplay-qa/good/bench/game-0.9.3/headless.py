#!/usr/bin/env python3
"""Run a replay without a display. Interface (keep it unchanged):

    python3 game/headless.py REPLAY.json TRACE.jsonl

Writes one JSON state per line (tick 0 = start, then one line per input tick) and prints the final state.
Exit 0 on success, 2 if the replay cannot be run (bad JSON, unknown level, bad input entry).
"""
import json
import sys

from sim import Game, expand


def main():
    if len(sys.argv) != 3:
        print("usage: headless.py REPLAY.json TRACE.jsonl", file=sys.stderr)
        return 2
    try:
        replay = json.load(open(sys.argv[1]))
        game = Game(replay["level"])
        ticks = expand(replay["inputs"])
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    with open(sys.argv[2], "w") as trace:
        trace.write(json.dumps(game.state(), sort_keys=True) + "\n")
        for keys in ticks:
            game.step(keys)
            trace.write(json.dumps(game.state(), sort_keys=True) + "\n")
    print(json.dumps(game.state(), sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
