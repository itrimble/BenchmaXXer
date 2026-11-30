"""Reference implementation of the strategy-crisis scenario rules (evaluator-only). Follows task.md literally.

play(choices, st=None) -> (turn records since the start, ignored count, state); result() builds result.json.
A state passed in (from a save) carries its own history, so a split run reports every turn since the start.
"""
import copy

DISTRICTS = ("harbor", "lowtown", "ridge", "mill")
START = {"turn": 0, "supply": 30, "trust": 45, "infra": {"harbor": 85, "lowtown": 65, "ridge": 90, "mill": 75},
         "shield": [], "ended": False, "ending": None, "history": []}
# option effects: supply, trust, infra deltas, shield
OPTIONS = {
    1: {"a": {"supply": -15, "shield": "harbor"},
        "b": {"supply": -5, "trust": 5, "shield": "lowtown"},
        "c": {"trust": 10}},
    2: {"a": {"supply": 10, "infra": {"mill": 15}},
        "b": {"supply": 15, "trust": -10},
        "c": {"supply": 25, "trust": -35, "infra": {"harbor": -10}}},
    3: {"a": {"supply": -15, "infra": {"lowtown": 25}},
        "b": {"trust": 5, "shield": "mill"},
        "c": {"supply": -10, "trust": 15}},
}
DAMAGE = {1: {"harbor": 15, "lowtown": 10, "ridge": 5, "mill": 10},
          2: {"harbor": 20, "lowtown": 20, "ridge": 10, "mill": 15},
          3: {"harbor": 15, "lowtown": 25, "ridge": 15, "mill": 20}}


def clamp(v):
    return max(0, min(100, v))


def new_state():
    return copy.deepcopy(START)


def turn(st, choice):
    t = st["turn"] + 1
    opt = OPTIONS[t][choice]
    effects = {"supply": opt.get("supply", 0), "trust": opt.get("trust", 0),
               "infra": {d: opt.get("infra", {}).get(d, 0) for d in DISTRICTS}, "shield": opt.get("shield")}
    st["supply"] = clamp(st["supply"] + effects["supply"])
    st["trust"] = clamp(st["trust"] + effects["trust"])
    for d in DISTRICTS:
        st["infra"][d] = clamp(st["infra"][d] + effects["infra"][d])
    if effects["shield"] and effects["shield"] not in st["shield"]:
        st["shield"] = sorted(st["shield"] + [effects["shield"]])
    damage = {}
    for d in DISTRICTS:
        base = DAMAGE[t][d]
        damage[d] = (base + 1) // 2 if d in st["shield"] else base
        st["infra"][d] = clamp(st["infra"][d] - damage[d])
    cut = [d for d in DISTRICTS if st["infra"][d] < 30]
    upkeep = {"supply": -5 * len(cut), "trust": -3 * len(cut)}
    st["supply"] = clamp(st["supply"] + upkeep["supply"])
    st["trust"] = clamp(st["trust"] + upkeep["trust"])
    shortage = st["supply"] < 20
    if shortage:
        st["trust"] = clamp(st["trust"] - 10)
    st["turn"] = t
    record = {"turn": t, "choice": choice, "effects": effects, "damage": damage, "cut_off": cut,
              "upkeep": upkeep, "shortage": shortage,
              "after": {"supply": st["supply"], "trust": st["trust"], "infra": dict(st["infra"]), "shield": list(st["shield"])}}
    if st["supply"] == 0 or st["trust"] == 0:
        st["ended"], st["ending"] = True, "collapse"
    elif t == 3:
        st["ended"] = True
        n_cut = len(cut)
        if n_cut == 0 and st["trust"] >= 50:
            st["ending"] = "weathered"
        elif n_cut <= 1 and st["trust"] >= 30:
            st["ending"] = "holding"
        else:
            st["ending"] = "fractured"
    return record


def score(st):
    return st["supply"] + st["trust"] + sum(st["infra"].values()) // 4


def play(choices, st=None):
    """Apply choices; returns (turn records, ignored count, state). Raises ValueError('invalid_choice', index)."""
    st = new_state() if st is None else st
    ignored = 0
    for i, c in enumerate(choices):  # validate first: an invalid choice anywhere changes nothing
        if c not in ("a", "b", "c"):
            raise ValueError("invalid_choice", i)
    for c in choices:
        if st["ended"]:
            ignored += 1
            continue
        st["history"].append(turn(st, c))
    return st["history"], ignored, st


def result(records, ignored, st):
    return {"turns": records, "state": {k: st[k] for k in ("turn", "supply", "trust", "infra", "shield")},
            "ending": st["ending"], "score": score(st) if st["ended"] else None, "ignored_choices": ignored}


def on_load(st):
    st["history"] = []
    return st
