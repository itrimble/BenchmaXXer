"""HTML for the lab map (lab_map.build()). Every label that names a version, a count, an image or a host state comes
from the live inventory; the drawings only fix where the boxes sit. fonts="local" uses the dashboard's bundled
Space Grotesk and system faces (no web requests); fonts="google" is for a page published outside the lab."""
from html import escape

import lab_map_sections as sections

STATUS = {"ok": "ROCm-native", "switch": "switching", "measure": "measuring", "cpu": "CPU", "wait": "untested"}
PLAN_LABEL = {"done": "done", "doing": "in progress", "next": "next"}


def _box(x, y, w, h, title, lines=(), cls="node"):
    out = [f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="6"/>',
           f'<text class="nt" x="{x + 10}" y="{y + 19}">{escape(title)}</text>']
    out += [f'<text class="ns" x="{x + 10}" y="{y + 37 + i * 15}">{escape(line)}</text>' for i, line in enumerate(lines)]
    return "".join(out)


def _arrow(x1, y1, x2, y2, label="", lx=None, ly=None, cls="edge", marker="arr"):
    t = ""
    if label:
        t = f'<text class="el" x="{(x1 + x2) / 2 if lx is None else lx}" y="{(y1 + y2) / 2 - 5 if ly is None else ly}" text-anchor="middle">{escape(label)}</text>'
    return f'<line class="{cls}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" marker-end="url(#{marker})"/>{t}'


def _path(d, label="", lx=0, ly=0, cls="edge", marker="arr"):
    t = f'<text class="el" x="{lx}" y="{ly}">{escape(label)}</text>' if label else ""
    return f'<path class="{cls}" d="{d}" marker-end="url(#{marker})"/>{t}'


DEFS = ('<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
        '<path d="M0,0 L10,5 L0,10 z" fill="currentColor"/></marker>'
        '<marker id="arrA" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
        '<path d="M0,0 L10,5 L0,10 z" class="afill"/></marker></defs>')


def _mac(y):
    return _box(16, y, 214, 150, "MacBook Pro · controller", ["Dashboard :8767 (PWA)", "Runner, scorers, judges",
                                                              "lab.sqlite telemetry", "~/bench-data: runs, fixtures", "Lab map (this page)"], cls="node mac")


def _engines(inv):
    dirs = inv.get("dirs") or {}
    names = ["llama.cpp"] + (["Halogen"] if dirs.get("halogen") else []) + (["libstrix"] if dirs.get("libstrix") else [])
    return " · ".join(names)


def _host_now(y, inv, place):
    if not inv.get("online"):
        return (f'<rect class="host off" x="300" y="{y}" width="764" height="236" rx="10"/>'
                f'<text class="ht" x="316" y="{y + 24}">{escape(inv["host"])} · offline</text>'
                f'<text class="hs" x="316" y="{y + 42}">{escape(inv.get("error", "")[:110])}</text>')
    images = ", ".join(i.split(":")[-1] for i in inv["images"]) or "none"
    fans = "fan daemon" if inv["fand"] == "active" else "firmware fans"
    comfy = inv["comfy"]["version"] or "?"
    return "".join([
        f'<rect class="host" x="300" y="{y}" width="764" height="236" rx="10"/>',
        f'<text class="ht" x="316" y="{y + 24}">{escape(inv["host"])}</text>',
        f'<text class="hs" x="316" y="{y + 42}">{escape(inv.get("gfx") or "gpu ?")} · {inv.get("mem_gib")} GiB unified · '
        f'{inv.get("disk_free_gib")} GiB disk free · {fans} · {escape(place)}</text>',
        _box(316, y + 60, 150, 84, "Sandbox", ["podman, network=none", f"images: {images}"[:28], "work/ mounted rw"], cls="node sb"),
        _box(512, y + 60, 120, 84, "Egress gate", ["Unix sockets", "logs every hop"]),
        _box(680, y + 60, 190, 84, "LLM engine", [_engines(inv), f"{len(inv['presets'])} presets", "127.0.0.1 only"], cls="node gpu"),
        _box(900, y + 60, 148, 84, f"ComfyUI {comfy}", [":8188 " + ("listening" if inv["comfy_listening"] else "started per run"),
                                                     f"trees: {', '.join(inv['trees'])}"[:26]], cls="node gpu"),
        _box(512, y + 166, 190, 52, "Kokoro TTS · CPU", [f"{len(inv['voices'])} voices installed"]),
        _box(740, y + 166, 308, 52, "Shared GPU memory", ["GPU lock: one engine (+ Halogen) at a time"], cls="node mem"),
        _arrow(466, y + 102, 510, y + 102),
        _arrow(632, y + 88, 678, y + 88, "model", ly=y + 82),
        _path(f"M632,{y + 130} L652,{y + 130} L652,{y + 155} L974,{y + 155} L974,{y + 147}", "comfy :8188", 982, y + 162),
        _arrow(572, y + 144, 572, y + 164),
        f'<text class="el" x="580" y="{y + 158}">voice :18082</text>'])


def svg_now(invs, places):
    parts = [DEFS, _mac(206)]
    for inv, y in zip(invs[:2], (14, 286)):
        parts.append(_host_now(y, inv, places.get(inv["host"], "")))
    parts += [_path("M230,250 C262,250 270,132 314,120", "SSH: stage, run, probe, score", 246, 174),
              _path("M230,320 C262,320 270,392 314,400"),
              '<line class="link" x1="1020" y1="250" x2="1020" y2="286"/>',
              '<text class="el" x="1012" y="272" text-anchor="end">USB4 2 × 20 Gb/s · StrixFold TP2, llama.cpp RPC</text>']
    return ('<svg viewBox="0 0 1080 540" role="img" aria-label="Today: the MacBook controls two Strix Halo boxes over SSH; in each, '
            'a network-less sandbox reaches the LLM engine, ComfyUI and Kokoro only through the egress gate.">' + "".join(parts) + "</svg>")


def svg_next(invs):
    media = {m["path"].rsplit("/", 1)[-1] for inv in invs if inv.get("online") for m in inv["media"]}
    have = lambda name: "✓" if name in media else "…"
    parts = [DEFS, _mac(206),
             '<rect class="host" x="300" y="14" width="764" height="186" rx="10"/>',
             '<text class="ht" x="316" y="38">strix1 · LLM host</text>',
             '<text class="hs" x="316" y="56">the agent model under test, alone on the GPU</text>',
             _box(316, 74, 250, 106, "Agent model", ["Halogen Flash-Next (leader)", "GLM-5.3 Flash · Inkling on libstrix", "127.0.0.1, no ComfyUI beside it"], cls="node gpu"),
             _box(600, 74, 220, 106, "Decode speed-ups", ["DFlash2 draft models", "to trial on llama.cpp", "libstrix for Inkling"], cls="node gpu dash"),
             _box(852, 74, 196, 106, "Two-box models", ["DeepSeek V4.1 Flash", "StrixFold TP2 over USB4", "only when both are free"]),
             '<rect class="host" x="300" y="250" width="764" height="300" rx="10"/>',
             '<text class="ht" x="316" y="274">strix2 · media host</text>',
             '<text class="hs" x="316" y="292">ComfyUI and the sandbox together; ComfyUI only listens on loopback</text>',
             _box(316, 310, 150, 84, "Sandbox", ["bench-sandbox", "2026-11-28 (+ Three.js)"], cls="node sb"),
             _box(512, 310, 120, 84, "Egress gate", ["--model-host strix1"]),
             _box(680, 310, 368, 100, "ComfyUI · ROCm launch (measuring)",
                  [f"{have('minimax_h3_fl2va_pruned_bf16.safetensors')} H3 bf16  {have('qwen3vl_32b_minimax_h3_bf16.safetensors')} bf16 encoder  "
                   f"{have('minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors')} turbo LoRA",
                   f"{have('minimax_music3_dit_fp16.safetensors')} Music 3  {have('qwen_image_2.1_bf16.safetensors')} Qwen-Image 2.1 bf16",
                   "Comfy Kitchen hip kernels, weights resident?"], cls="node gpu accent"),
             _box(512, 430, 190, 100, "Kokoro TTS · CPU", ["28 voices, US + UK", "hash-pinned"]),
             _box(740, 430, 308, 100, "Finishing tools", ["SeedVR2: 1344×768 → 1080p", "Whisper: caption timing check", "ffmpeg · Blender VSE (in sandbox)"]),
             _arrow(466, 352, 510, 352), _arrow(632, 338, 678, 338, "comfy", ly=332),
             _arrow(572, 394, 572, 428), '<text class="el" x="580" y="418">voice</text>',
             '<path class="edge accentline" d="M572,310 C572,240 470,230 440,180" marker-end="url(#arrA)"/>',
             '<text class="el accenttext" x="586" y="236">model.sock → strix1 (ssh -W, the new hop)</text>',
             _path("M230,250 C262,250 270,132 314,127", "SSH", 262, 180), _path("M230,320 C262,320 270,352 314,352"),
             '<line class="link" x1="1020" y1="200" x2="1020" y2="250"/>',
             '<text class="el" x="1012" y="230" text-anchor="end">USB4 2 × 20 Gb/s</text>']
    return ('<svg viewBox="0 0 1080 566" role="img" aria-label="Next: strix1 runs only the model under test; strix2 runs ComfyUI '
            'with bf16 models, Kokoro and finishing tools beside the sandbox, which reaches the model on strix1.">' + "".join(parts) + "</svg>")


def _hosts_strip(invs):
    cells = []
    for inv in invs:
        if not inv.get("online"):
            cells.append(f'<div class="hostcard"><b>{escape(inv["host"])}</b><span class="pill wait">offline</span></div>')
            continue
        halogen = any(c.startswith("halogen") for c in inv["containers"])
        cells.append(
            f'<div class="hostcard"><b>{escape(inv["host"])}</b>'
            f'<span>{escape(inv.get("cpu") or "")}</span>'
            f'<span>{escape(inv.get("gfx") or "")} · torch {escape(inv.get("torch") or "?")} · ComfyUI {escape(inv["comfy"]["version"] or "?")}</span>'
            f'<span>{inv["disk_free_gib"]} of {inv["disk_gib"]} GiB free · {len(inv["voices"])} voices · '
            f'{"fan daemon" if inv["fand"] == "active" else "firmware fans"}{" · Halogen up" if halogen else ""}</span>'
            f'<span>sandbox: {escape(", ".join(inv["images"]) or "none")}</span></div>')
    return '<div class="hosts">' + "".join(cells) + "</div>"


def _catalog(groups, hosts):
    rows = []
    for g in groups:
        rows.append(f'<tr class="cap"><th colspan="5" scope="rowgroup"><span>{escape(g["cap"])}</span><em>{escape(g["use"])}</em></th></tr>')
        for r in g["rows"]:
            where = "both" if len(r["hosts"]) == len(hosts) else ", ".join(r["hosts"])
            rows.append(f'<tr><td class="m">{escape(r["model"])}</td><td>{escape(r["engine"])}</td><td>{escape(where)}</td>'
                        f'<td><span class="pill {r["rocm"]}">{STATUS[r["rocm"]]}</span></td><td>{escape(r["note"])}</td></tr>')
    return "".join(rows)


def _plan(items):
    return "".join(f'<li><span class="pill {i["status"]}">{PLAN_LABEL[i["status"]]}</span><strong>{escape(i["title"])}</strong>'
                   f'<span>{escape(i["detail"])}{(" (" + escape(i["where"]) + ")") if i["where"] else ""}</span></li>' for i in items)


FONTS = {
    "google": ('<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600;700'
               '&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@500&display=swap">'),
    "local": ('<style>@font-face{font-family:"Space Grotesk";src:url("/assets/space-grotesk.ttf") format("truetype");'
              'font-weight:300 700;font-display:swap}</style>'),
}

CSS = """
:root { --bg:#f3f5f7; --panel:#fff; --ink:#16202a; --dim:#5b6a78; --line:#d5dde4; --teal:#0f8f80; --teal-soft:#e0f3f0;
  --amber:#a86400; --amber-soft:#fbefd9; --red:#b3392f; --red-soft:#f8e2df; --violet:#6a4fc0; --violet-soft:#ece7fb;
  --display:"Space Grotesk",ui-sans-serif,system-ui,sans-serif; --body:Inter,-apple-system,BlinkMacSystemFont,system-ui,sans-serif;
  --mono:"JetBrains Mono",ui-monospace,Menlo,monospace; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --bg:#0b0f14; --panel:#131a22; --ink:#e8eef3; --dim:#93a4b3;
  --line:#253240; --teal:#3cc7b4; --teal-soft:#12312d; --amber:#f2c66d; --amber-soft:#352a12; --red:#f19a8f; --red-soft:#3a1e1b;
  --violet:#a983f2; --violet-soft:#251d3d; color-scheme:dark } }
:root[data-theme="dark"] { --bg:#0b0f14; --panel:#131a22; --ink:#e8eef3; --dim:#93a4b3; --line:#253240; --teal:#3cc7b4;
  --teal-soft:#12312d; --amber:#f2c66d; --amber-soft:#352a12; --red:#f19a8f; --red-soft:#3a1e1b; --violet:#a983f2;
  --violet-soft:#251d3d; color-scheme:dark }
body { margin:0; background:var(--bg); color:var(--ink); font:15px/1.55 var(--body); }
.wrap { max-width:1120px; margin:0 auto; padding-block:2rem 3rem; padding-left:max(16px, env(safe-area-inset-left, 0px));
  padding-right:max(16px, env(safe-area-inset-right, 0px)); display:grid; gap:2.2rem; }
header { display:grid; gap:.55rem; }
.eyebrow { font:500 .72rem/1 var(--mono); letter-spacing:.12em; text-transform:uppercase; color:var(--teal); }
h1 { font:700 clamp(2rem,4vw,2.7rem)/1.05 var(--display); letter-spacing:-.02em; margin:0; }
h2 { font:600 1.4rem/1.2 var(--display); margin:0; } h3 { font:600 1.05rem var(--display); margin:.4rem 0 0; }
p { margin:0; } .lede, .intro, .note, figcaption { color:var(--dim); max-width:78ch; }
section { display:grid; gap:.9rem; min-width:0; }
.hosts { display:grid; grid-template-columns:repeat(auto-fit, minmax(300px, 1fr)); gap:.8rem; }
.hostcard { display:grid; gap:.15rem; background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:.8rem 1rem; font-size:.85rem; min-width:0; }
.hostcard b { font:600 1.05rem var(--display); } .hostcard span { color:var(--dim); overflow-wrap:anywhere; }
figure { margin:0; background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:1rem; display:grid; gap:.7rem; min-width:0; }
.scroll { overflow-x:auto; } svg { display:block; width:100%; min-width:820px; height:auto; color:var(--ink); }
.host { fill:var(--bg); stroke:var(--line); stroke-width:1.2; } .host.off { stroke-dasharray:6 4; }
.node { fill:var(--panel); stroke:var(--line); stroke-width:1.2; } .node.mac { stroke:var(--dim); }
.node.gpu { fill:var(--teal-soft); stroke:var(--teal); } .node.sb { fill:var(--violet-soft); stroke:var(--violet); }
.node.mem { fill:var(--bg); stroke-dasharray:4 3; } .node.dash { stroke-dasharray:5 4; } .node.accent { stroke-width:2.2; }
.ht { font:700 15px var(--display); fill:currentColor; } .hs { font:400 11.5px var(--body); fill:var(--dim); }
.nt { font:600 12.5px var(--body); fill:currentColor; } .ns { font:400 11px var(--body); fill:var(--dim); }
.el { font:500 10.5px var(--mono); fill:var(--dim); }
.edge { stroke:currentColor; stroke-width:1.3; fill:none; opacity:.75; }
.link { stroke:var(--amber); stroke-width:4; stroke-dasharray:2 4; stroke-linecap:round; }
.accentline { stroke:var(--amber); stroke-width:2.4; opacity:1; } .accenttext { fill:var(--amber); font-weight:600; } .afill { fill:var(--amber); }
.plan { list-style:none; margin:0; padding:0; display:grid; }
.plan li { display:grid; grid-template-columns:7rem 1fr; gap:.1rem .8rem; padding:.5rem .2rem; border-bottom:1px solid var(--line); align-items:baseline; }
.plan li .pill { grid-row:span 2; justify-self:start; } .plan li strong { font-weight:600; } .plan li > span:last-child { color:var(--dim); grid-column:2; }
.pill { display:inline-block; font:500 .7rem/1 var(--mono); letter-spacing:.04em; text-transform:uppercase; padding:.32rem .5rem; border-radius:999px; white-space:nowrap; border:1px solid; }
.pill.ok, .pill.done { color:var(--teal); background:var(--teal-soft); border-color:var(--teal); }
.pill.measure, .pill.doing { color:var(--amber); background:var(--amber-soft); border-color:var(--amber); }
.pill.switch { color:var(--red); background:var(--red-soft); border-color:var(--red); }
.pill.cpu, .pill.wait, .pill.next { color:var(--dim); background:var(--bg); border-color:var(--line); }
.tablewrap { overflow-x:auto; background:var(--panel); border:1px solid var(--line); border-radius:12px; }
table { border-collapse:collapse; width:100%; min-width:760px; font-size:.88rem; }
th, td { text-align:left; vertical-align:top; padding:.5rem .8rem; border-bottom:1px solid var(--line); }
thead th { font:500 .72rem/1.2 var(--mono); letter-spacing:.08em; text-transform:uppercase; color:var(--dim); }
tr.cap th { background:var(--bg); padding-top:.9rem; } tr.cap span { font:600 1rem var(--display); margin-right:.7rem; }
tr.cap em { font-style:normal; color:var(--dim); font-size:.85rem; } td.m { font-weight:600; overflow-wrap:anywhere; }
@media (max-width:640px) { .plan li { grid-template-columns:1fr; } .plan li .pill { grid-row:auto; } .plan li > span:last-child { grid-column:1; } }
"""


def render(data, fonts="local", theme=None, fragment=False):
    """A full document, or with fragment=True only <title>, styles and content (for a host that adds its own skeleton)."""
    html = _render(data, fonts, theme)
    if not fragment:
        return html
    head = html.split("<head>", 1)[1].split("</head>", 1)[0]
    head = "\n".join(l for l in head.splitlines() if not l.startswith(("<meta charset", '<meta name="viewport"')))
    return head + "\n" + html.split("<body>", 1)[1].rsplit("</body>", 1)[0]


def _render(data, fonts, theme):
    invs = data["hosts"]
    names = [i["host"] for i in invs]
    places = {"strix1": "stands vertical", "strix2": "horizontal, under a monitor"}
    attr = f' data-theme="{theme}"' if theme in ("dark", "light") else ""
    return f"""<!doctype html><html lang="en"{attr}><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Strix Lab Map</title><meta name="claude:viewport-fit-sides" content="cover">
{FONTS[fonts]}<style>{CSS}</style></head><body><div class="wrap">
<header><span class="eyebrow">Local AI lab · read from the hosts {escape(data["built"])}</span><h1>Strix Lab Map</h1>
<p class="lede">What runs where today, what changes next, and every model on the boxes by capability and use. Built from a live
scan of each host, so new models appear on their own; anything no rule describes is listed as unclassified.</p></header>
{_hosts_strip(invs)}
{sections.attention(data["watch"]) if "watch" in data else ""}
<section><h2>Today</h2><p class="intro">A benchmark run never touches the network: the sandbox reaches the model, ComfyUI and
the voice server only through the egress gate's Unix sockets, and one GPU lock keeps engines from loading on top of each other.</p>
<figure><div class="scroll">{svg_now(invs, places)}</div><figcaption>Every arrow out of the sandbox passes the egress gate. The
USB4 link only carries models split across both boxes.</figcaption></figure></section>
<section><h2>Next</h2><p class="intro">For media benchmarks the boxes take roles: strix1 runs only the model under test, strix2
runs ComfyUI, the voices and the finishing tools beside the sandbox. Text-only benchmarks keep using both boxes as today.</p>
<figure><div class="scroll">{svg_next(invs)}</div><figcaption>The amber arrow is the one new edge; the runner already supports it.
A ✓ means that model file is on a host now, … that it is still to come.</figcaption></figure>
<ul class="plan">{_plan(data["plan"])}</ul></section>
{sections.readiness(data["readiness"]) if "readiness" in data else ""}
{sections.suites(data["suites"]) if "suites" in data else ""}
{sections.parity(data["watch"]["parity"], names) if "watch" in data else ""}
<section><h2>Every model, by capability</h2><p class="intro">Hosts says where each one is installed. The ROCm column says
whether the format runs natively on the GPU or is being changed.</p>
<div class="tablewrap"><table><thead><tr><th scope="col">Model</th><th scope="col">Engine and format</th><th scope="col">Hosts</th>
<th scope="col">ROCm</th><th scope="col">Use and status</th></tr></thead><tbody>{_catalog(data["groups"], names)}</tbody></table></div>
<p class="note">GGUF suits llama.cpp, whose kernels compute on quantized weights directly; in ComfyUI a GGUF file is unpacked to
16-bit on every step, which is why the media pins move to bf16. int8 is not ruled out: ComfyUI's Comfy Kitchen hip backend has
int8 kernels for this GPU.</p></section>
{sections.versions(data["versions"]) if "versions" in data else ""}
</div></body></html>"""
