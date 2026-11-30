#!/usr/bin/env python3
"""Render the architecture diagrams in docs/images/diagrams/ (standard library only).

  python3 docs/diagrams/render_diagrams.py

Every figure states the date its facts were read. When the lab changes (a cable, a port, a loaded model, a memory
share), edit FACTS below, re-render, and look at each SVG before committing. Colours are the dashboard's palette
(DESIGN.md); each SVG carries its own dark background, so it reads the same in GitHub's light and dark themes.
"""
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parents[1] / "images" / "diagrams"
AS_OF = "30 Nov 2026"

C = {  # DESIGN.md
    "bg": "#0b0f14", "panel": "#131a22", "raised": "#19222c", "line": "#212e3b", "strong": "#2e4052",
    "text": "#eaf0f6", "dim": "#8a9eb3", "nav": "#a8bacd",
    "teal": "#36d6c3", "blue": "#60a9ff", "green": "#4cd38c", "amber": "#f5b951", "red": "#f19186", "purple": "#a78bfa",
}
SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, system-ui, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"

FACTS = {
    "mbp": ["MacBook Pro · Apple M4 Max · 36 GB", "2.5 GbE (USB adapter)"],
    "mini": ["Mac mini · Apple M4 · 16 GB"],
    "box": ["AMD Ryzen AI Max+ 395 · 16 cores", "Radeon 8060S GPU (gfx1151)", "128 GB LPDDR5X, unified",
            "  124.4 GiB to Linux · 120 GiB GPU pool", "1.8 TB KIOXIA Exceria Plus G3 NVMe",
            "Omarchy (Arch) · kernel 7.2 · ROCm 10.2", "2.5 GbE · Wi-Fi off · Tailscale"],
    "firmware": ["BIOS: AMI 3.11 (8 May 2026) · board AXB35-02", "  UMA frame buffer 1 GiB · IOMMU on · SMT on",
                 "  boost on · Secure Boot off · fTPM on"],
    "power": {"strix1": "  power mode: not read back · ~120 W peaks",
              "strix2": "  power mode: Performance (set 25 Nov)"},
    "strix1_now": "libstrix · Inkling 2 Mini (tuned)",
    "strix2_now": "Halogen · Qwen3.8 Flash-Next (vision)",
}


class Svg:
    def __init__(self, w, h, title, subtitle):
        self.w, self.h, self.parts = w, h, []
        self.parts.append(f'<rect width="{w}" height="{h}" rx="18" fill="{C["bg"]}"/>')
        self.text(36, 50, title, 24, C["text"], weight=700)
        self.text(36, 76, subtitle, 13.5, C["dim"])
        self.text(w - 36, 50, f"as of {AS_OF}", 12, C["dim"], anchor="end", mono=True)

    def text(self, x, y, s, size=13, fill=None, weight=400, anchor="start", mono=False, italic=False):
        fam = MONO if mono else SANS
        style = ' font-style="italic"' if italic else ""
        self.parts.append(f'<text x="{x}" y="{y}" font-family="{fam}" font-size="{size}" font-weight="{weight}" '
                          f'fill="{fill or C["text"]}" text-anchor="{anchor}"{style}>{escape(s)}</text>')

    def box(self, x, y, w, h, fill=None, stroke=None, rx=12, dash=None, width=1.4):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill or C["panel"]}" '
                          f'stroke="{stroke or C["strong"]}" stroke-width="{width}"{d}/>')

    def card(self, x, y, w, h, title, lines=(), accent=None, tag=None, mono_lines=False, size=12.5, gap=19,
             fill=None, title_size=15):
        accent = accent or C["teal"]
        self.box(x, y, w, h, fill=fill)
        self.parts.append(f'<rect x="{x}" y="{y + 12}" width="4" height="{h - 24}" rx="2" fill="{accent}"/>')
        self.text(x + 18, y + 27, title, title_size, C["text"], weight=700)
        if tag:
            tw = 7.2 * len(tag) + 16
            self.parts.append(f'<rect x="{x + w - tw - 12}" y="{y + 12}" width="{tw}" height="20" rx="10" '
                              f'fill="none" stroke="{accent}" stroke-width="1"/>')
            self.text(x + w - tw / 2 - 12, y + 26, tag, 10.5, accent, anchor="middle", mono=True, weight=700)
        for i, line in enumerate(lines):
            col = C["dim"] if line.startswith("  ") else C["nav"]
            self.text(x + 18, y + 50 + i * gap, line.strip() if not mono_lines else line, size, col, mono=mono_lines)

    def pill(self, x, y, s, color, size=11):
        w = 6.9 * len(s) + 18
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="22" rx="11" fill="{C["raised"]}" '
                          f'stroke="{color}" stroke-width="1"/>')
        self.text(x + w / 2, y + 15, s, size, color, anchor="middle", mono=True, weight=700)
        return w

    def line(self, pts, color=None, width=2, dash=None, arrow_end=True, arrow_start=False):
        color = color or C["nav"]
        mid = f"a{color[1:]}"
        if mid not in "".join(self.parts[:2]):
            pass
        d = " ".join(("M" if i == 0 else "L") + f"{x},{y}" for i, (x, y) in enumerate(pts))
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        ends = (f' marker-end="url(#{mid})"' if arrow_end else "") + (f' marker-start="url(#{mid}s)"' if arrow_start else "")
        self.parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" '
                          f'stroke-linejoin="round"{dash_attr}{ends}/>')
        self.markers.add(color)

    markers = set()

    def label(self, x, y, s, color=None, size=11.5, anchor="middle", bg=True, mono=True):
        color = color or C["nav"]
        if bg:
            w = (6.9 if mono else 6.4) * len(s) * size / 11.5 + 12
            x0 = x - w / 2 if anchor == "middle" else (x - w if anchor == "end" else x - 6)
            self.parts.append(f'<rect x="{x0}" y="{y - size - 2}" width="{w}" height="{size + 8}" rx="5" '
                              f'fill="{C["bg"]}" opacity="0.92"/>')
        self.text(x, y, s, size, color, anchor=anchor, mono=mono)

    def save(self, name, aria):
        defs = []
        for col in sorted(self.markers):
            mid = f"a{col[1:]}"
            defs.append(f'<marker id="{mid}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" '
                        f'orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{col}"/></marker>')
            defs.append(f'<marker id="{mid}s" viewBox="0 0 10 10" refX="1.5" refY="5" markerWidth="7" markerHeight="7" '
                        f'orient="auto"><path d="M10,0 L0,5 L10,10 z" fill="{col}"/></marker>')
        body = "\n".join(self.parts)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
               f'viewBox="0 0 {self.w} {self.h}" role="img" aria-label="{escape(aria)}">\n'
               f'<title>{escape(aria)}</title>\n<defs>{"".join(defs)}</defs>\n{body}\n</svg>\n')
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / name).write_text(svg)
        self.markers = set()
        print(OUT / name)


def hardware():
    s = Svg(1280, 870, "The lab, physically", "Two BOSGAME M5 mini PCs, joined by two Thunderbolt cables, "
            "driven over SSH from a Mac. Nothing listens beyond 127.0.0.1 except SSH.")
    # top row: Mac, Mac mini, NAS
    s.card(36, 110, 380, 140, "MacBook Pro · controller", ["Apple M4 Max · 36 GB", "dashboard :8767 (launchd)",
           "lab router :18150 · benchmark runner", "coding CLIs via codex-lab, claude-lab …"], C["blue"], tag="MAC")
    s.card(450, 110, 360, 140, "Mac mini · sync hub", ["Apple M4 · 16 GB", "Mutagen: ~/projects → strix1, strix2",
           "nightly build diary"], C["purple"], tag="MAC")
    s.card(844, 110, 400, 140, "NAS · SMB share", ["model vault (official, abliterated, media …)",
           "mounted at /mnt/nas on both boxes", "~/bench-data snapshots · Time Machine"], C["amber"], tag="NAS")
    # LAN bus
    bus_y = 305
    s.parts.append(f'<rect x="36" y="{bus_y - 16}" width="1208" height="32" rx="16" fill="{C["raised"]}" '
                   f'stroke="{C["strong"]}"/>')
    s.text(56, bus_y + 5, "home LAN · 2.5 GbE · SSH only, one shared connection per host", 13, C["nav"], mono=True)
    s.pill(1040, bus_y - 11, "Tailscale: remote SSH", C["dim"])
    for x in (226, 630, 1044):
        s.line([(x, 250), (x, bus_y - 16)], C["nav"], arrow_end=False)
    s.label(1044, 276, "≈275 MB/s measured", C["amber"], size=11)
    # boxes
    by, bh, bw = 380, 400, 420
    for i, (x, name, now, pose) in enumerate([(36, "strix1", FACTS["strix1_now"], "stands vertical"),
                                              (824, "strix2", FACTS["strix2_now"], "lies flat, under a monitor")]):
        s.card(x, by, bw, bh, f"{name} · BOSGAME M5", FACTS["box"] + FACTS["firmware"] + [FACTS["power"][name]],
               C["teal"], gap=18.5)
        s.text(x + bw - 18, by + 27, pose, 11.5, C["dim"], anchor="end", italic=True)
        dy = by + 50 + len(FACTS["box"]) * 18.5 - 14
        s.parts.append(f'<line x1="{x + 18}" y1="{dy}" x2="{x + bw - 18}" y2="{dy}" stroke="{C["line"]}" stroke-width="1"/>')
        s.parts.append(f'<rect x="{x + 18}" y="{by + bh - 56}" width="{bw - 36}" height="38" rx="9" '
                       f'fill="{C["raised"]}" stroke="{C["green"]}" stroke-width="1"/>')
        s.text(x + 32, by + bh - 31, "loaded now", 11, C["green"], mono=True, weight=700)
        s.text(x + 112, by + bh - 31, now, 12, C["text"], weight=600)
        s.line([(x + bw / 2, bus_y + 16), (x + bw / 2, by)], C["nav"], arrow_end=False)
    # cables between the boxes
    cx0, cx1 = 36 + bw, 824
    for j, (y, col, name, l1, l2) in enumerate([
            (by + 95, C["teal"], "cable 1 · thunderbolt0", "link-local · 20 Gb/s (2 lanes × 10)",
             "llama.cpp RPC :50052 · StrixFold :18110–18119"),
            (by + 205, C["purple"], "cable 2 · thunderbolt1", "own /30 subnet · 20 Gb/s (2 lanes × 10)",
             "StrixFold second link :18120 (striped)")]):
        s.parts.append(f'<path d="M{cx0},{y} C{cx0 + 70},{y} {cx1 - 70},{y} {cx1},{y}" fill="none" stroke="{col}" '
                       f'stroke-width="5" stroke-linecap="round"/>')
        for xx in (cx0, cx1):
            s.parts.append(f'<rect x="{xx - 7}" y="{y - 9}" width="14" height="18" rx="3" fill="{col}"/>')
        mx = (cx0 + cx1) / 2
        s.text(mx, y - 46, name, 12.5, col, anchor="middle", mono=True, weight=700)
        s.text(mx, y - 28, l1, 11, C["nav"], anchor="middle", mono=True)
        s.text(mx, y + 30, l2, 11, C["dim"], anchor="middle", mono=True)
    s.text(640, by + 30, "USB4 / Thunderbolt", 12, C["dim"], anchor="middle", italic=True)
    s.text(640, by + 300, "≈1.8 GB/s per link measured", 11.5, C["dim"], anchor="middle", italic=True)
    s.text(36, 840, "Addresses are left out on purpose. Package power peaks near 120 W per box under load "
           "(sensor reading, not a wall meter).", 12, C["dim"], italic=True)
    s.save("lab-hardware.svg", "The lab's hardware: a MacBook Pro controller, a Mac mini sync hub and a NAS on a "
           "2.5 GbE home LAN, and two BOSGAME M5 mini PCs joined by two Thunderbolt cables.")


def software():
    s = Svg(1280, 900, "What runs where", "Every service binds 127.0.0.1. The controller reaches each box over "
            "SSH; coding traffic reaches a model through the lab router.")
    rows = [(162, 128), (306, 84), (406, 196), (618, 108), (742, 88)]   # shared row grid (y, height)
    s.box(36, 110, 330, 740, fill=C["panel"])
    s.text(56, 140, "CONTROLLER · MacBook Pro", 13, C["blue"], mono=True, weight=700)
    ctl = [((162, 128), "Dashboard", ["bench.py web :8767", "  model library, live sessions,", "  leaderboard, judging"], C["teal"]),
           ((306, 84), "Lab router :18150", ["used by codex-lab, claude-lab, pi-lab …", "  Chat · Responses · Messages"], C["blue"]),
           ((406, 320), "Benchmark runner", ["runner/run.py", "  one task, one agent, one model,", "  one time budget",
                                              "", "suites, matrices, overnight", "  schedules, smart resume", "",
                                              "takes the host's GPU lock", "  before staging anything",
                                              "", "every run ends in", "  runs/<id>/receipt.json"], C["purple"]),
           ((742, 88), "Data", ["~/bench-data + SQLite index", "  runs, receipts, telemetry"], C["amber"])]
    for (y, h), t, lines, col in ctl:
        s.card(56, y, 290, h, t, lines, col, size=12)
    for x, name, now in [(430, "strix1", "libstrix :18130 · Inkling 2 Mini (tuned)"),
                         (860, "strix2", "Halogen :18102 · Qwen3.8 Flash-Next")]:
        s.box(x, 110, 384, 740, fill=C["panel"])
        s.text(x + 20, 140, f"MODEL HOST · {name}", 13, C["teal"], mono=True, weight=700)
        host = [("Model server (one at a time)", ["running: " + now, "  can load: llama.cpp :18083–18099,",
                                                  "  Halogen :18102, libstrix :18130,", "  StrixFold two-box :18100"], C["green"]),
                ("Lab router :18150 + peer script", ["local models over loopback,", "  the other box's via ssh -W"], C["blue"]),
                ("Benchmark sandbox (podman)", ["agent CLI · --network=none", "  egress gate (runner/egress.py):",
                                                "  model.sock → one model port", "  proxy.sock → provider TLS only",
                                                "  comfy.sock → ComfyUI :8188", "scorer: second sandbox, no network"], C["purple"]),
                ("GPU lock · machine mode", ["$XDG_RUNTIME_DIR/bench-gpu.lock", "  one GPU job at a time",
                                             "  coding mode pauses benchmarks"], C["amber"]),
                ("probe_host.py (stdlib)", ["piped over SSH: models, memory,", "  sensors, GTT, link state"], C["teal"])]
        for (y, h), (t, lines, col) in zip(rows, host):
            s.card(x + 20, y, 344, h, t, lines, col, size=12)
    def across(row, label, col, back=False, dash=None, off=0):
        y = rows[row][0] + rows[row][1] / 2 + off
        s.line([(346, y), (450, y)], col, arrow_start=back, arrow_end=not back or False, dash=dash)
        s.label(398, y - 10, label, col, size=10.5)
    across(0, "ssh: load", C["teal"])
    across(1, "ssh -W", C["blue"])
    across(2, "stage · run", C["purple"], off=-30)
    across(2, "copy out", C["purple"], back=True, off=30)
    s.line([(346, rows[3][0] + 50), (450, rows[3][0] + 50)], C["amber"])
    s.label(398, rows[3][0] + 40, "lock", C["amber"], size=10.5)
    s.line([(450, rows[4][0] + 44), (346, rows[4][0] + 44)], C["teal"])
    s.label(398, rows[4][0] + 34, "probe · telemetry", C["teal"], size=10.5)
    for row, label, col, dash in [(0, "Thunderbolt", C["teal"], "5 5"), (1, "peer · LAN", C["blue"], None)]:
        y = rows[row][0] + rows[row][1] / 2
        s.line([(814, y), (880, y)], col, arrow_start=True, dash=dash)
        s.label(847, y - 10, label, col, size=10)
    s.text(36, 878, "Arrows drawn to strix1 go to strix2 the same way. Runner and dashboard can also run on a box "
           "itself, reaching it without SSH. Dashed: the Thunderbolt link used by two-box engines.", 12, C["dim"],
           italic=True)
    s.save("software-architecture.svg", "Software architecture: the controller runs the dashboard, lab router, "
           "benchmark runner, coding CLIs and data store; each model host runs one model server, a lab router, the "
           "podman benchmark sandbox with its egress gate, the GPU lock and the host probe.")


def run_lifecycle():
    s = Svg(1280, 650, "One benchmark run", "One task, one agent, one model, one time budget. Anything that can "
            "be refused is refused before the GPU lock; anything after it ends in a receipt.")
    lanes = [("CONTROLLER", C["blue"], 106, 132), ("MODEL HOST", C["teal"], 250, 132),
             ("SANDBOX · no network", C["purple"], 394, 180)]
    for name, col, y, h in lanes:
        s.box(36, y, 1208, h, fill=C["panel"], stroke=C["line"])
        s.text(52, y + 22, name, 11.5, col, mono=True, weight=700)
    steps = [(0, "1  Preflight", ["host mode, model up,", "fixture + plate hashes"]),
             (1, "2  GPU lock", ["wait for it; refuse", "if a model is loading"]),
             (1, "3  Stage", ["empty workspace,", "fixtures, hashed prompt"]),
             (2, "4  Agent works", ["until done or budget;", "egress gate only exit"]),
             (1, "5  Copy out", ["workspace archive,", "transcript, tokens"]),
             (2, "6  Score", ["score.py, second", "sandbox, no network"]),
             (0, "7  Receipt", ["runs/<id>/receipt.json", "leaderboard, judging"])]
    cw, pitch, x0, ch = 154, 166, 52, 84
    boxes = []
    for i, (lane, title, lines) in enumerate(steps):
        x, y = x0 + i * pitch, lanes[lane][2] + 36
        s.card(x, y, cw, ch, title, lines, lanes[lane][1], size=11, gap=16, title_size=13.5)
        boxes.append((x, y))
    for (xa, ya), (xb, yb) in zip(boxes, boxes[1:]):
        ma, mb, ex = ya + ch / 2, yb + ch / 2, xb - 6
        pts = [(xa + cw, ma), (ex, ma), (ex, mb), (xb, mb)] if ma != mb else [(xa + cw, ma), (xb, mb)]
        s.line(pts, C["nav"], width=1.8)
    x4, y4 = boxes[3]
    yb = y4 + ch
    s.parts.append(f'<path d="M{x4 + cw - 24},{yb} C{x4 + cw - 24},{yb + 44} {x4 + 24},{yb + 44} {x4 + 24},{yb + 4}" '
                   f'fill="none" stroke="{C["amber"]}" stroke-width="1.8" stroke-dasharray="5 4" '
                   f'marker-end="url(#a{C["amber"][1:]})"/>')
    s.markers.add(C["amber"])
    s.label(x4 + cw / 2, yb + 52, "loop · stall · crash → resume, up to 3×", C["amber"], size=10.5)
    s.text(36, 612, "Final endings: a clean exit 0, a timeout, or a provider quota stop. Movie Trailer: Last Train "
           "Below is refused at step 1 when its reference plates are missing.", 12, C["dim"], italic=True)
    s.save("run-lifecycle.svg", "The life of one benchmark run across controller, model host and sandbox: "
           "preflight, GPU lock, stage, agent works, copy out, score, receipt.")


def two_box():
    s = Svg(1280, 520, "Three ways the two boxes work together", "Today each box serves its own model. "
            "For models too big for one box, the Thunderbolt cables join them.")
    cols = [("One model per box", C["green"], "today",
             ["strix1: Inkling 2 Mini (libstrix)", "strix2: Halogen Qwen3.8 Flash-Next", "",
              "lab router sends each request", "  to the box that serves the model", "benchmarks can run on both at once"]),
            ("llama.cpp RPC", C["teal"], "glm-flash-2box",
             ["main serves the API; the worker lends", "  its GPU through rpc-server:", "  :50052, bound to thunderbolt0 only",
              "  ufw admits the peer and nothing else", "", "GLM-5.3 Flash two-box presets;", "  either box can be the main"]),
            ("StrixFold tensor parallel", C["purple"], "TP2",
             ["two ranks; every layer split across", "  both GPUs", "control/data :18110–18111 (cable 1)",
              "second link :18120 (cable 2), striped:", "  upstream +6–7% decode, +14–16% prefill", "DeepSeek V4.1 Flash · needs both GPUs"])]
    for i, (t, col, tag, lines) in enumerate(cols):
        x = 36 + i * 410
        s.card(x, 110, 388, 330, t, lines, col, tag=tag, size=12.5, gap=21)
        # the pair, with each box's role in this mode
        roles = [("Inkling 2 Mini", "Halogen"), ("main · API", "worker · GPU"), ("rank 0", "rank 1")][i]
        y = 336
        for j in range(2):
            bx = x + 34 + j * 200
            s.box(bx, y, 120, 70, fill=C["raised"], stroke=col, rx=10)
            s.text(bx + 60, y + 30, f"strix{j + 1}", 13, C["text"], anchor="middle", weight=700)
            s.text(bx + 60, y + 50, roles[j], 10.5, C["dim"], anchor="middle", mono=True)
        lx0, lx1 = x + 154, x + 234
        if i == 0:
            s.text((lx0 + lx1) / 2, y + 40, "no link", 10.5, C["dim"], anchor="middle", italic=True)
        elif i == 1:
            s.line([(lx0, y + 35), (lx1, y + 35)], col)
            s.text((lx0 + lx1) / 2, y + 24, "tb0", 10.5, col, anchor="middle", mono=True)
        else:
            s.line([(lx0, y + 22), (lx1, y + 22)], C["teal"], arrow_start=True)
            s.line([(lx0, y + 50), (lx1, y + 50)], C["purple"], arrow_start=True, dash="4 3")
            s.text((lx0 + lx1) / 2, y + 15, "tb0", 10, C["teal"], anchor="middle", mono=True)
            s.text((lx0 + lx1) / 2, y + 66, "tb1", 10, C["purple"], anchor="middle", mono=True)
    s.text(36, 480, "rpc-server has no authentication, so it is bound to the Thunderbolt address and allowed only "
           "from the peer.", 12, C["dim"], italic=True)
    s.save("two-box.svg", "Three ways the two boxes work together: one model per box, llama.cpp RPC over "
           "thunderbolt0, and StrixFold tensor parallel striped over both Thunderbolt cables.")


MEM = {   # GiB, read on 30 Nov 2026 (sysfs mem_info_gtt_used, /proc/meminfo, fincore, vLLM start-up log)
    "time": "12:40 CST",
    "strix1": [(93.9, "teal", "GPU allocations (GTT)"), (14.0, "blue", "file cache"), (3.3, "green", "free"),
               (13.2, "strong", "OS, apps")],
    "strix2": [(27.4, "teal", "GPU (GTT)"), (61.5, "purple", "checkpoint, mapped from disk"), (12.0, "blue", "other cache"),
               (12.3, "green", "free"), (11.2, "strong", "OS, apps")],
    "vllm": [(21.4, "blue", "weights + runtime"), (68.9, "purple", "KV cache · 427K tokens"), (2.1, "amber", "")],
    "avail": {"strix1": [("start-up 09:48", 15.9), ("8K prompt", 13.3), ("12:40", 12.7)],
              "strix2": [("idle and 8K prompt, flat", 80.6)]},
}


def memory():
    s = Svg(1280, 740, "Where the memory goes on each M5", "Both boxes have 124.4 GiB visible to Linux, and up to 120 "
            "GiB of it can be mapped for the GPU. The two engines use it very differently.")
    x0, w, total = 60, 1160, 124.4

    def bar(y, segs, label, scale=total, h=46):
        s.text(x0, y - 12, label, 12.5, C["nav"], weight=600)
        x = x0
        for gib, col, name in segs:
            col = C[col]
            ww = w * gib / scale
            ink = C["nav"] if col in (C["line"], C["strong"]) else C["bg"]
            s.parts.append(f'<rect x="{x}" y="{y}" width="{ww}" height="{h}" fill="{col}" opacity="0.88" '
                           f'stroke="{C["bg"]}" stroke-width="2"/>')
            if ww > 64 and name:
                s.text(x + 9, y + 20, name, 11.5, ink, weight=700)
                s.text(x + 9, y + 37, f"{gib:g} GiB", 11, ink, mono=True)
            elif ww > 34:
                s.text(x + 6, y + 28, f"{gib:g}", 10.5, ink, mono=True)
            x += ww

    bar(140, MEM["strix1"], f"strix1 · libstrix (vLLM) · Inkling 2 Mini, tuned  ({MEM['time']})")
    fx = x0 + w * (93.9 + 14.0) / total + w * 3.3 / total / 2
    s.text(fx, 202, "3.3 free", 10.5, C["green"], anchor="middle", mono=True)
    bar(232, MEM["strix2"], f"strix2 · Halogen 0.21 · Qwen3.8 Flash-Next with vision  ({MEM['time']})")
    s.text(x0 + w, 300, "free = MemFree; the checkpoint is 60.7 of 62.1 GiB resident, plus the 0.8 GiB vision tower",
           10.5, C["dim"], anchor="end", mono=True)
    # vLLM's reservation on strix1
    bar(370, MEM["vllm"] + [(32.0, "line", "outside vLLM's 0.77 share")],
        "strix1, inside vLLM's reservation: 0.77 × 120 GiB = 92.4 GiB (LIBSTRIX_GPU_UTIL=0.77)")
    s.text(x0 + w * 92.4 / total + 6, 440, "peak activations 2.1 GiB", 11, C["amber"], mono=True)
    s.text(x0, 470, "strix2's 27.4 GiB is Halogen's own pool (KV for 524,288 positions in bf16, 4 slots, plus scratch). "
           "It is allocated at start and did not move under an 8K-token prompt.", 11.5, C["dim"])
    # MemAvailable for both, against strix1's guard
    y, scale = 540, 90.0
    s.text(x0, y - 14, "Room left for the host (MemAvailable), 0–90 GiB", 12.5, C["nav"], weight=600)
    for k, (name, marks, col) in enumerate([("strix1", MEM["avail"]["strix1"], C["green"]),
                                            ("strix2", MEM["avail"]["strix2"], C["green"])]):
        yy = y + k * 80
        s.text(x0, yy + 24, name, 12.5, C["text"], weight=700)
        bx, bw = x0 + 70, w - 70
        s.parts.append(f'<rect x="{bx}" y="{yy}" width="{bw}" height="36" rx="8" fill="{C["panel"]}" '
                       f'stroke="{C["line"]}"/>')
        hi = max(v for _, v in marks)
        s.parts.append(f'<rect x="{bx}" y="{yy}" width="{bw * hi / scale}" height="36" rx="8" fill="{col}" '
                       f'opacity="0.45"/>')
        for lab, v in marks:
            mx = bx + bw * v / scale
            s.parts.append(f'<line x1="{mx}" y1="{yy}" x2="{mx}" y2="{yy + 36}" stroke="{C["text"]}" stroke-width="1.5"/>')
        if name == "strix1":
            s.text(bx + bw * 18 / scale, yy + 23, "   ·   ".join(f"{lab}: {v:g} GiB" for lab, v in marks), 11,
                   C["text"], mono=True)
        else:
            lab, v = marks[0]
            s.text(bx + bw * v / scale - 8, yy + 23, f"{v:g} GiB, {lab}", 11, C["bg"], anchor="end", mono=True,
                   weight=700)
        if name == "strix1":
            gx = bx + bw * 9 / scale
            s.line([(gx, yy - 8), (gx, yy + 44)], C["red"], width=2.5, arrow_end=False)
            s.text(gx - 6, yy + 54, "9 GiB guard: libstrix stops itself below this", 11, C["red"], mono=True,
                   weight=700)
    s.text(36, 712, "At the recipe's 0.80 share strix1 fell to 8–9 GiB and the guard stopped the server twice on 30 Nov; "
           "0.77 leaves about 4 GiB more. strix2 has about 80 GiB to spare.", 12, C["dim"], italic=True)
    s.save("memory-budget.svg", "Memory on both M5s: strix1 runs tuned Inkling 2 Mini in vLLM with 93.9 GiB of GPU "
           "allocations and 12 to 16 GiB left for the host against a 9 GiB guard; strix2 runs Halogen with a 27.4 GiB "
           "GPU pool, its 62 GiB checkpoint mapped from disk, and 80.6 GiB available.")


if __name__ == "__main__":
    hardware()
    software()
    run_lifecycle()
    two_box()
    memory()
