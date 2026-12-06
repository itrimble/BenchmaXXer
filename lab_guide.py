"""The lab guide every coding agent reads: what the Strix boxes run, how to use a local model for everyday coding,
and the rules that keep the benchmarks honest.

It is generated from the same scan as the lab map (lab_map.build), so the model catalog follows what is installed.
What is loaded *right now* is not written down at all: the guide tells the agent to ask the router, which probes the
boxes live. `scripts/install-agent-guide.py` puts the block between the markers below into each agent's global
instructions file on the Mac and both boxes; lab_watch reports a machine whose copy is out of date.

  python3 lab_guide.py            # print the block
"""
import hashlib
import re

START = "<!-- lab-guide:start -->"
END = "<!-- lab-guide:end -->"
ROUTER = "http://127.0.0.1:18150/v1"
DEFAULT_MODEL = "qwen4-35b-a3b"
CODING_GROUPS = ("Coding agents · one box", "Large models · two boxes", "Chat · uncensored")
# where each agent reads its global instructions; a copy goes only to an agent that is installed (its folder exists)
GUIDE_FILES = {   # sources: each CLI's own docs on strix2, 28 Nov (qwen's file name is from its code, not its docs)
    "codex": ".codex/AGENTS.md",
    "opencode": ".config/opencode/AGENTS.md",
    "claude": ".claude/CLAUDE.md",
    "grok": ".grok/rules/strix-lab.md",          # grok reads every ~/.grok/rules/*.md
    "hermes": ".hermes/SOUL.md",                 # Hermes reads AGENTS.md only in a project; SOUL.md is global
    "pi": ".pi/agent/AGENTS.md",
    "mcode": ".minimax/AGENTS.md",
    "qwen": ".qwen/QWEN.md",
}
MEDIA_GROUPS = ("Video with sound", "Images", "Music", "Speech", "Listening", "Upscaling", "Embeddings")


def _has_weights(inv, model_path):
    """True when the preset's model folder (top/name, from presets.tsv) is on the host: a preset alone is a recipe."""
    parts = (model_path or "").split("/")
    return len(parts) >= 2 and parts[1] in (inv.get("dirs") or {}).get(parts[0], [])


def _presets(rule, invs):
    """{preset name: [hosts]} for a preset rule, counting only hosts that hold the weights."""
    out = {}
    for inv in invs:
        for p in inv.get("presets") or [] if inv.get("online") else []:
            if re.search(rule["preset"], p["name"]) and _has_weights(inv, p.get("model")):
                out.setdefault(p["name"], []).append(inv["host"])
    return out


def complete(data):
    """The hosts that did not answer the scan. A guide written from a partial scan would misplace models."""
    return [i["host"] for i in data["hosts"] if not i.get("online")]


def _scores(data):
    """{model id: "99.2% of N v3 benchmarks"} from the newest same-set comparison."""
    compare = (data.get("suites") or {}).get("compare") or []
    if not compare:
        return {}
    c = compare[0]
    return {str(r["model"]).split("/")[-1]: f'{r["pct"]:g}% on the {len(c["benchmarks"])} v{c["version"]} benchmarks both scored'
            for r in c["rows"]}


def _cell(text):
    return str(text).replace("|", "/").replace("\n", " ")


def block(data):
    invs = data["hosts"]
    scores = _scores(data)
    rows = []
    import lab_map   # here, not at the top: lab_map imports this module
    for cap, _use, rules in lab_map.RULES:
        if cap not in CODING_GROUPS:
            continue
        for rule in rules:
            if "preset" not in rule:
                continue
            for name, hosts in sorted(_presets(rule, invs).items()):
                score = scores.get(name, "")   # exact: flash-next is not halogen-qwen3.8-flash-next
                rows.append(f"| `{name}` | {_cell(rule['model'])} | {_cell(rule['engine'])} | {', '.join(hosts)} | "
                            f"{_cell('; '.join(x for x in (rule['note'], score) if x))} |")
    media = []
    for group in data["groups"]:
        if group["cap"] in MEDIA_GROUPS:
            ok = [r for r in group["rows"] if r["rocm"] in ("ok", "cpu")]
            if ok:
                media.append(f"- **{group['cap']}** ({group['use']}): " + "; ".join(f"{r['model']} ({', '.join(r['hosts'])})" for r in ok))
    lines = [
        START,
        f"## The Strix lab: local models for coding (generated {data['built']} by lab_guide.py; edit that, not this block)",
        "",
        "Two BOSGAME M5 boxes, `strix1` and `strix2` (Ryzen AI Max+ 395, Radeon 8060S, 128 GB unified memory each, "
        "ROCm 10.2), run local models. They are a benchmark lab first and Ian's coding workstation second.",
        "",
        "### Using a local model",
        "",
        f"- One endpoint on every machine (the Mac and both boxes): `{ROUTER}`, OpenAI Chat Completions with streaming "
        "and tool calls, any API key string. The lab router sends each request to the box that serves the model.",
        f"- In this machine's CLI configs the provider is called `lab`; the default coding model is `{DEFAULT_MODEL}`.",
        "- Start a lab session with a launcher: `codex-lab`, `claude-lab`, `grok-lab`, `qwen-lab`, `pi-lab`, "
        "`hermes-lab` or `opencode-lab` (any model: `LAB_MODEL=glm-flash-fast codex-lab`). At start-up each one finds "
        "the MCP servers that act on accounts (trading, payments, DNS: robinhood, stripe, namecheap, cloudflare and "
        "similar names) and switches them off, or refuses to start where its CLI cannot, and turns telemetry off: a "
        "local model is easier to steer with instructions planted in a page or file. Prefer the launchers to the "
        "plain commands with a lab model.",
        "- What is loaded now: `curl -s 127.0.0.1:18150/v1/models`. Boxes, GPU locks and running benchmarks: "
        "`curl -s 127.0.0.1:18150/health`.",
        "- It passes three protocols straight through, because every engine here serves them: Chat Completions "
        "(`/v1/chat/completions`), Responses (`/v1/responses`, what Codex sends) and Anthropic Messages (`/v1/messages`). "
        "Claude Code itself stays on Anthropic; `claude-lab` starts it against the lab instead.",
        "- **503 \"benchmarks are running\"**: a scored run owns the GPUs. Do not go around the router to a model port. "
        "Ian decides whether to switch a box to coding mode (dashboard Machine Mode, or "
        "`python3 scripts/machine-mode.py regular`, which stops benchmark containers).",
        "- **404 \"not running\"**: the model is not loaded. Loading and unloading change shared machines: ask Ian, then use "
        "the dashboard (`http://127.0.0.1:8767` on the Mac, Models).",
        "",
        "### Models that can be loaded",
        "",
        "| Preset | Model | Engine | Boxes | Notes |",
        "|---|---|---|---|---|",
        *rows,
        "",
        "### Media tools on the boxes",
        "",
        *media,
        "- These run through the benchmark runner (ComfyUI on each box's `127.0.0.1:8188`, Kokoro voices through "
        "`scripts/gen-vo.py`). Pinned model files and their hashes: `hosts/media-pins.tsv`.",
        "",
        "### Rules on these machines",
        "",
        "- Servers listen on 127.0.0.1 only. No `0.0.0.0`, no tunnels, no new open ports, no sudo.",
        "- Take the GPU lock (`$XDG_RUNTIME_DIR/bench-gpu.lock`) before any GPU job. One engine per box beside Halogen "
        "or Gufo: co-loading a second model next to an alone engine wedged the GPU once.",
        "- Never stop, restart or unload what you did not start, and never touch `bench-run-*` containers.",
        "- The benchmark prompts in `prompts/` are hashed into every result: do not edit or reformat them.",
        "- The full inventory, what needs attention and the plan: the Lab map (`http://127.0.0.1:8767/#labmap` on the Mac). "
        "Details: `AGENTS.md` in `~/projects/aibenchmarksuite`.",
        END,
    ]
    return "\n".join(lines) + "\n"


def digest(text):
    """The block's hash without its generated-at line, so a rescan alone does not make every copy stale."""
    body = re.sub(r"\(generated [^)]*\)", "", text)
    return hashlib.sha256(body.encode()).hexdigest()[:16]


def splice(existing, new_block):
    """existing text with its marked block replaced by new_block, or new_block appended. Text outside stays as is."""
    if START in existing and END in existing:
        head, rest = existing.split(START, 1)
        tail = rest.split(END, 1)[1]
        return head + new_block.rstrip("\n") + tail if tail.startswith("\n") else head + new_block + tail
    sep = "" if not existing or existing.endswith("\n\n") else ("\n" if existing.endswith("\n") else "\n\n")
    return existing + sep + new_block


def file_digest(text):
    """digest() of the block in a file's text, or "missing". Mirrored in lab_map.INVENTORY_PY for the boxes."""
    have = current(text)
    return digest(have) if have else "missing"


def current(text):
    """The marked block in text, or None."""
    if START not in text or END not in text:
        return None
    return START + text.split(START, 1)[1].split(END, 1)[0] + END + "\n"


if __name__ == "__main__":
    import lab_map
    print(block(lab_map.build()), end="")
