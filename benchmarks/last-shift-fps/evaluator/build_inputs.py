#!/usr/bin/env python3
"""Writes the hidden inputs for the Last Shift core tier into inputs/ (evaluator-only). Re-run after editing."""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent / "inputs"

LEVEL_A = {"rev": 2, "remap": {"1": [1, 0]}, "grid": [
    "######################",
    "#S....#.........#...E#",
    "#.....D.........G....#",
    "#.....#.........#....#",
    "###.###.........F....#",
    "#T....#####L#####....#",
    "#.....#.........#....#",
    "#~~~~~D.....T...D....#",
    "#.....#.........#....#",
    "#^^^^^#..V......######",
    "#.....D.........D....#",
    "######################"],
    "drones": [{"id": "d1", "x": 11, "y": 2}, {"id": "d2", "x": 19, "y": 2}, {"id": "d3", "x": 19, "y": 4}]}

LEVEL_B = {"rev": 3, "remap": {"1": [2, 1], "2": [0, 1]}, "grid": [
    "########################",
    "#......#.......#.......#",
    "#..S...D...T...L...E...#",
    "#......#.......#.......#",
    "####.#######F###.#######",
    "#~~~~~~~~#.....#.......#",
    "#........D..V..D...T...#",
    "#^^^^^^^^#.....#.......#",
    "########################"],
    "drones": [{"id": "east", "x": 20, "y": 6}, {"id": "hall", "x": 12, "y": 1}]}

SIM = {
    "power": (LEVEL_A, [
        {"do": "goto", "x": 1, "y": 5}, {"do": "breaker", "state": "open"}, {"do": "door", "x": 6, "y": 2},
        {"do": "wait", "s": 30}, {"do": "breaker", "state": "open"}, {"do": "wait", "s": 60},
        {"do": "move", "dir": "N"}, {"do": "breaker", "state": "closed"}, {"do": "wait", "s": 10},
        {"do": "goto", "x": 5, "y": 2}, {"do": "door", "x": 6, "y": 2}, {"do": "goto", "x": 7, "y": 2},
        {"do": "wait", "s": 9}, {"do": "goto", "x": 1, "y": 5}, {"do": "breaker", "state": "open"},
        {"do": "goto", "x": 7, "y": 2}, {"do": "move", "dir": "W"}, {"do": "wait", "s": 70},
        {"do": "goto", "x": 7, "y": 2}, {"do": "move", "dir": "E"}, {"do": "goto", "x": 9, "y": 2}]),
    "doors-water": (LEVEL_A, [
        {"do": "goto", "x": 5, "y": 2}, {"do": "door", "x": 6, "y": 2}, {"do": "goto", "x": 11, "y": 4},
        {"do": "door", "x": 11, "y": 5}, {"do": "goto", "x": 1, "y": 5}, {"do": "breaker", "state": "open"},
        {"do": "breaker", "state": "closed"}, {"do": "goto", "x": 11, "y": 4}, {"do": "door", "x": 11, "y": 5},
        {"do": "move", "dir": "S"}, {"do": "door", "x": 11, "y": 5}, {"do": "goto", "x": 9, "y": 9},
        {"do": "valve"}, {"do": "goto", "x": 3, "y": 8}, {"do": "goto", "x": 7, "y": 7},
        {"do": "door", "x": 6, "y": 7}, {"do": "goto", "x": 7, "y": 10}, {"do": "door", "x": 6, "y": 10},
        {"do": "goto", "x": 3, "y": 8}, {"do": "goto", "x": 3, "y": 6}, {"do": "valve"},
        {"do": "goto", "x": 9, "y": 9}, {"do": "valve"}, {"do": "goto", "x": 7, "y": 7},
        {"do": "door", "x": 6, "y": 7}, {"do": "goto", "x": 3, "y": 6}, {"do": "goto", "x": 3, "y": 8}]),
    "bolts": (LEVEL_A, [
        {"do": "goto", "x": 5, "y": 2}, {"do": "door", "x": 6, "y": 2}, {"do": "bolt", "x": 12, "y": 3},
        {"do": "goto", "x": 9, "y": 3}, {"do": "wait", "s": 3}, {"do": "move", "dir": "W"},
        {"do": "move", "dir": "W"}, {"do": "wait", "s": 10}, {"do": "bolt", "x": 13, "y": 1},
        {"do": "goto", "x": 9, "y": 4}, {"do": "bolt", "x": 8, "y": 3}, {"do": "wait", "s": 1},
        {"do": "move", "dir": "E"}, {"do": "bolt", "x": 10, "y": 3}, {"do": "goto", "x": 3, "y": 2}]),
    "choice": (LEVEL_A, [
        {"do": "choose", "to": "clinic"}, {"do": "save", "slot": "after-choice"}, {"do": "choose", "to": "transit"},
        {"do": "save", "slot": "Bad Slot"}, {"do": "load", "slot": "before"}, {"do": "goto", "x": 1, "y": 5},
        {"do": "breaker", "state": "open"}, {"do": "breaker", "state": "closed"}, {"do": "save", "slot": "t1"},
        {"do": "goto", "x": 17, "y": 7}, {"do": "goto", "x": 5, "y": 2}, {"do": "door", "x": 6, "y": 2},
        {"do": "goto", "x": 11, "y": 4}, {"do": "door", "x": 11, "y": 5}, {"do": "goto", "x": 15, "y": 7},
        {"do": "door", "x": 16, "y": 7}, {"do": "goto", "x": 20, "y": 1}, {"do": "load", "slot": "after-choice"},
        {"do": "load", "slot": "t1"}, {"do": "choose", "to": "transit"}]),
    "invalid": (LEVEL_B, [
        {"do": "dance"}, {"do": "move", "dir": "up"}, {"do": "goto", "x": 20, "y": 2}, {"do": "valve"},
        {"do": "bolt", "x": 20, "y": 6}, {"do": "bolt", "x": 3, "y": 1}, {"do": "bolt", "x": 3, "y": 1},
        {"do": "bolt", "x": 3, "y": 1}, {"do": "bolt", "x": 3, "y": 1}, {"do": "wait", "s": -4},
        {"do": "load", "slot": "nope"}, {"do": "door", "x": 5, "y": 5}, {"do": "door", "x": 7, "y": 2},
        {"do": "goto", "x": 6, "y": 2}, {"do": "door", "x": 7, "y": 2}, {"do": "move", "dir": "E"},
        {"do": "door", "x": 7, "y": 2}, {"do": "breaker", "state": "half"}]),
    "inline-v1": (LEVEL_B, [
        {"do": "load_inline", "save": {"version": 1, "level_rev": 1, "t": 40, "pos": [9, 1], "bolts": 1,
                                        "tank": "transit", "lights": "emergency", "doors_open": [[5, 1], [13, 1]],
                                        "flooded": False, "terminal_used": True}},
        {"do": "wait", "s": 5}, {"do": "goto", "x": 11, "y": 2}, {"do": "breaker", "state": "closed"},
        {"do": "door", "x": 15, "y": 2}, {"do": "goto", "x": 19, "y": 2},
        {"do": "load_inline", "save": {"version": 4, "level_rev": 3}},
        {"do": "load_inline", "save": {"version": 1, "level_rev": 9, "t": 1, "pos": [1, 1], "bolts": 0, "tank": "held",
                                        "lights": "on", "doors_open": [], "flooded": True}},
        {"do": "load_inline", "save": {"version": 2, "format": "last-shift-save", "level_rev": 2, "time_s": 7,
                                        "player": [2, 5], "bolts": 2, "air_tank": True, "breaker": "closed",
                                        "battery": 150, "water": "high", "doors_open": ["7,1"], "choice": None,
                                        "flags": {"terminal_used": False, "reached_exit": False},
                                        "drones": {"ghost": {"state": "alert", "timer": 3, "distractions": 0}},
                                        "detections": 2}},
        {"do": "wait", "s": 2}]),
    # regression scenarios from the original brief, scored all-or-nothing
    "reg-blackout-reload": (LEVEL_A, [
        {"do": "goto", "x": 1, "y": 5}, {"do": "breaker", "state": "open"}, {"do": "wait", "s": 20},
        {"do": "save", "slot": "dark"}, {"do": "breaker", "state": "closed"}, {"do": "wait", "s": 5},
        {"do": "load", "slot": "dark"}, {"do": "wait", "s": 1}, {"do": "wait", "s": 70},
        {"do": "save", "slot": "dark2"}, {"do": "breaker", "state": "closed"}, {"do": "load", "slot": "dark2"}]),
    "reg-glass-sight": (LEVEL_A, [
        {"do": "goto", "x": 5, "y": 2}, {"do": "door", "x": 6, "y": 2}, {"do": "bolt", "x": 11, "y": 4},
        {"do": "goto", "x": 13, "y": 4}, {"do": "goto", "x": 13, "y": 3}, {"do": "goto", "x": 13, "y": 2},
        {"do": "goto", "x": 7, "y": 1}, {"do": "wait", "s": 10}, {"do": "goto", "x": 14, "y": 4},
        {"do": "goto", "x": 14, "y": 1}]),
    "reg-door-reload": (LEVEL_A, [
        {"do": "goto", "x": 5, "y": 2}, {"do": "door", "x": 6, "y": 2}, {"do": "move", "dir": "E"},
        {"do": "save", "slot": "ondoor"}, {"do": "door", "x": 6, "y": 2}, {"do": "move", "dir": "W"},
        {"do": "door", "x": 6, "y": 2}, {"do": "load", "slot": "ondoor"}, {"do": "move", "dir": "W"},
        {"do": "load_inline", "save": {"version": 2, "format": "last-shift-save", "level_rev": 2, "time_s": 99,
                                        "player": [16, 7], "bolts": 1, "air_tank": False, "breaker": "open",
                                        "battery": 0, "water": "low", "doors_open": [], "choice": "clinic",
                                        "flags": {"terminal_used": True, "reached_exit": False},
                                        "drones": {}, "detections": 0}},
        {"do": "move", "dir": "E"},
        {"do": "load_inline", "save": {"version": 1, "level_rev": 1, "t": 5, "pos": [0, 9], "bolts": 3,
                                        "tank": "held", "lights": "on", "doors_open": [], "flooded": True}}]),
}

MIGRATE = {
    "m1-same-rev": {"save": {"version": 1, "level_rev": 2, "t": 300, "pos": [12, 7], "bolts": 2, "tank": "clinic",
                             "lights": "dark", "doors_open": [[6, 2], [11, 5]], "flooded": False,
                             "terminal_used": True}, "level": LEVEL_A},
    "m2-remap": {"save": {"version": 1, "level_rev": 1, "t": 12, "pos": [8, 6], "bolts": 3, "tank": "held",
                          "lights": "on", "doors_open": [[5, 1], [13, 1], [3, 3]], "flooded": False},
                 "level": LEVEL_B},
    "m3-on-door": {"save": {"version": 1, "level_rev": 2, "t": 50, "pos": [9, 5], "bolts": 0, "tank": "transit",
                            "lights": "emergency", "doors_open": [], "flooded": True, "terminal_used": False},
                   "level": LEVEL_B},
    "m4-drowned": {"save": {"version": 1, "level_rev": 1, "t": 8, "pos": [1, 7], "bolts": 1, "tank": "held",
                            "lights": "on", "doors_open": [[7, 6], [5, 7]], "flooded": True}, "level": LEVEL_A},
    "m5-v2": {"save": {"version": 2, "format": "last-shift-save", "level_rev": 3, "time_s": 61, "player": [19, 6],
                       "bolts": 2, "air_tank": False, "breaker": "open", "battery": 33, "water": "low",
                       "doors_open": ["15,6", "15,2", "1,1"], "choice": "transit",
                       "flags": {"terminal_used": True, "reached_exit": False},
                       "drones": {"east": {"state": "distracted", "timer": 2, "distractions": 3},
                                  "zz": {"state": "idle", "timer": 0, "distractions": 0}}, "detections": 4},
              "level": LEVEL_B},
    "m6-future": {"save": {"version": 3, "level_rev": 3}, "level": LEVEL_B},
    "m7-missing": {"save": {"version": 1, "level_rev": 1, "t": 8, "bolts": 1, "tank": "held", "lights": "on",
                            "doors_open": [], "flooded": False}, "level": LEVEL_A},
    "m8-no-remap": {"save": {"version": 1, "level_rev": 7, "t": 8, "pos": [1, 1], "bolts": 1, "tank": "held",
                             "lights": "on", "doors_open": [], "flooded": False}, "level": LEVEL_A},
}

WALK = {
    "w1-open": ["#######", "#S..TE#", "#..T..#", "#######"],
    "w2-walled-exit": ["#########", "#S.T.#E.#", "#.T..#..#", "#########"],
    "w3-frosted-terminal": ["#########", "#S..F.T.#", "#.T.#...#", "#..E#####", "#########"],
    "w4-locked-ok": ["##########", "#S.T#....#", "#...L..E.#", "##########"],
    "w5-locked-loop": ["##########", "#S..L..T.#", "#...#..E.#", "##########"],
    "w6-water-low": ["#########", "#S.~~~T.#", "#####~###", "#T...~.E#", "#########"],
    "w7-raised": ["#########", "#S.T^^.E#", "#########"],
    "w8-diagonal": ["#######", "#S.#..#", "#.T.#E#", "#######"],
    "w9-glass-door": ["###########", "#S.T.D.G.E#", "#.T..######", "###########"],
    "w10-bad-rows": ["#####", "#S.E#", "####"],
    "w11-two-starts": ["######", "#S.SE#", "######"],
    "w12-unknown": ["######", "#S.?E#", "######"],
}

HIDDEN_SEEDS = [21, 77, 1000, 65535, 4294967295]


def main():
    OUT.mkdir(exist_ok=True)
    for f in OUT.glob("*.json"):
        f.unlink()
    for k, (lvl, ev) in SIM.items():
        (OUT / f"sim-{k}.json").write_text(json.dumps({"level": lvl, "events": ev}))
    for k, v in MIGRATE.items():
        (OUT / f"migrate-{k}.json").write_text(json.dumps(v))
    for k, g in WALK.items():
        (OUT / f"walk-{k}.json").write_text(json.dumps({"grid": g}))
    (OUT / "seeds.json").write_text(json.dumps({"public": list(range(1, 21)), "hidden": HIDDEN_SEEDS}))
    print(f"wrote {len(list(OUT.glob('*.json')))} files to {OUT}")


if __name__ == "__main__":
    main()
