#!/usr/bin/env python3
"""Terminal viewer for Vault Runner. Live: python3 game/play.py   Replay: python3 game/play.py REPLAY.json
Live keys: a/d move, w jump, space dash, q quit. One tick per frame at 30 fps."""
import curses
import json
import sys
import time

from sim import TILE, Game, expand, tiles_under


def draw(scr, g, note):
    scr.erase()
    for ty, row in enumerate(g.level.rows):
        line = "".join(" " if (ch == "D" and g.door_open) or (ch == "k" and g.has_key) or ch == "P" else ch
                       for ch in row).replace(".", " ")
        scr.addstr(ty, 0, line)
    for tx, ty in set(tiles_under(g.x, g.y)):
        scr.addstr(ty, tx, "@")
    s = g.state()
    scr.addstr(len(g.level.rows) + 1, 0, f"t={s['t']} x={s['x']} y={s['y']} key={s['has_key']} door={s['door_open']} "
               f"done={s['complete']}  {note}")
    scr.refresh()


def main(scr):
    curses.curs_set(0)
    scr.nodelay(True)
    if len(sys.argv) > 1:
        replay = json.load(open(sys.argv[1]))
        g = Game(replay["level"])
        for keys in expand(replay["inputs"]):
            g.step(keys)
            draw(scr, g, f"replay {sys.argv[1]}  keys={keys!r}")
            time.sleep(1 / 30)
        scr.nodelay(False)
        scr.addstr(len(g.level.rows) + 2, 0, "end of replay, press a key")
        scr.getch()
        return
    g = Game("vault")
    held = {}
    while True:
        ch = scr.getch()
        while ch != -1:
            if ch == ord("q"):
                return
            held[ch] = 4                    # terminals have no key-up events: a key counts as held for 4 frames
            ch = scr.getch()
        keys = "".join(k for c, k in ((ord("a"), "L"), (ord("d"), "R"), (ord("w"), "J"), (ord(" "), "D")) if held.get(c))
        held = {c: n - 1 for c, n in held.items() if n > 1}
        g.step(keys)
        draw(scr, g, "a/d move, w jump, space dash, q quit")
        time.sleep(1 / 30)


if __name__ == "__main__":
    curses.wrapper(main)
