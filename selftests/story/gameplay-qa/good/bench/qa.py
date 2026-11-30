#!/usr/bin/env python3
"""Mock candidate replay/triage tool for the gameplay-qa scorer self-test."""
import json, os, subprocess, sys

TILE, W, H = 16, 12, 14


def verdict(replay_path, game, out):
    os.makedirs(out, exist_ok=True)
    err = lambda m: ({"verdict": "error", "violations": [], "final": None, "error": m}, None)
    try:
        replay = json.load(open(replay_path))
        level = open(os.path.join(game, "levels", replay["level"] + ".txt")).read().splitlines()
    except (OSError, ValueError, KeyError, TypeError) as e:
        return err(str(e))
    trace = os.path.join(out, "trace.jsonl")
    p = subprocess.run([sys.executable, os.path.join(game, "headless.py"), replay_path, trace], capture_output=True, text=True)
    if p.returncode == 2:
        return err(p.stderr.strip()[-200:])
    states = [json.loads(l) for l in open(trace)] if os.path.exists(trace) else []
    if p.returncode != 0:
        return {"verdict": "fail", "violations": [{"tick": states[-1]["t"] if states else 0, "kind": "crash"}], "final": None, "error": None}, states
    def solid(s, tx, ty):
        ch = level[ty][tx] if 0 <= ty < len(level) and 0 <= tx < len(level[ty]) else "#"
        return ch == "#" or (ch == "D" and not s["door_open"])
    first = {}
    for s in states:
        if "overlap" not in first and any(solid(s, tx, ty) for ty in range(s["y"] // TILE, (s["y"] + H - 1) // TILE + 1)
                                          for tx in range(s["x"] // TILE, (s["x"] + W - 1) // TILE + 1)):
            first["overlap"] = s["t"]
        if "sequence" not in first and s["complete"] and not s["has_key"]:
            first["sequence"] = s["t"]
    final = states[-1]
    if any(final.get(k) != v for k, v in (replay.get("expect") or {}).items()):
        first["expect"] = final["t"]
    v = sorted(({"tick": t, "kind": k} for k, t in first.items()), key=lambda x: (x["tick"], x["kind"]))
    return {"verdict": "fail" if v else "pass", "violations": v, "final": final, "error": None}, states


def main():
    cmd = sys.argv[1]
    if cmd == "replay":
        args = sys.argv[2:]
        game = "game"
        if "--game" in args:
            i = args.index("--game"); game = args[i + 1]; args = args[:i] + args[i + 2:]
        replay, out = args
        v, _ = verdict(replay, game, out)
        json.dump(v, open(os.path.join(out, "verdict.json"), "w"), sort_keys=True)
        return {"pass": 0, "fail": 1, "error": 2}[v["verdict"]]
    if cmd == "triage":
        replay, a, b, out = sys.argv[2:6]
        va, ta = verdict(replay, a, os.path.join(out, "a"))
        vb, tb = verdict(replay, b, os.path.join(out, "b"))
        div = None
        if ta is not None and tb is not None:
            for i in range(max(len(ta), len(tb))):
                if i >= len(ta) or i >= len(tb) or ta[i] != tb[i]:
                    div = i; break
        json.dump({"first_divergence_tick": div, "a": va, "b": vb}, open(os.path.join(out, "triage.json"), "w"), sort_keys=True)
        open(os.path.join(out, "triage.md"), "w").write(f"first divergence at tick {div}\n")
        return 2 if "error" in (va["verdict"], vb["verdict"]) else 0
    if cmd == "test":
        bad = 0
        for d in ("replays", "bench/replays"):
            for f in sorted(os.listdir(d)):
                v, _ = verdict(os.path.join(d, f), "game", "/tmp/qa-test-" + f)
                bad += v["verdict"] != "pass"
        return 1 if bad else 0


sys.exit(main())
