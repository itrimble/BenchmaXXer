"""Reference engine for noir-dead-air (evaluator-only). Follows task.md literally.

run(commands, saves) -> (log, final). `saves` is a dict slot -> state that persists across calls (the scorer uses one
dict for the two halves of a split run, mirroring SAVE_DIR on disk).
"""
import copy

LOCATIONS = ("booth", "deck", "archive")
SUSPECTS = {"hale": "booth", "venn": "deck", "oduya": "archive", "j4": "deck"}
ITEMS = {"logbook": "booth", "mug": "booth", "keypad": "deck", "fusebox": "deck", "signout": "archive", "camera": "archive"}
TESTIMONY = {"hale": "t_hale", "venn": "t_venn", "oduya": "t_oduya", "j4": "t_j4"}
CLUES = set(ITEMS) | set(TESTIMONY.values())
LINKS = {
    frozenset(("keypad", "t_hale")): ("hale_lied", "hale"),
    frozenset(("fusebox", "signout")): ("grease_trail", "hale"),
    frozenset(("mug", "t_oduya")): ("oduya_lied", None),
    frozenset(("camera", "t_oduya")): ("oduya_alibi", None),
}
CULPRIT = "hale"
ORDERED = {("keypad", "t_hale"), ("fusebox", "signout"), ("mug", "t_oduya"), ("camera", "t_oduya")}


def new_state():
    return {"location": "booth", "clues": [], "deductions": [], "implicated": [], "ending": None, "accused": None, "turns": 0}


def step(st, saves, cmd):
    parts = cmd.split()
    verb, args = (parts[0], parts[1:]) if parts else ("", [])
    if verb == "save" and len(args) == 1:
        saves[args[0]] = copy.deepcopy(st)
        return st, "ok", False
    if verb == "load" and len(args) == 1:
        if args[0] not in saves:
            return st, "no_save", False
        loaded = copy.deepcopy(saves[args[0]]); loaded["ending"] = st["ending"]; return loaded, "ok", False
    known = {"go": 1, "inspect": 1, "ask": 1, "link": 2, "accuse": 1}
    if verb not in known or len(args) != known[verb]:
        return st, "unknown", False
    if st["ending"] is not None:
        return st, "over", False
    if verb == "go":
        if args[0] not in LOCATIONS:
            return st, "unknown", False
        if args[0] == st["location"]:
            return st, "already", False
        st["location"] = args[0]
        return st, "ok", True
    if verb == "inspect":
        item = args[0]
        if item not in ITEMS:
            return st, "unknown", False
        if ITEMS[item] != st["location"]:
            return st, "not_here", False
        if item in st["clues"]:
            return st, "already", False
        st["clues"] = sorted(st["clues"] + [item])
        return st, "ok", True
    if verb == "ask":
        who = args[0]
        if who not in SUSPECTS:
            return st, "unknown", False
        if SUSPECTS[who] != st["location"]:
            return st, "not_here", False
        clue = TESTIMONY[who]
        if clue in st["clues"]:
            return st, "already", False
        st["clues"] = sorted(st["clues"] + [clue])
        return st, "ok", True
    if verb == "link":
        a, b = args
        if a not in CLUES or b not in CLUES:
            return st, "unknown", False
        if a not in st["clues"] or b not in st["clues"]:
            return st, "missing", False
        hit = LINKS.get(frozenset((a, b))) if a != b and (a, b) in ORDERED else None
        if hit is None:
            return st, "no_link", False
        ded, who = hit
        if ded in st["deductions"]:
            return st, "already", False
        st["deductions"] = sorted(st["deductions"] + [ded])
        if who and who not in st["implicated"]:
            st["implicated"] = sorted(st["implicated"] + [who])
        return st, "ok", True
    # accuse
    who = args[0]
    if who not in SUSPECTS:
        return st, "unknown", False
    st["accused"] = who
    if who != CULPRIT:
        st["ending"] = "wrong"
    elif CULPRIT in st["implicated"]:
        st["ending"] = "solved"
    else:
        st["ending"] = "hunch"
    return st, "ok", True


def run(commands, saves=None, state=None):
    saves = {} if saves is None else saves
    st = new_state() if state is None else state
    log = []
    for cmd in commands:
        st, code, counts = step(st, saves, cmd)
        if counts:
            st["turns"] += 1
        log.append({"cmd": cmd, "code": code})
    return log, st
