"""Regenerates inputs/ (evaluator-only). Attempts come from an autopilot that searches, per obstacle, for the first
jump or duck timing that clears it on the reference model, and with probability `err` deliberately picks a timing
that fails, so deaths land at real, varied positions."""
import json
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference_sim as R  # noqa: E402


def rle(keys):
    out = []
    for k in keys:
        if out and out[-1][1] == k:
            out[-1][0] += 1
        else:
            out.append([1, k])
    return out


def attempt(c, rng, err):
    keys = []
    for o in c["obstacles"]:
        end = o["x"] + o["w"]
        ok, bad = [], []
        f = rng.choice(["", "", "R", "L"])
        for s in range(max(len(keys), (o["x"] - 200) // 5), (end + 8) // 3):
            act = ["J" + f] + [f] * 30 if o["kind"] != "bar" else ["D" + f] * 22
            trial = keys + [f] * (s - len(keys)) + act
            r = R.run_attempt(c, rle(trial))
            if r["outcome"] == "death" and r["x"] < o["x"] - 40 and r["tick"] <= len(keys):
                continue
            (ok if r["x"] > end + 24 or r["outcome"] == "finish" else bad).append((s, trial, r))
            if len(ok) >= 4:
                break
        if not ok or rng.random() < err:
            pick = rng.choice([b for b in bad if b[2]["x"] >= o["x"] - 40] or bad)
            return pick[1]
        keys = rng.choice(ok)[1]
    return keys


def attempts(seed, errs, rs):
    c, rng = R.course(seed), random.Random(rs)
    return [rle(attempt(c, rng, err)) for err in errs]


def spread(seed, atts):
    """Autopilot deaths cluster at obstacles; to push the tombstone list past 32 (and exercise eviction) most of
    the 100 attempts follow a finishing route up to a random tick and then mash random keys."""
    c, rng = R.course(seed), random.Random(78)
    fin = [a for a in atts if R.run_attempt(c, a)["outcome"] == "finish"]
    out = []
    for _ in range(93):
        base = list(R.expand(rng.choice(fin)))
        t = rng.randrange(50, len(base))
        keys = base[:t]
        while len(keys) < t + 400:
            keys += [rng.choice(["", "R", "L", "J", "JR", "JL", "D", "DR", "DL", ""])] * rng.randint(1, 12)
        out.append(rle(keys))
    return (out[:30] + fin[:3] + out[30:] + fin[3:])[:100]


def main():
    seeds = {"course": [0, 1, 7, 2026, 99, 123456789, 4294967295]}
    (HERE / "inputs" / "course-seeds.json").write_text(json.dumps(seeds) + "\n")
    sessions = {"mixed": (7, [0.6, 0.3, 0.0, 0.2, 0.0, 0.5], 1), "seed-zero": (0, [0.5, 0.0, 0.2, 0.3], 2),
                "hundred": (2026, [0.2] * 92 + [0.0] * 8, 6),
                "restart-a": (99, [0.7, 0.2, 0.0, 0.3, 0.1], 4), "restart-b": (99, [0.4, 0.0, 0.1, 0.3, 0.6, 0.0], 5)}
    only = sys.argv[1:]
    for name, (seed, errs, rs) in sessions.items():
        if only and name not in only:
            continue
        doc = {"seed": seed, "attempts": attempts(seed, errs, rs)}
        if name == "hundred":
            doc["attempts"] = spread(seed, doc["attempts"])
        if name == "mixed":
            doc["attempts"].append([[3, ""], [2, "J"], [40, "D"]])      # held J jumps once; inputs run out early
        (HERE / "inputs" / f"session-{name}.json").write_text(json.dumps(doc) + "\n")
        res, _ = R.session(doc)
        outs = [a["outcome"] for a in res["attempts"]]
        print(f"{name:10s} seed={seed} attempts={len(outs)} finishes={outs.count('finish')} markers={len(res['markers'])} "
              f"best={res['best']['outcome']}@{res['best']['tick']} causes={sorted({a.get('cause') for a in res['attempts'] if a.get('cause')})}")


if __name__ == "__main__":
    main()
