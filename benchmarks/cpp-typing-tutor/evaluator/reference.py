"""Reference implementation of the cpp-typing-tutor session model (evaluator-only; never shown to candidates).

Follows task.md literally. The store is a single JSON file holding the best race (net WPM and its processed events).
CLI (used by the mock candidates): reference.py session IN.json OUT_DIR STORE_DIR
"""
import json
import os
import sys

RACE_MS = 60000


def simulate(text, mode, events):
    """Process events. Returns (result dict without store fields, processed [(t_rel_ms, char_or_None)])."""
    target = list(text)
    n = len(target)
    typed, processed, mistakes = [], [], {}
    correct = error = back = ignored = 0
    t0, end_ms, finished, timed_out = None, 0, False, False
    for ev in events:
        t, key = int(ev["t_ms"]), ev.get("key")
        if finished or timed_out:
            ignored += 1
            continue
        if key == "BACKSPACE":
            ch = None
        elif key == "ENTER":
            ch = "\n"
        elif isinstance(key, str) and len(key) == 1:
            ch = key
        else:
            ignored += 1
            continue
        if t0 is None:
            t0 = t
        rel = t - t0
        if mode == "race" and rel >= RACE_MS:
            timed_out, end_ms = True, RACE_MS
            ignored += 1
            continue
        processed.append((rel, ch))
        end_ms = rel
        if ch is None:
            back += 1
            if typed:
                typed.pop()
        else:
            want = target[len(typed)]
            if ch == want:
                correct += 1
            else:
                error += 1
                mistakes[want] = mistakes.get(want, 0) + 1
            typed.append(ch)
            if len(typed) == n:
                finished = True
    if mode == "race" and not finished and not timed_out and t0 is not None:
        timed_out, end_ms = True, RACE_MS
    uncorrected = sum(1 for i, c in enumerate(typed) if c != target[i])
    minutes = end_ms / 60000.0
    gross = (correct + error) / 5.0 / minutes if end_ms > 0 else 0.0
    net = max(0.0, gross - uncorrected / minutes) if end_ms > 0 else 0.0
    acc = 100.0 * correct / (correct + error) if correct + error else 0.0
    res = {"mode": mode, "finished": finished, "timed_out": timed_out, "elapsed_ms": end_ms,
           "keystrokes": len(processed), "correct_strokes": correct, "error_strokes": error, "backspaces": back,
           "ignored_events": ignored, "position": len(typed), "uncorrected_errors": uncorrected,
           "accuracy": round(acc, 2), "gross_wpm": round(gross, 2), "net_wpm": round(net, 2),
           "mistakes_by_char": mistakes}
    return res, processed


def cursor_at(processed, ms):
    pos = 0
    for rel, ch in processed:
        if rel > ms:
            break
        pos = max(0, pos - 1) if ch is None else pos + 1
    return pos


def ghost_rows(res, processed, best):
    if res["mode"] != "race" or best is None:
        return []
    rows = []
    for ms in range(0, res["elapsed_ms"] + 1, 1000):
        rows.append((ms, cursor_at(processed, ms), cursor_at([(r, c) for r, c in best["events"]], ms)))
    return rows


def session(inp, best):
    """best: None or {"net_wpm": float, "events": [[rel, ch_or_null], ...]}. Returns (result, ghost rows, new best)."""
    res, processed = simulate(inp["text"], inp["mode"], inp["events"])
    res["previous_best_net_wpm"] = best["net_wpm"] if best else None
    new_best = res["mode"] == "race" and (best is None or res["net_wpm"] > best["net_wpm"])
    res["new_best"] = new_best
    rows = ghost_rows(res, processed, best)
    stored = {"net_wpm": res["net_wpm"], "events": [[r, c] for r, c in processed]} if new_best else best
    return res, rows, stored


def ghost_csv(rows):
    return "ms,you,ghost\n" + "".join(f"{a},{b},{c}\n" for a, b, c in rows)


def main(argv):
    if len(argv) != 5 or argv[1] != "session":
        sys.exit("usage: reference.py session IN.json OUT_DIR STORE_DIR")
    inp = json.load(open(argv[2], encoding="utf-8"))
    out, store = argv[3], argv[4]
    os.makedirs(out, exist_ok=True)
    os.makedirs(store, exist_ok=True)
    path = os.path.join(store, "best.json")
    best = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None
    res, rows, stored = session(inp, best)
    if stored is not best:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(stored, f, ensure_ascii=False)
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, sort_keys=True)
    with open(os.path.join(out, "ghost.csv"), "w", encoding="utf-8") as f:
        f.write(ghost_csv(rows))


if __name__ == "__main__":
    main(sys.argv)
