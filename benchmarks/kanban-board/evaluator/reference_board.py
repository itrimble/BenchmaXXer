"""Reference board operations for kanban-board (evaluator-only). Follows task.md literally.

apply(board, ops) -> (results, board). seed() returns the shoot schedule from the task.
"""
import copy

LABELS = ("cast", "gear", "location", "permit", "urgent")
SEED_COLUMNS = [("prep", "Prep"), ("shoot", "Shoot day"), ("post", "Post"), ("done", "Done")]
SEED_CARDS = [
    ("c1", "prep", "Confirm pier permit with harbour office", ["permit", "urgent"], "Office shuts Friday 16:00"),
    ("c2", "prep", "Book tide-safe call time", ["location"], "Low tide 06:40 on day 1"),
    ("c3", "prep", "Fit wetsuit for Ana", ["cast"], ""),
    ("c4", "prep", "Charge six camera batteries", ["gear"], ""),
    ("c5", "shoot", "Scene 4: rowboat at dawn", ["cast", "location"], "Needs flat water"),
    ("c6", "shoot", "Scene 7: lighthouse stairs", ["location"], "Caretaker has the keys"),
    ("c7", "shoot", "Drone plate of the bay", ["gear", "permit"], "Ceiling 120 m"),
    ("c8", "post", "Sync day 1 dailies", ["gear"], ""),
    ("c9", "post", "Temp score for the rowboat scene", [], "Try library cue 12"),
    ("c10", "done", "Cast read-through", ["cast"], ""),
    ("c11", "done", "Scout Gull Point", ["location"], ""),
    ("c12", "done", "Insurance certificate", ["permit"], ""),
]


def seed():
    cols = [{"id": cid, "title": t, "cards": []} for cid, t in SEED_COLUMNS]
    by = {c["id"]: c for c in cols}
    for cid, col, title, labels, notes in SEED_CARDS:
        by[col]["cards"].append({"id": cid, "title": title, "labels": list(labels), "notes": notes})
    return {"columns": cols, "next_id": 13}


def _norm_labels(labels):
    if not isinstance(labels, list) or any(x not in LABELS for x in labels):
        return None
    return [x for x in LABELS if x in labels]


def _title(t):
    if not isinstance(t, str):
        return None
    t = t.strip()
    return t if 1 <= len(t) <= 120 else None


def _find(board, card_id):
    for col in board["columns"]:
        for i, c in enumerate(col["cards"]):
            if c["id"] == card_id:
                return col, i
    return None, None


def _col(board, col_id):
    return next((c for c in board["columns"] if c["id"] == col_id), None)


def _clamp(i, n, default):
    if i is None:
        return default
    if not isinstance(i, int) or isinstance(i, bool):
        return None
    return max(0, min(n, i))


def op_apply(board, op):
    kind = op.get("op") if isinstance(op, dict) else None
    bad = {"ok": False, "error": "invalid"}
    nf = {"ok": False, "error": "not_found"}
    if kind == "create":
        col = _col(board, op.get("column"))
        if col is None:
            return nf
        title, labels = _title(op.get("title")), _norm_labels(op.get("labels", []))
        notes = op.get("notes", "")
        idx = _clamp(op.get("index"), len(col["cards"]), len(col["cards"]))
        if title is None or labels is None or not isinstance(notes, str) or idx is None:
            return bad
        cid = f"c{board['next_id']}"
        board["next_id"] += 1
        col["cards"].insert(idx, {"id": cid, "title": title, "labels": labels, "notes": notes})
        return {"ok": True, "id": cid}
    if kind == "update":
        col, i = _find(board, op.get("id"))
        if col is None:
            return nf
        card = dict(col["cards"][i])
        if "title" in op:
            card["title"] = _title(op["title"])
        if "labels" in op:
            card["labels"] = _norm_labels(op["labels"])
        if "notes" in op:
            card["notes"] = op["notes"] if isinstance(op["notes"], str) else None
        if card["title"] is None or card["labels"] is None or card["notes"] is None:
            return bad
        col["cards"][i] = card
        return {"ok": True}
    if kind == "delete":
        col, i = _find(board, op.get("id"))
        if col is None:
            return nf
        col["cards"].pop(i)
        return {"ok": True}
    if kind == "move":
        col, i = _find(board, op.get("id"))
        dest = _col(board, op.get("to"))
        if col is None or dest is None:
            return nf
        n = len(dest["cards"]) - (1 if dest is col else 0)
        idx = _clamp(op.get("index"), n, n)
        if idx is None:
            return bad
        card = col["cards"].pop(i)
        dest["cards"].insert(idx, card)
        return {"ok": True}
    if kind == "move_column":
        col = _col(board, op.get("id"))
        if col is None:
            return nf
        n = len(board["columns"]) - 1
        idx = _clamp(op.get("index"), n, None)
        if idx is None:
            return bad
        board["columns"].remove(col)
        board["columns"].insert(idx, col)
        return {"ok": True}
    if kind == "search":
        q, label = op.get("q", ""), op.get("label")
        if not isinstance(q, str) or (label is not None and label not in LABELS):
            return bad
        q = q.strip().lower()
        out = []
        for col in board["columns"]:
            for c in col["cards"]:
                if q and q not in c["title"].lower() and q not in c["notes"].lower():
                    continue
                if label and label not in c["labels"]:
                    continue
                out.append(c["id"])
        return {"ok": True, "matches": out}
    return bad


def apply(board, ops):
    board = copy.deepcopy(board)
    return [op_apply(board, op) for op in ops], board
