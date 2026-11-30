"""Regenerates evaluator/inputs/*.json for cpp-voxel (evaluator-only). Uses reference.height to aim edits."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import reference as ref  # noqa: E402

OUT = HERE / "inputs"


def top(x, z, seed):
    return [x, ref.height(x, z, seed), z]


def shelter_cmds(x, z, seed):
    """Place planks around feet/head of the column top, plus a roof, only where it is air."""
    w = ref.World(seed)
    y = ref.height(x, z, seed) + 1
    cmds = []
    for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        for lv in (y, y + 1):
            if w.get(x + dx, lv, z + dz) == 0:
                cmds.append({"place": [x + dx, lv, z + dz]})
    cmds.append({"place": [x, y + 2, z]})
    return y, cmds


def main():
    OUT.mkdir(exist_ok=True)
    for name, seed, chunks in (("terrain_a", 1234, [[0, 0], [-1, 0], [0, -1], [-1, -1], [5, -3], [-7, 12], [100, -100]]),
                               ("terrain_b", 4294967295, [[0, 0], [1, 0], [-2, -2], [-1, 3]]),
                               ("terrain_c", 0, [[0, 0], [-1, -1], [31, 7]])):
        (OUT / f"{name}.json").write_text(json.dumps({"seed": seed, "chunks": chunks}) + "\n")

    s = 77
    sy, build = shelter_cmds(8, 8, s)
    b = top(15, 5, s)
    cmds = [{"shelter": [8, sy, 8]},
            {"remove": b}, {"remove": [b[0], b[1] - 1, b[2]]},
            {"remove": top(16, 9, s)}, {"remove": top(3, -1, s)}, {"remove": top(-1, 4, s)},
            {"place": [5, ref.height(5, 5, s) + 1, 5]},
            {"remove": [5, 63, 5]}, {"place": [5, 0, 5]}, {"remove": top(500, 500, s)}, {"place": [6, 64, 6]},
            *build, {"shelter": [8, sy, 8]},
            {"goto": [300, -150]}, {"remove": top(9, 9, s)}, {"goto": [20, 20]}, {"remove": top(31, 20, s)}]
    walk1 = {"seed": s, "view_radius": 2, "start": [8, 8], "commands": cmds,
             "report": [[0, 0], [1, 0], [0, -1], [-1, 0], [1, 1], [2, 1], [-1, -1]]}
    (OUT / "walk1.json").write_text(json.dumps(walk1) + "\n")
    walk2 = {"seed": 999, "view_radius": 1, "start": [0, 0],
             "commands": [{"goto": [8, 8]}, {"remove": top(8, 0, s)}, {"shelter": [8, sy, 8]}],
             "report": [[0, 0], [1, 0], [0, -1], [-1, 0], [1, 1]]}
    (OUT / "walk2_after_load.json").write_text(json.dumps(walk2) + "\n")
    s3 = 4294967295
    walk3 = {"seed": s3, "view_radius": 3, "start": [-100, -37],
             "commands": [{"goto": [-1, -1]}, {"remove": top(-16, -20, s3)}, {"remove": top(-17, -20, s3)},
                          {"goto": [-17, 0]}, {"remove": top(-33, -1, s3)}, {"goto": [-16, -16]},
                          {"place": [-20, ref.height(-20, -20, s3) + 1, -20]}],
             "report": [[-1, -2], [-2, -2], [-3, -1], [-2, -1], [-1, -1], [0, 0]]}
    (OUT / "walk3_negative.json").write_text(json.dumps(walk3) + "\n")
    s4 = 2026
    border = [top(15, 3, s4), top(0, 12, s4), top(9, 15, s4), top(4, 0, s4), top(0, 6, s4), top(15, 10, s4)]
    cmds4 = [{"remove": [p[0], p[1] - d, p[2]]} for p in border for d in range(4)]
    cmds4 += [{"place": [p[0], p[1] + 1, p[2]]} for p in (top(15, 8, s4), top(8, 15, s4))]
    walk4 = {"seed": s4, "view_radius": 2, "start": [7, 7], "commands": cmds4,
             "report": [[0, 0], [1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [2, 0]]}
    (OUT / "walk4_border.json").write_text(json.dumps(walk4) + "\n")


if __name__ == "__main__":
    main()
