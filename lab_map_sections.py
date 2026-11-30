"""Lab-map sections for the checks: needs attention, host parity, benchmark readiness, suites, versions.
Each takes the data lab_map.build() collected and returns an HTML string; lab_map_render places them."""
import time
from html import escape


def _n(value, default=0):
    """A number from a receipt or score file, or default: never markup."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default

LEVEL = {"warn": ("measure", "check"), "info": ("cpu", "note")}


def attention(watch):
    items = watch["items"]
    if not items and not watch["parity"]:
        return ('<section><h2>Needs attention</h2><p class="intro">Nothing: no orphaned processes, no heat or disk warnings, '
                'and both hosts hold the same files.</p></section>')
    rows = "".join(f'<li><span class="pill {LEVEL[i["level"]][0]}">{LEVEL[i["level"]][1]}</span>'
                   f'<strong>{escape(i["host"])} · {escape(i["kind"])}</strong>'
                   f'<span>{escape(i["text"])}{(" — " + escape(i["fix"])) if i["fix"] else ""}</span></li>' for i in items)
    if watch["parity"]:
        rows += (f'<li><span class="pill measure">check</span><strong>host parity</strong>'
                 f'<span>{len(watch["parity"])} differences between the hosts (table below); '
                 f'scripts/sync-pins.py --apply copies pinned files across</span></li>')
    return f'<section><h2>Needs attention</h2><ul class="plan">{rows}</ul></section>'


def parity(rows, hosts):
    if not rows:
        return ""
    cols = hosts + (["Mac"] if any("Mac" in r["values"] for r in rows) else [])
    head = "".join(f'<th scope="col">{escape(c)}</th>' for c in cols)
    body = ""
    for r in rows:
        cells = "".join(f'<td>{escape(str(r["values"].get(c, "") or "—"))}</td>' for c in cols)
        body += f'<tr><td class="m">{escape(r["item"])}</td>{cells}<td>{escape(r.get("fix", ""))}</td></tr>'
    return (f'<section><h2>Host parity</h2><p class="intro">Anything that differs between the hosts. Pinned model files '
            f'are listed in hosts/media-pins.tsv; scripts/sync-pins.py copies them host to host and re-hashes them, and '
            f'skips a host that is running a benchmark.</p><div class="tablewrap"><table><thead><tr><th scope="col">Item</th>'
            f'{head}<th scope="col">Fix</th></tr></thead><tbody>{body}</tbody></table></div></section>')


def readiness(rows):
    body = ""
    for r in rows:
        if r["fixture"] == "blocked":
            state = f'<span class="pill switch">blocked</span><span class="sub">{escape(r["blocked"] or "")}</span>'
        elif r["class"] == "blocked":
            state = '<span class="pill measure">single runs</span><span class="sub">kept out of suites</span>'
        else:
            state = '<span class="pill ok">ready</span>'
        prompt = '<span class="pill ok">frozen</span>' if r["prompt_ok"] else f'<span class="pill measure">check</span><span class="sub">{escape(r["prompt"])}</span>'
        scores = "; ".join(f'{escape(str(m).split("/")[-1])} {_n(c["score"]):g}/{_n(c["of"]):g}{" ⏱" if c["timed_out"] else ""}'
                           f'{"" if c["prompt_version"] == 3 else " (v" + escape(str(c["prompt_version"])) + ")"}'
                           for m, c in sorted(r["scores"].items(), key=lambda kv: -_n(kv[1]["when"])))
        body += (f'<tr><td class="m">{escape(r["id"])}</td><td>{state}</td><td>{escape(r["fixture"])}</td>'
                 f'<td>{"yes" if r["scorer"] else "no"}</td><td>{prompt}</td><td>{scores or "—"}</td></tr>')
    ready = sum(1 for r in rows if r["fixture"] != "blocked" and r["class"] != "blocked")
    return (f'<section><h2>Benchmark readiness</h2><p class="intro">{ready} of {len(rows)} benchmarks are ready for suites. '
            f'Computed by the runner itself: the fixture must resolve, a scorer must exist, and the v3 prompt must still hash '
            f'to the frozen value in the prompts tracker. Latest scored result per model; ⏱ ran out of time.</p>'
            f'<div class="tablewrap"><table><thead><tr><th scope="col">Benchmark</th><th scope="col">State</th>'
            f'<th scope="col">Fixture</th><th scope="col">Scorer</th><th scope="col">Prompt</th><th scope="col">Latest</th>'
            f'</tr></thead><tbody>{body}</tbody></table></div></section>')


def suites(report):
    parts = []
    for c in report["compare"][:2]:
        rows = "".join(f'<tr><td class="m">{escape(str(r["model"]).split("/")[-1])}</td><td>{_n(r["pct"]):g}%</td>'
                       f'<td>{_n(r["got"]):g} / {_n(r["of"]):g}</td><td>{int(_n(r["timeouts"]))}</td>'
                       f'<td>{int(_n(r["avg_min"]))} min</td></tr>' for r in c["rows"])
        parts.append(f'<h3>Prompt v{escape(str(c["version"]))}: the {len(c["benchmarks"])} benchmarks every model has scored</h3>'
                     f'<div class="tablewrap"><table><thead><tr><th scope="col">Model</th><th scope="col">Score</th>'
                     f'<th scope="col">Points</th><th scope="col">Out of time</th><th scope="col">Average run</th></tr></thead>'
                     f'<tbody>{rows}</tbody></table></div>')
    def line(s):
        models = escape(", ".join(str(m).split("/")[-1] for m in s["models"]))
        failed = ""
        if s["failed"]:
            reasons = escape(", ".join(f"{k} ×{int(_n(v))}" for k, v in s["reasons"].items()))
            failed = f", {int(_n(s['failed']))} failed ({reasons})"
        return (f'<li><span class="pill {"done" if not s["failed"] else "doing"}">v{escape(str(s["version"] or "?"))}</span>'
                f'<strong>{escape(str(s["suite"]))}</strong><span>{models} · {int(_n(s["scored"]))} scored, '
                f'{int(_n(s["timeouts"]))} out of time{failed} · last {time.strftime("%d %b %H:%M", time.localtime(_n(s["ended"])))}</span></li>')
    recent = "".join(line(s) for s in report["suites"][:6])
    return (f'<section><h2>Suites</h2><p class="intro">Recomputed from the receipts on every scan, so a suite is summarised '
            f'as soon as its last run lands. Models are compared only on benchmarks they all scored at the same prompt version.</p>'
            f'{"".join(parts)}<ul class="plan">{recent}</ul></section>')


def versions(report):
    rows = ""
    for r in report["rows"]:
        pill = {"current": "ok", "behind": "measure", "pinned": "cpu"}.get(r["state"], "wait")
        inst = ", ".join(f"{h}: {v}" for h, v in r["installed"].items()) if len(set(map(str, r["installed"].values()))) > 1 \
            else str(next(iter(r["installed"].values()), "") or "?")
        rows += (f'<tr><td class="m">{escape(r["name"])}</td><td>{escape(inst)}</td><td>{escape(r["latest"] or "—")}</td>'
                 f'<td><span class="pill {pill}">{escape(r["state"])}</span><span class="sub">{escape(r["detail"] or r["error"] or "")}</span></td></tr>')
    when = time.strftime("%d %b %H:%M", time.localtime(report["checked"])) if report["checked"] else "not yet"
    return (f'<section><h2>Versions</h2><p class="intro">Report only: upgrading an engine in the middle of a suite changes '
            f'its results, so upgrades happen between suites, by hand. Latest versions checked {when}; refreshed weekly.</p>'
            f'<div class="tablewrap"><table><thead><tr><th scope="col">Tool</th><th scope="col">Installed</th>'
            f'<th scope="col">Latest</th><th scope="col">State</th></tr></thead><tbody>{rows}</tbody></table></div></section>')
