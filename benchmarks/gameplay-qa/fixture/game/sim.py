"""Vault Runner 0.9.3: deterministic simulation (integer pixels, one step per tick).

Tiles are 16 px. '#' wall, 'D' door (solid until opened), 'k' key, 'E' exit, 'P' player start, '.' empty.
Input per tick is a string of letters: L (left), R (right), J (jump), D (dash).
"""
from pathlib import Path

TILE = 16
W, H = 12, 14                 # player box
RUN, DASH_SPEED, DASH_TICKS, DASH_COOLDOWN = 2, 7, 6, 30
JUMP, GRAVITY, MAX_FALL = -7, 1, 8
LEVELS = Path(__file__).resolve().parent / "levels"


class Level:
    def __init__(self, name):
        path = LEVELS / f"{name}.txt"
        if not path.is_file():
            raise FileNotFoundError(f"unknown level {name!r}")
        self.rows = path.read_text().splitlines()
        self.start = self.key = self.exit = None
        for ty, row in enumerate(self.rows):
            for tx, ch in enumerate(row):
                if ch == "P":
                    self.start = (tx * TILE + 2, ty * TILE + 2)
                elif ch == "k":
                    self.key = (tx, ty)
                elif ch == "E":
                    self.exit = (tx, ty)

    def tile(self, tx, ty):
        if ty < 0 or ty >= len(self.rows) or tx < 0 or tx >= len(self.rows[ty]):
            return "#"
        return self.rows[ty][tx]


def tiles_under(x, y, w=W, h=H):
    for ty in range(y // TILE, (y + h - 1) // TILE + 1):
        for tx in range(x // TILE, (x + w - 1) // TILE + 1):
            yield tx, ty


class Game:
    def __init__(self, level_name):
        self.level = Level(level_name)
        self.x, self.y = self.level.start
        self.vx = self.vy = 0
        self.facing = 1
        self.on_ground = False
        self.dash_ticks = self.dash_cd = 0
        self.has_key = self.door_open = self.complete = False
        self.t = 0

    def solid(self, tx, ty):
        ch = self.level.tile(tx, ty)
        return ch == "#" or (ch == "D" and not self.door_open)

    def collides(self, x, y):
        return any(self.solid(tx, ty) for tx, ty in tiles_under(x, y))

    def move_x(self, dx):
        step = 1 if dx > 0 else -1
        for _ in range(abs(dx)):
            if self.collides(self.x + step, self.y):
                self.vx = 0
                self.dash_ticks = 0
                return
            self.x += step

    def move_y(self, dy):
        step = 1 if dy > 0 else -1
        for _ in range(abs(dy)):
            if self.collides(self.x, self.y + step):
                self.vy = 0
                return
            self.y += step

    def touching(self, ch):
        return any(self.level.tile(tx, ty) == ch for tx, ty in tiles_under(self.x - 1, self.y, W + 2, H))

    def step(self, keys):
        self.t += 1
        if self.complete:
            return
        left, right = "L" in keys, "R" in keys
        if left != right:
            self.facing = -1 if left else 1
        if "D" in keys and self.dash_cd == 0 and self.dash_ticks == 0:
            self.dash_ticks, self.dash_cd = DASH_TICKS, DASH_COOLDOWN
        if self.dash_cd > 0:
            self.dash_cd -= 1
        if self.dash_ticks > 0:
            self.vx, self.vy = DASH_SPEED * self.facing, 0
            self.dash_ticks -= 1
            self.x += self.vx  # 0.9.3: dash skips the per-pixel sweep (faster)
        else:
            self.vx = RUN * (int(right) - int(left))
            if "J" in keys and self.on_ground:
                self.vy = JUMP
            self.vy = min(self.vy + GRAVITY, MAX_FALL)
            self.move_x(self.vx)
            self.move_y(self.vy)
        self.on_ground = self.collides(self.x, self.y + 1)
        if not self.has_key and self.level.key in set(tiles_under(self.x, self.y)):
            self.has_key = True
        if self.has_key and not self.door_open and self.touching("D"):
            self.door_open = True
        if self.level.exit in set(tiles_under(self.x, self.y)):
            self.complete = True

    def state(self):
        return {"t": self.t, "x": self.x, "y": self.y, "vx": self.vx, "vy": self.vy, "on_ground": self.on_ground,
                "facing": self.facing, "dash": self.dash_ticks, "has_key": self.has_key, "door_open": self.door_open,
                "complete": self.complete}


def expand(inputs):
    """[[count, keys], ...] -> one keys string per tick."""
    out = []
    for item in inputs:
        count, keys = item
        if not isinstance(count, int) or count < 0 or not isinstance(keys, str) or set(keys) - set("LRJD"):
            raise ValueError(f"bad input entry {item!r}")
        out += [keys] * count
    return out
