"""Regenerates inputs/ (evaluator-only): 20 generator seeds, daily dates, field-of-view queries and replays on
hidden maps (made by the reference generator plus one hand-made pillar hall), and move strings for the candidate's
own maps."""
import json
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference_sim as R  # noqa: E402

PILLARS = ["#" * 48] + ["#" + "".join("#" if (x % 4 == 2 and y % 3 == 1) or (x == 23 and 3 < y < 20) else "."
                                        for x in range(1, 47)) + "#" for y in range(1, 31)] + ["#" * 48]
PILLARS[2] = PILLARS[2][:3] + "S" + PILLARS[2][4:]
PILLARS[28] = PILLARS[28][:44] + "E" + PILLARS[28][45:]
for (x, y), ch in {(10, 20): "r", (40, 5): "r", (30, 27): "r", (5, 25): "o", (44, 15): "o"}.items():
    PILLARS[y] = PILLARS[y][:x] + ch + PILLARS[y][x + 1:]


def path(tiles, a, b):
    dist = R.bfs(tiles, b)
    out, (x, y) = [], a
    while (x, y) != b:
        for k, (dx, dy) in R.DIRS.items():
            n = (x + dx, y + dy)
            if dist.get(n, 10 ** 9) == dist[(x, y)] - 1:
                out.append(k)
                x, y = n
                break
    return "".join(out)


def bumps(tiles):
    (x, y), = R.find(tiles, "S")
    return "".join(k * 2 for k, (dx, dy) in R.DIRS.items() if tiles[y + dy][x + dx] == "#")


def solve(tiles):
    pos, moves, todo = R.find(tiles, "S")[0], "", R.find(tiles, "r") + R.find(tiles, "o")[:1]
    while todo:
        d = R.bfs(tiles, pos)
        nxt = min(todo, key=lambda c: (d[c], c))
        moves += path(tiles, pos, nxt)
        pos = nxt
        todo.remove(nxt)
    return moves + path(tiles, pos, R.find(tiles, "E")[0])


def main():
    rng = random.Random(10)
    out = HERE / "inputs"
    seeds = [0, 4294967295] + [rng.randrange(1, 2 ** 32 - 1) for _ in range(18)]
    (out / "gen-seeds.json").write_text(json.dumps({"seeds": seeds}) + "\n")
    (out / "daily-dates.json").write_text(json.dumps({"dates": ["2026-12-01", "2027-02-28", "2030-01-15"]}) + "\n")
    maps = {"a": R.generate(31337)["tiles"], "b": R.generate(8675309)["tiles"], "p": PILLARS}
    n = 0
    for key, tiles in maps.items():
        floor = [(x, y) for y, r in enumerate(tiles) for x, c in enumerate(r) if c != "#"]
        for radius in (2, 5, 8) if key != "p" else (3, 6, 8, 8):
            x, y = rng.choice(floor)
            n += 1
            (out / f"fov-{n}.json").write_text(json.dumps({"tiles": tiles, "x": x, "y": y, "radius": radius}) + "\n")
    walk = "".join(rng.choice("UDLR") for _ in range(400))
    replays = {"solve-a": (maps["a"], bumps(maps["a"]) + solve(maps["a"]) + "UDLRUD"),
               "solve-p": (maps["p"], bumps(maps["p"]) + solve(maps["p"]) + "LL"),
               "walk-b": (maps["b"], walk)}
    for name, (tiles, moves) in replays.items():
        (out / f"replay-{name}.json").write_text(json.dumps({"tiles": tiles, "moves": moves}) + "\n")
        print(name, R.replay(tiles, moves))
    for i, s in enumerate(seeds[2:4]):
        mv = "".join(rng.choice("UDLR") for _ in range(300))
        (out / f"own-{i + 1}.json").write_text(json.dumps({"seed": s, "moves": mv}) + "\n")
    print("fov queries", n, "hardest seed", max(seeds, key=lambda s: R.tour_length(R.generate(s)["tiles"])))


if __name__ == "__main__":
    main()
