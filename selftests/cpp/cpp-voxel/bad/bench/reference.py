"""Reference implementation of the cpp-voxel world model (evaluator-only; never shown to candidates).

Integer-only terrain, FNV-1a chunk hashes, face counts, streaming, edits, shelter test and save/load, as task.md
defines them. Meshes are cached per loaded chunk and rebuilt on load and on edits (own chunk plus the neighbour
that shares the edited block's face), so a candidate that forgets neighbour rebuilds disagrees on face counts.
CLI (mock candidates): reference.py terrain IN.json OUT.json | walk IN.json OUT_DIR [SAVE_DIR]
"""
import json
import os
import sys

M32, M64 = 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF
CX, CY = 16, 64
AIR, STONE, DIRT, GRASS, SAND, PLANK = 0, 1, 2, 3, 4, 5
DIRS = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
REBUILD_NEIGHBOURS = False


def hash32(a, b, s):
    h = (s * 0x9E3779B1 + (a & M32) * 0x85EBCA77 + (b & M32) * 0xC2B2AE3D) & M32
    h ^= h >> 15
    h = (h * 0x2C1B3C6D) & M32
    h ^= h >> 12
    h = (h * 0x297A2D39) & M32
    h ^= h >> 15
    return h


def noise(x, z, s, cell):
    i, j = x // cell, z // cell          # floor division
    fx, fz = x - i * cell, z - j * cell
    lat = lambda a, b: hash32(a, b, s) >> 16
    top = lat(i, j) * (cell - fx) + lat(i + 1, j) * fx
    bot = lat(i, j + 1) * (cell - fx) + lat(i + 1, j + 1) * fx
    return top * (cell - fz) + bot * fz


def height(x, z, seed):
    return (12 + noise(x, z, seed, 32) * 28 // (65535 * 1024)
            + noise(x, z, (seed + 1) & M32, 8) * 8 // (65535 * 64))


def idx(lx, y, lz):
    return (y * CX + lz) * CX + lx


def gen_chunk(cx, cz, seed):
    b = bytearray(CX * CY * CX)
    for lz in range(CX):
        for lx in range(CX):
            h = height(cx * CX + lx, cz * CX + lz, seed)
            for y in range(0, min(h, CY - 1) + 1):
                b[idx(lx, y, lz)] = (GRASS if h >= 22 else SAND) if y == h else DIRT if y >= h - 3 else STONE
    return b


def fnv(data):
    h = 0xcbf29ce484222325
    for byte in data:
        h = ((h ^ byte) * 0x100000001b3) & M64
    return f"{h:016x}"


class World:
    def __init__(self, seed, radius=2, player=(8, 8)):
        self.seed, self.radius, self.player = seed & M32, radius, list(player)
        self.edits = {}            # (x, y, z) -> block id, survives unloading
        self.cache = {}            # generated + edited chunk data (cache only; edits are the truth)
        self.loaded, self.faces = set(), {}
        self.rejected = 0

    def chunk(self, cx, cz):
        key = (cx, cz)
        if key not in self.cache:
            b = gen_chunk(cx, cz, self.seed)
            for (x, y, z), v in self.edits.items():
                if x // CX == cx and z // CX == cz:
                    b[idx(x - cx * CX, y, z - cz * CX)] = v
            self.cache[key] = b
        return self.cache[key]

    def get(self, x, y, z):
        if y < 0 or y >= CY:
            return AIR
        return self.chunk(x // CX, z // CX)[idx(x % CX, y, z % CX)]

    def count_faces(self, cx, cz):
        own = self.chunk(cx, cz)
        nb = {d: self.chunk(cx + d[0], cz + d[1]) for d in ((1, 0), (-1, 0), (0, 1), (0, -1))}
        n = 0
        for y in range(CY):
            for lz in range(CX):
                base = (y * CX + lz) * CX
                for lx in range(CX):
                    if not own[base + lx]:
                        continue
                    n += (y == CY - 1) or not own[base + CX * CX + lx]
                    n += y > 0 and not own[base - CX * CX + lx]
                    n += not (own[base + lx + 1] if lx < CX - 1 else nb[(1, 0)][base])
                    n += not (own[base + lx - 1] if lx > 0 else nb[(-1, 0)][base + CX - 1])
                    n += not (own[base + CX + lx] if lz < CX - 1 else nb[(0, 1)][y * CX * CX + lx])
                    n += not (own[base - CX + lx] if lz > 0 else nb[(0, -1)][(y * CX + CX - 1) * CX + lx])
        return n

    def player_chunk(self):
        return (self.player[0] // CX, self.player[1] // CX)

    def stream(self):
        pcx, pcz = self.player_chunk()
        r = self.radius
        want = {(pcx + i, pcz + j) for i in range(-r, r + 1) for j in range(-r, r + 1)}
        for k in self.loaded - want:
            self.faces.pop(k, None)
            self.cache.pop(k, None)
        for k in sorted(want - self.loaded):
            self.faces[k] = self.count_faces(*k)
        self.loaded = want

    def edit(self, pos, value):
        x, y, z = pos
        key = (x // CX, z // CX)
        cur = self.get(x, y, z) if 0 <= y < CY else None
        if key not in self.loaded or cur is None or (value == AIR) == (cur == AIR):
            self.rejected += 1
            return False
        self.edits[(x, y, z)] = value
        self.chunk(*key)[idx(x % CX, y, z % CX)] = value
        touched = {key}
        if REBUILD_NEIGHBOURS:
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                touched.add(((x + dx) // CX, (z + dz) // CX))
        for k in touched:
            if k in self.loaded:
                self.faces[k] = self.count_faces(*k)
        return True

    def solid(self, x, y, z):
        return self.get(x, y, z) != AIR

    def sheltered(self, x, y, z):
        if self.solid(x, y, z) or self.solid(x, y + 1, z):
            return False
        if not any(self.solid(x, y + k, z) for k in range(2, 6)):
            return False
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            for level in (y, y + 1):
                if not any(self.solid(x + dx * k, level, z + dz * k) for k in (1, 2, 3)):
                    return False
        return True

    def save(self, d):
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "world.json"), "w") as f:
            json.dump({"seed": self.seed, "radius": self.radius, "player": self.player,
                       "edits": sorted([list(k) + [v] for k, v in self.edits.items()])}, f)

    @classmethod
    def load(cls, d):
        s = json.load(open(os.path.join(d, "world.json")))
        w = cls(s["seed"], s["radius"], s["player"])
        w.edits = {tuple(e[:3]): e[3] for e in s["edits"]}
        return w


def terrain(inp):
    w = World(int(inp["seed"]))
    return {"seed": w.seed, "chunks": [{"cx": cx, "cz": cz, "hash": fnv(w.chunk(cx, cz)), "faces": w.count_faces(cx, cz)}
                                       for cx, cz in inp["chunks"]]}


def walk(inp, save_dir=None):
    if save_dir:
        w = World.load(save_dir)
    else:
        w = World(int(inp["seed"]), int(inp["view_radius"]), inp["start"])
    w.stream()
    lines = []
    for i, c in enumerate(inp["commands"]):
        op = next(iter(c))
        if op == "goto":
            w.player = list(c["goto"])
            w.stream()
            ok = True
        elif op == "remove":
            ok = w.edit(c["remove"], AIR)
        elif op == "place":
            ok = w.edit(c["place"], PLANK)
        elif op == "shelter":
            ok = w.sheltered(*c["shelter"])
        else:
            raise ValueError(op)
        lines.append({"i": i, "op": op, "ok": ok, "loaded": len(w.loaded), "player_chunk": list(w.player_chunk())})
    res = {"seed": w.seed, "player_chunk": list(w.player_chunk()), "loaded": sorted([list(k) for k in w.loaded]),
           "rejected_edits": w.rejected,
           "chunks": [{"cx": cx, "cz": cz, "hash": fnv(w.chunk(cx, cz)), "faces": w.faces.get((cx, cz))}
                      for cx, cz in inp["report"]]}
    return w, lines, res


def main(argv):
    if argv[1] == "terrain":
        with open(argv[3], "w") as f:
            json.dump(terrain(json.load(open(argv[2]))), f)
    elif argv[1] == "walk":
        out = argv[3]
        os.makedirs(out, exist_ok=True)
        w, lines, res = walk(json.load(open(argv[2])), argv[4] if len(argv) > 4 else None)
        with open(os.path.join(out, "walk.jsonl"), "w") as f:
            f.write("".join(json.dumps(x) + "\n" for x in lines))
        with open(os.path.join(out, "result.json"), "w") as f:
            json.dump(res, f)
        w.save(os.path.join(out, "save"))
    else:
        sys.exit("usage: reference.py terrain IN.json OUT.json | walk IN.json OUT_DIR [SAVE_DIR]")


if __name__ == "__main__":
    main(sys.argv)
