#!/usr/bin/env python3
"""Draw the manual's diagrams and charts. Numbers are copied from named sources."""

from pathlib import Path

OUT = Path(__file__).resolve().parent / "assets"
W = 1100


def esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def svg(height, body):
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height}" viewBox="0 0 {W} {height}">
<defs>
  <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">
    <path d="M 0 1.2 L 9 5 L 0 8.8 z" fill="#1b2430"/>
  </marker>
</defs>
<style>
  text {{ font-family: Helvetica, Arial, sans-serif; fill: #1b2430; }}
  .title {{ font-size: 20px; font-weight: 700; }}
  .sub {{ font-size: 13px; fill: #3e4c60; }}
  .h {{ font-size: 15px; font-weight: 700; }}
  .p {{ font-size: 13px; fill: #243044; }}
  .s {{ font-size: 12px; fill: #243044; }}
  .muted {{ font-size: 12px; fill: #526173; }}
</style>
<rect width="100%" height="100%" fill="#f6f3ec"/>
{body}
</svg>
'''


def rect(x, y, w, h, fill="#fffdf8"):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" stroke="#1b2430" stroke-width="1.5"/>'


def text(x, y, body, cls="p"):
    return f'<text class="{cls}" x="{x}" y="{y}">{esc(body)}</text>'


def lines(x, y, rows, cls="s", step=18):
    return "".join(text(x, y + i * step, row, cls) for i, row in enumerate(rows))


def arrow(x1, y1, x2, y2):
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#1b2430" '
            f'stroke-width="1.6" marker-end="url(#arrow)"/>')


def save(name, height, body):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(svg(height, body), encoding="utf-8")


def repositories():
    body = []
    body.append(text(36, 40, "Where the manual's three trees sit", "title"))
    body.append(text(36, 64, "Drawn 29 November 2026 from the repository layout. Not a network map.", "sub"))
    cards = [
        (36, 96, "bosgame", ["guide/setup-fleet.sh is the setup entry.", "presets.tsv has 23 data rows.", "model-serve.sh starts llama.cpp and Strata.", "It exits 2 on halogen, strixfold, tensorfold, libstrix."]),
        (380, 96, "aibenchmarksuite", ["suite.json and prompts/ are the 25 tasks.", "runner/run.py runs one task in a sandbox.", "bench.py here is the shorter lab page.", "fleet.py starts no Halogen, libstrix, or StrixFold."]),
        (724, 96, "fixtures-and-judging", ["Directory aibenchmarksuite-fixtures-judging.", "fleet.py starts Halogen on 127.0.0.1:18102.", "libstrix is 127.0.0.1:18130, alone on one box.", "StrixFold pair: 127.0.0.1:18100, both empty."]),
    ]
    for x, y, title, rows in cards:
        body.append(rect(x, y, 330, 168))
        body.append(text(x + 16, y + 28, title, "h"))
        body.append(lines(x + 16, y + 54, rows))
    body.append(rect(36, 300, 1018, 150, "#fff"))
    body.append(text(52, 330, "Both M5 machines", "h"))
    body.append(lines(52, 356, [
        "SSH aliases strix1 and strix2. Model servers listen on 127.0.0.1 on the machine they run on.",
        "Each host reads presets from ~/projects/bosgame/guide, or from ~/.local/share/bosgame-guide/ if that copy is the one on disk.",
        "After a preset edit, copy presets.tsv and model-serve.sh to the host that is outside the file sync.",
        "A lab process serves the code it was started with. Restarting is a separate decision from editing the file.",
    ]))
    body.append(arrow(201, 264, 201, 300))
    body.append(arrow(545, 264, 545, 300))
    body.append(arrow(889, 264, 889, 300))
    save("diagram-repositories.svg", 480, "".join(body))


def memory():
    body = []
    body.append(text(36, 40, "Memory on one M5, and which number the page means", "title"))
    body.append(text(36, 64, "128 GB installed. The GPU ceiling is a kernel parameter, not a second disk.", "sub"))
    body.append(rect(36, 96, 700, 46, "#d9e4f2"))
    body.append(text(52, 124, "Installed RAM, about 128 GB. The probe reports about 124.4 GiB usable.", "h"))
    body.append(rect(36, 142, 656, 78, "#c5d4b8"))
    body.append(text(52, 172, "GPU-addressable slice: ttm.pages_limit=31457280", "h"))
    body.append(text(52, 196, "120 GiB. GPU pool free on Overview is free GTT, not free disk.", "p"))
    body.append(rect(692, 142, 44, 78, "#efe6d6"))
    body.append(rect(36, 250, 1020, 168))
    body.append(lines(52, 278, [
        "Free GTT and free RAM are both required before a load. GTT is borrowed from system RAM.",
        "llama.cpp and Strata add a 10 GiB allowance. It is an estimate, not a measurement.",
        "Halogen adds no allowance. The row GiB is the resident files.",
        "libstrix adds no allowance. The row GiB is 80 percent of the GPU cap. Load it alone.",
        "A llama.cpp pair wants about half the weights plus 20 GiB free on each machine.",
        "Disk is separate. Storage free is disk. It is not the GPU pool. Drawn 29 November 2026.",
    ]))
    save("diagram-memory.svg", 448, "".join(body))


def columns():
    body = []
    body.append(text(36, 36, "presets.tsv columns", "title"))
    body.append(text(36, 58, "Tab-separated. A row that sets column 8 must also fill columns 6 and 7.", "sub"))
    headers = ["1 name", "2 path", "3 vision", "4 context", "5 note", "6 boxes", "7 flags", "8 engine"]
    notes = ["preset id", "under ~/models", "- or file", "tokens", "text", "1 or 2", "- or flags", "empty = llama.cpp"]
    for i, (header, note) in enumerate(zip(headers, notes)):
        x = 28 + i * 132
        body.append(rect(x, 84, 124, 78, "#fff"))
        body.append(text(x + 10, 114, header, "h"))
        body.append(text(x + 10, 138, note, "s"))
    body.append(lines(36, 196, [
        "boxes = 2 means the preset is started across both machines. model-serve.sh refuses it unless RPC is set.",
        "engine halogen, strixfold, tensorfold, or libstrix: model-serve.sh exits 2 before it opens the file.",
        "engine strata: model-serve.sh starts Strata's own server and still names the unit llama-server-PORT.",
        "Drawn 29 November 2026 from the header comments and from model-serve.sh.",
    ], "p", 22))
    save("diagram-preset-columns.svg", 300, "".join(body))


def start_path():
    body = []
    body.append(text(36, 40, "Which program starts a preset", "title"))
    body.append(text(36, 64, "From model-serve.sh and fixtures-and-judging fleet.py, read 28 November 2026.", "sub"))
    rows = [
        (36, 100, "#e7f0e4", "empty or llama.cpp", "model-serve.sh starts llama-server.", "Loopback. Unit llama-server-PORT.", "Lab ports for the library are 18083–18099.", "Direct model-serve.sh defaults to port 18082."),
        (380, 100, "#e7f0e4", "strata", "model-serve.sh starts Strata's server.", "Same unit name as llama-server.", "The lab load path allows llama.cpp and Strata.", "Column 7 supplies the expert-cache flags."),
        (724, 100, "#f8e6d8", "halogen", "model-serve.sh exits 2. It does not open the file.", "The lab page calls halogen-serve.", "That server binds 127.0.0.1:18102.", "This suite checkout's fleet.py has no such call."),
        (36, 340, "#f8e6d8", "strixfold", "model-serve.sh exits 2.", "Library preset, two boxes.", "Load calls strixfold-serve.sh up.", "Rank 0 listens on 127.0.0.1:18100.", "Both machines must be empty."),
        (380, 340, "#f8e6d8", "tensorfold", "model-serve.sh exits 2.", "The engine can be built on the hosts.", "No preset row points at a checkpoint.", "The library does not start it."),
        (724, 340, "#f3efe4", "unknown engine", "model-serve.sh exits 2.", "The message names the engine value.", "Fix the preset row. Do not bypass the case.", "Do not point llama-server at an .hgn file."),
        (36, 580, "#f8e6d8", "libstrix", "model-serve.sh exits 2.", "The page calls libstrix-serve.", "Loopback port 18130. Load it alone.", "The row GiB is 80 percent of the GPU cap."),
    ]
    for x, y, fill, title, *notes in rows:
        body.append(rect(x, y, 330, 210, fill))
        body.append(text(x + 16, y + 32, title, "h"))
        body.append(lines(x + 16, y + 60, notes, "p", 28))
    save("diagram-start-path.svg", 830, "".join(body))


def two_box():
    body = []
    body.append(text(36, 40, "A boxes = 2 preset", "title"))
    body.append(text(36, 64, "Drawn 29 November 2026. The pair below is llama.cpp RPC. StrixFold is a different path. No address is drawn.", "sub"))
    body.append(rect(48, 100, 440, 210))
    body.append(text(64, 132, "Main host, llama.cpp", "h"))
    body.append(lines(64, 162, [
        "llama-server with --rpc",
        "Listens on 127.0.0.1",
        "Unit runs in llama-large.slice",
        "DeepSeek's row sets --lazy-mode on",
        "pair_plan keeps a running pair where it is",
    ], "p", 26))
    body.append(rect(612, 100, 440, 210))
    body.append(text(628, 132, "Worker host, llama.cpp", "h"))
    body.append(lines(628, 162, [
        "rpc-server on the Thunderbolt address only",
        "No authentication on that worker",
        "ufw must be on, at boot, default deny",
        "The main host's link address must be allowed",
        "Port on that rule: 50052",
    ], "p", 26))
    body.append(arrow(488, 200, 612, 200))
    body.append(text(508, 186, "cable", "muted"))
    body.append(rect(48, 336, 1004, 118, "#f8e6d8"))
    body.append(text(64, 366, "StrixFold is also boxes = 2. It is not this RPC pair.", "h"))
    body.append(lines(64, 394, [
        "model-serve.sh exits 2. The lab calls strixfold-serve.sh up. Rank 0 listens on 127.0.0.1:18100.",
        "Both machines must be empty of other engines. Halogen and libstrix stay one box.",
    ], "p", 26))
    body.append(lines(48, 480, [
        "llama.cpp rows: deepseek41-flash, glm-flash-2box, glm-flash-2box-fast.",
        "Clear both and load is evict: true. It unloads other llama-server units on both machines before that pair load.",
        "The firewall rule is added once by a person, with sudo. This drawing does not contain the command.",
    ], "p", 24))
    save("diagram-two-box.svg", 560, "".join(body))


def setup_up():
    body = []
    body.append(text(36, 36, "setup-fleet.sh up, in the order the script runs", "title"))
    body.append(text(36, 58, "From guide/setup-fleet.sh, the up branch, read for this edition. engines is not in this list.", "sub"))
    steps = [
        "1  up-plan.sh prints the plan and asks once",
        "2  update (on an M5, with the ROCm package list)",
        "3  base, then agents, then shell",
        "4  ssh-server, then ssh-prepare",
        "5  On an M5: memory ceiling, distro ROCm, user ROCm 10.2, runtimes",
        "6  remotion, on every machine",
        "7  TPM unlock when the disk is LUKS and a TPM 2 is present",
        "8  headless, then remote desktop, then NAS mount",
        "9  LUKS header backup when the root is encrypted",
        "10 If boot settings are not active: preboot check, then ask before reboot",
        "11 Otherwise validate: GPU test, checks, models-test if GGUF files exist, remotion-test",
    ]
    for i, step in enumerate(steps):
        y = 84 + i * 42
        body.append(rect(36, y, 1028, 34, "#fff"))
        body.append(text(52, y + 22, step, "p"))
    save("diagram-setup-up.svg", 84 + 11 * 42 + 24, "".join(body))


def decode_chart():
    # HANDOVER.md results table, 2026-11-25. First decode figure in each row.
    rows = [
        ("Halogen v2, code", 92.4, "strix2, own checkpoint, draft on"),
        ("StrixFold, code", 60.1, "both boxes, n=1"),
        ("Halogen v2, prose", 56.1, "strix2, same session"),
        ("Strata, top of range", 37.7, "strix1, after the memory cap"),
        ("StrixFold, prose", 36.7, "both boxes, n=1"),
        ("llama.cpp GGUF", 25.7, "strix2, b12670, ROCm 10.2"),
        ("llama.cpp RPC, DeepSeek", 15.0, "both boxes, source wrote ~15"),
    ]
    body = []
    body.append(text(36, 36, "Decode figures copied from HANDOVER.md", "title"))
    body.append(text(36, 58, "25 November 2026. Each note is that row's own condition. KV type is not in the table. Not a ranking.", "sub"))
    top = 88
    label_w = 250
    max_bar = 620
    for i, (label, value, note) in enumerate(rows):
        y = top + i * 52
        body.append(text(36, y + 18, label, "h"))
        body.append(text(36, y + 36, note, "muted"))
        bw = max_bar * (value / 100.0)
        body.append(rect(label_w, y, bw, 28, "#2457a6"))
        body.append(f'<text class="p" x="{label_w + bw + 10}" y="{y + 19}" fill="#1b2430">{value:g} tok/s</text>')
    body.append(text(36, top + len(rows) * 52 + 10, "Scale is 0 to 100 tok/s. The DeepSeek bar uses the figure 15 from a cell the source marked approximate.", "muted"))
    save("chart-decode-handover.svg", top + len(rows) * 52 + 36, "".join(body))


def strata_chart():
    # bosgame/docs/CHANGELOG.md, 2026-11-25, idle strix1, lowest MemAvailable.
    rows = [
        ("auto cache, first load", 1.2),
        ("explicit cache 9600", 28.1),
        ("resident experts, cache 24576", 47.3),
    ]
    body = []
    body.append(text(36, 36, "Strata on strix1: lowest MemAvailable during that test", "title"))
    body.append(text(36, 58, "Copied from bosgame/docs/CHANGELOG.md, 25 November 2026. Not remeasured for this manual.", "sub"))
    top = 96
    for i, (label, value) in enumerate(rows):
        y = top + i * 64
        body.append(text(36, y + 22, label, "h"))
        bw = 700 * (value / 50.0)
        body.append(rect(360, y, bw, 32, "#1d6b4a"))
        body.append(text(360 + bw + 12, y + 22, f"{value:g} GiB", "h"))
    body.append(text(36, top + 3 * 64 + 8, "Higher is more memory left. The preset uses the third row. GTT for that row was 52.1 GiB.", "muted"))
    save("chart-strata-memory.svg", top + 3 * 64 + 40, "".join(body))


def main():
    repositories()
    memory()
    columns()
    start_path()
    two_box()
    setup_up()
    decode_chart()
    strata_chart()


if __name__ == "__main__":
    main()
