"""Reference dialogue engine, caption timing and graph validator for character-voice (evaluator-only).
Follows task.md literally. SKELETON is the graph structure from the task (no text)."""
import copy
import re

FACT_TOKENS = {"train": ["Freight 7", "platform 2", "21:40"], "lamp": ["21:52"], "courier": ["green coat", "tin case"],
               "relief": ["Abel Strand", "23:00"]}
ALLOWED_TIMES = {"21:40", "21:52", "23:00"}


def _c(cid, to, requires=(), excludes=(), once=False, sets=()):
    return {"id": cid, "to": to, "requires": list(requires), "excludes": list(excludes), "once": once, "sets": list(sets)}


SKELETON = {"start": "start", "nodes": [
    {"id": "start", "facts": [], "sets": [], "end": None, "returns": False, "choices": [
        _c("show_badge", "hub", sets=["showed_badge"]), _c("demand", "hub", sets=["pushy"]), _c("leave", "left")]},
    {"id": "hub", "facts": [], "sets": [], "end": None, "returns": True, "choices": [
        _c("ask_train", "train", once=True), _c("ask_lamp", "lamp", once=True),
        _c("ask_courier", "courier", requires=["heard_train"]),
        _c("ask_logbook", "logbook", requires=["showed_badge", "heard_courier"], excludes=["pushy"]),
        _c("press", "pressed", requires=["heard_lamp"], once=True), _c("leave", "left")]},
    {"id": "train", "facts": ["train"], "sets": ["heard_train"], "end": None, "returns": False, "choices": [_c("back", "hub")]},
    {"id": "lamp", "facts": ["lamp"], "sets": ["heard_lamp"], "end": None, "returns": False, "choices": [_c("back", "hub")]},
    {"id": "courier", "facts": ["courier"], "sets": ["heard_courier"], "end": None, "returns": True, "choices": [
        _c("ask_relief", "relief", once=True), _c("back", "hub")]},
    {"id": "relief", "facts": ["relief"], "sets": [], "end": None, "returns": False, "choices": [_c("back", "hub")]},
    {"id": "pressed", "facts": [], "sets": ["pushy"], "end": None, "returns": False, "choices": [
        _c("apologise", "hub"), _c("push_harder", "dismissed")]},
    {"id": "logbook", "facts": [], "sets": [], "end": "trusted", "returns": False, "choices": []},
    {"id": "dismissed", "facts": [], "sets": [], "end": "dismissed", "returns": False, "choices": []},
    {"id": "left", "facts": [], "sets": [], "end": "left", "returns": False, "choices": []},
]}

STRUCT_KEYS = ("id", "facts", "sets", "end", "returns")
CHOICE_KEYS = ("id", "to", "requires", "excludes", "once", "sets")


def structure(graph):
    """The text-free shape of a graph, for comparing a candidate graph with SKELETON."""
    try:
        return {"start": graph["start"], "nodes": [
            {**{k: n.get(k) for k in STRUCT_KEYS}, "choices": [{k: c.get(k) for k in CHOICE_KEYS} for c in n["choices"]]}
            for n in graph["nodes"]]}
    except (KeyError, TypeError):
        return None


# ---- engine -------------------------------------------------------------------------------------------------------

def new_state(graph):
    st = {"node": None, "visits": {}, "taken": [], "flags": [], "ending": None, "steps": [], "ignored": 0}
    _enter(graph, st, graph["start"])
    return st


def _node(graph, nid):
    return next(n for n in graph["nodes"] if n["id"] == nid)


def offered(graph, st):
    if st["ending"]:
        return []
    n = _node(graph, st["node"])
    out = []
    for c in n["choices"]:
        if not set(c["requires"]) <= set(st["flags"]) or set(c["excludes"]) & set(st["flags"]):
            continue
        if c["once"] and f"{n['id']}/{c['id']}" in st["taken"]:
            continue
        out.append(c["id"])
    return out


def _enter(graph, st, nid):
    n = _node(graph, nid)
    st["node"] = nid
    st["visits"][nid] = st["visits"].get(nid, 0) + 1
    st["flags"] = sorted(set(st["flags"]) | set(n["sets"]))
    if n["end"]:
        st["ending"] = n["end"]
    st["steps"].append({"node": nid, "visit": st["visits"][nid], "offered": offered(graph, st)})


def choose(graph, st, cid):
    if st["ending"]:
        st["ignored"] += 1
        return
    if cid not in offered(graph, st):
        st["steps"].append({"choice": cid, "ok": False})
        return
    n = _node(graph, st["node"])
    c = next(c for c in n["choices"] if c["id"] == cid)
    st["steps"].append({"choice": cid, "ok": True})
    if c["once"]:
        st["taken"].append(f"{n['id']}/{cid}")
    st["flags"] = sorted(set(st["flags"]) | set(c["sets"]))
    _enter(graph, st, c["to"])


def talk(graph, choices, st=None):
    st = new_state(graph) if st is None else st
    for cid in choices:
        choose(graph, st, cid)
    return st


def result(st):
    return {"steps": st["steps"], "flags": st["flags"], "ending": st["ending"], "ignored": st["ignored"]}


# ---- captions -----------------------------------------------------------------------------------------------------

END_RE = re.compile(r"[.?!][\"'’”]?$")


def cues_for(text, start_ms):
    tokens = text.split()
    cues, cur = [], []
    for tok in tokens:
        cur.append(tok)
        if END_RE.search(tok) or len(cur) == 12:
            cues.append(cur)
            cur = []
    if cur:
        cues.append(cur)
    out, t = [], start_ms
    for i, words in enumerate(cues):
        if i:
            t += 200
        end = t + 350 * len(words) + 300
        out.append({"start_ms": t, "end_ms": end, "text": " ".join(words)})
        t = end
    return out, t


def captions(graph, steps):
    texts = {n["id"]: (n.get("text") or "", n.get("return_text") or "") for n in graph["nodes"]}
    lines, t = [], 0
    for s in steps:
        if "node" not in s:
            continue
        if lines:
            t += 1000
        text = texts.get(s["node"], ("", ""))[0 if s["visit"] == 1 else 1]
        cues, end = cues_for(text, t)
        lines.append({"node": s["node"], "visit": s["visit"], "start_ms": t, "end_ms": end, "cues": cues})
        t = end
    return {"lines": lines}


# ---- validator and content checks ---------------------------------------------------------------------------------

def validate(graph):
    errors = []
    nodes = graph.get("nodes", [])
    ids = [n.get("id") for n in nodes]
    for nid in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append({"kind": "duplicate_id", "node": nid})
    known = set(ids)
    if graph.get("start") not in known:
        errors.append({"kind": "unknown_start", "node": graph.get("start")})
    for n in nodes:
        for c in n.get("choices", []):
            if c.get("to") not in known:
                errors.append({"kind": "missing_target", "node": n.get("id")})
        if not n.get("end") and not any(not c.get("requires") and not c.get("excludes") and not c.get("once")
                                        for c in n.get("choices", [])):
            errors.append({"kind": "no_fallback", "node": n.get("id")})
        if n.get("returns") and not (n.get("return_text") or "").strip():
            errors.append({"kind": "missing_return_text", "node": n.get("id")})
    seen, todo = set(), [graph.get("start")]
    while todo:
        nid = todo.pop()
        if nid in seen or nid not in known:
            continue
        seen.add(nid)
        todo += [c.get("to") for n in nodes if n.get("id") == nid for c in n.get("choices", [])]
    for nid in ids:
        if nid not in seen and graph.get("start") in known:
            errors.append({"kind": "unreachable", "node": nid})
    uniq = {(e["kind"], e["node"]) for e in errors}
    return sorted(({"kind": k, "node": n} for k, n in uniq), key=lambda e: (e["kind"], str(e["node"])))


def all_texts(graph):
    for n in graph.get("nodes", []):
        yield n.get("id"), n.get("text") or ""
        yield n.get("id"), n.get("return_text") or ""
        for c in n.get("choices", []):
            yield n.get("id"), c.get("label") or ""


def content_problems(graph):
    """(missing fact tokens, inconsistent tokens, over-long lines)."""
    missing, wrong, long_ = [], [], []
    for n in graph.get("nodes", []):
        for f in n.get("facts", []):
            for tok in FACT_TOKENS.get(f, []):
                if tok not in (n.get("text") or ""):
                    missing.append(f"{n.get('id')}: {tok}")
        for key in ("text", "return_text"):
            if len((n.get(key) or "").split()) > 60:
                long_.append(f"{n.get('id')}.{key}")
        if not (n.get("text") or "").strip():
            missing.append(f"{n.get('id')}: empty text")
    for nid, text in all_texts(graph):
        for tm in re.findall(r"\b\d{1,2}:\d{2}\b", text):
            if tm not in ALLOWED_TIMES:
                wrong.append(f"{nid}: time {tm}")
        for num in re.findall(r"\b[Pp]latform (\w+)", text):
            if num != "2":
                wrong.append(f"{nid}: platform {num}")
        for num in re.findall(r"\bFreight (\w+)", text):
            if num != "7":
                wrong.append(f"{nid}: Freight {num}")
    return missing, wrong, long_


def with_placeholder_text(graph=None):
    g = copy.deepcopy(graph or SKELETON)
    for n in g["nodes"]:
        facts = " ".join(t for f in n["facts"] for t in FACT_TOKENS[f])
        n["text"] = f"Line for {n['id']}. {facts}".strip()
        n["return_text"] = f"Back again at {n['id']}." if n["returns"] else None
        for c in n["choices"]:
            c["label"] = c["id"].replace("_", " ")
    return g
