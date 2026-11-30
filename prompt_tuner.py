#!/usr/bin/env python3
"""Reformat a prompt a person typed for one local engine, harness, and model.

This is for the lab page and a coding CLI. It does not rewrite benchmarks/<id>/task.md.
Those bytes are hashed, and a tuned copy would change the receipt.

Nothing here starts a server, opens SSH, or reads a GPU. Server hints are advice
for the caller. They are not applied.

Plan-then-write follows the mode. A coding session on libstrix or Halogen turns it
on when the prompt asks for a file and that ask is not negated. A dashboard check,
a capture, and a sandbox run leave it off unless the caller opts in, and only on
libstrix or Halogen. A 96-token check cannot opt in. Asking for the step on
another engine leaves it off.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ENGINES = ("llama.cpp", "halogen", "libstrix", "strixfold", "strata", "tensorfold")
HARNESSES = ("dashboard-check", "dashboard-capture", "sandbox", "coding-cli")

ENGINE_ALIASES = {
    "": "llama.cpp",
    "llama": "llama.cpp",
    "llama.cpp": "llama.cpp",
    "llamacpp": "llama.cpp",
    "gguf": "llama.cpp",
    "halogen": "halogen",
    "libstrix": "libstrix",
    "vllm": "libstrix",
    "strixfold": "strixfold",
    "strata": "strata",
    "tensorfold": "tensorfold",
}
HARNESS_ALIASES = {
    "dashboard-check": "dashboard-check",
    "dashboard": "dashboard-check",
    "check": "dashboard-check",
    "smoke": "dashboard-check",
    "quick-check": "dashboard-check",
    "app": "dashboard-check",
    "dashboard-capture": "dashboard-capture",
    "capture": "dashboard-capture",
    "sandbox": "sandbox",
    "bench": "sandbox",
    "runner": "sandbox",
    "coding-cli": "coding-cli",
    "cli": "coding-cli",
    "claude": "coding-cli",
    "codex": "coding-cli",
    "grok": "coding-cli",
    "pi": "coding-cli",
    "opencode": "coding-cli",
    "hermes": "coding-cli",
    "qwen": "coding-cli",
    "cursor": "coding-cli",
    "deepseek": "coding-cli",
}
HARNESS_OUTPUT_CAP = {
    "dashboard-check": 96,
    "dashboard-capture": 1024,
    "sandbox": None,
    "coding-cli": None,
}

_NEG = re.compile(r"(?i)\b(no|not|without|never|don't|do not)\b")
IPERF = re.compile(r"(?i)\biperf3?\b")
GBE = re.compile(r"(?i)2\.5\s*GbE|gigabit ethernet")
BIND = re.compile(r"0\.0\.0\.0")
DISCRETE = re.compile(r"(?i)\bdiscrete GPU\b|\bseparate VRAM\b")
WEIGHT = re.compile(
    r"(?i)\b40\s*GB\b.{0,48}\b(?:weights|KV|LLM)\b|\b(?:LLM|weights|KV)\b.{0,48}\b40\s*GB\b"
)
SUDO = re.compile(r"\bsudo\b")
THINK = re.compile(r"enable_thinking")
SPEED = re.compile(r"(?i)\b100\s*tok(?:ens)?/s\b")
EFFORT = re.compile(r"reasoning_effort")
# Engines where a thinking cap is a server knob this lab has actually used.
_PLAN_ENGINES = frozenset({"libstrix", "halogen"})
PLAN_TOKENS = 4096
_ARTIFACT = re.compile(
    r"(?i)(?:"
    r"\b(?:index\.html|self-contained|single[\s-]?file|one[\s-]?file)\b"
    r"|\b(?:write|implement|build|create)\b.{0,48}\b(?:file|app|game|script|page|html)\b"
    r"|\b[\w./-]+\.(?:html|py|js|ts|tsx|css|rs|go|sh)\b"
    r")"
)

LINK = "The machines are already linked. Do not run a bandwidth test, and do not assume an Ethernet rate."
POOL = "Do not reserve a fixed weight cap. Check free memory first. The pool is shared."
LOOPBACK = "Model servers listen on 127.0.0.1 only."
NOSUDO = "Do not use sudo."
_SENTENCES = {LINK, POOL, LOOPBACK, NOSUDO}


@dataclass
class TuneResult:
    prompt: str
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    engine: str = ""
    harness: str = ""
    model: str = ""
    context_tokens: int | None = None
    max_output_tokens: int | None = None
    server_hints: dict = field(default_factory=dict)
    expanded: str = ""

    def as_dict(self) -> dict:
        return {
            "prompt": self.prompt,
            "expanded": self.expanded,
            "warnings": self.warnings,
            "notes": self.notes,
            "engine": self.engine,
            "harness": self.harness,
            "model": self.model,
            "context_tokens": self.context_tokens,
            "max_output_tokens": self.max_output_tokens,
            "server_hints": self.server_hints,
        }


def canonical_engine(name: str) -> str:
    key = (name or "").strip().lower()
    if key not in ENGINE_ALIASES:
        raise ValueError(f"unknown engine {name!r}; expected one of {', '.join(ENGINES)}")
    return ENGINE_ALIASES[key]


def canonical_harness(name: str) -> str:
    key = (name or "").strip().lower()
    if key not in HARNESS_ALIASES:
        raise ValueError(f"unknown harness {name!r}; expected one of {', '.join(HARNESSES)}")
    return HARNESS_ALIASES[key]


def lookup_preset(model: str, presets_path: Path | None = None) -> dict | None:
    """Name, engine, context, vision, boxes, and a server effort flag.

    Column 6 in the file header is boxes (1-indexed). The note column is ignored
    so a speed figure in a comment cannot enter the prompt. The flag string is
    not returned either.
    """
    path = presets_path or Path.home() / "projects/bosgame/guide/models/presets.tsv"
    if not model or not path.is_file():
        return None
    want = model.split("/")[-1]
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line or line.startswith("#"):
            continue
        cols = [part.strip() for part in line.split("\t")]
        if not cols or cols[0] != want:
            continue
        raw_engine = cols[7] if len(cols) > 7 else ""
        engine = canonical_engine(raw_engine) if raw_engine not in ("", "-") else "llama.cpp"
        context = int(cols[3]) if len(cols) > 3 and cols[3].isdigit() else None
        vision = bool(len(cols) > 2 and cols[2] not in ("", "-"))
        boxes = int(cols[5]) if len(cols) > 5 and cols[5].isdigit() else 1
        flags = cols[6] if len(cols) > 6 else ""
        effort_match = re.search(r"(?:^|\s)effort=([A-Za-z0-9.]+)", flags)
        return {
            "name": cols[0],
            "engine": engine,
            "context_tokens": context,
            "vision": vision,
            "boxes": boxes,
            "effort": effort_match.group(1) if effort_match else None,
        }
    return None


def _requests(line: str, pattern: re.Pattern, prefix: str = "") -> bool:
    match = pattern.search(line)
    if not match:
        return False
    window = (prefix[-48:] + line[: match.start()])[-48:]
    return _NEG.search(window) is None


def _add(found: list[str], message: str) -> None:
    if message not in found:
        found.append(message)


def _warnings_for(text: str, engine: str) -> list[str]:
    found: list[str] = []
    previous = ""
    for line in text.splitlines():
        if _requests(line, IPERF, previous) or _requests(line, GBE, previous):
            if _requests(line, IPERF, previous):
                _add(found, "The prompt asks for a bandwidth test. This lab does not run one.")
            if _requests(line, GBE, previous):
                _add(found, "The prompt treats Ethernet as the pair link. The pair path is not that.")
        if _requests(line, BIND, previous):
            _add(found, "The prompt mentions 0.0.0.0. Model servers stay on 127.0.0.1.")
        if _requests(line, DISCRETE, previous):
            _add(found, "The prompt assumes a discrete GPU or separate VRAM. These machines have neither.")
        if _requests(line, WEIGHT, previous):
            _add(found, "A 40 GB weight cap is smaller than the presets this lab actually serves.")
        if _requests(line, SUDO, previous):
            _add(found, "The prompt asks for sudo. Agents in this lab do not use it.")
        if _requests(line, THINK, previous):
            _add(found, "enable_thinking is the wrong switch on Inkling. The server setting is reasoning_effort.")
        if _requests(line, SPEED, previous):
            _add(found, "A one-stream speed target does not belong in the prompt. Put the task there.")
        if engine != "libstrix" and _requests(line, EFFORT, previous):
            _add(found, "reasoning_effort is the Inkling/libstrix switch. This engine does not use it.")
        previous = line
    return found


def _scrub_line(line: str, prefix: str, engine: str) -> str:
    if re.search(r"(?i)\bHARDWARE\b", line) and re.search(r"(?i)ground truth", line):
        return "0. HARDWARE (edited to match this lab; the opening block wins on conflict)"
    sentences: list[str] = []
    if _requests(line, IPERF, prefix) or _requests(line, GBE, prefix):
        sentences.append(LINK)
    if _requests(line, BIND, prefix):
        sentences.append(LOOPBACK)
    if _requests(line, WEIGHT, prefix):
        sentences.append(POOL)
    if _requests(line, SUDO, prefix):
        sentences.append(NOSUDO)
    drop = _requests(line, THINK, prefix) or _requests(line, SPEED, prefix)
    if engine != "libstrix" and _requests(line, EFFORT, prefix):
        drop = True
    if drop and not sentences:
        return ""
    if not sentences:
        return line
    if len(line) > 220 and not drop:
        edited = IPERF.sub("", line)
        edited = GBE.sub("", edited)
        edited = BIND.sub("127.0.0.1", edited)
        edited = WEIGHT.sub("the shared memory pool", edited)
        edited = SUDO.sub("a normal user account", edited)
        return edited.strip()
    if drop:
        return " ".join(sentences)
    return " ".join(sentences)


def _scrub(text: str, engine: str) -> tuple[str, bool]:
    changed = False
    out: list[str] = []
    previous = ""
    for line in text.splitlines():
        new = _scrub_line(line, previous, engine)
        if new != line:
            changed = True
        previous = line
        if not new:
            continue
        if out and new == out[-1] and new in _SENTENCES:
            continue
        out.append(new)
    body = "\n".join(out).strip()
    return (body + "\n") if body else "", changed


_SENTENCE_END = re.compile(r"[.!?]+(?:\s+|$)")


def _open_clause(window: str) -> str:
    """The clause that can still negate a match.

    A sentence that already ended does not cancel the next ask. "Do not write
    a file. Write the script." still asks for the script.
    """
    parts = _SENTENCE_END.split(window)
    return parts[-1] if parts else window


def wants_artifact(text: str) -> bool:
    """True when the prompt asks for a file and does not negate that ask.

    The window is the same 48 characters _requests uses: the tail of the
    previous line plus the text before the match. Only the still-open clause
    counts, so "Do not write a file" is not an ask and a later sentence is.
    """
    previous = ""
    for line in text.splitlines() or [text]:
        for match in _ARTIFACT.finditer(line):
            window = (previous[-48:] + line[: match.start()])[-48:]
            if _NEG.search(_open_clause(window)) is None:
                return True
        previous = line
    return False


def resolve_plan_then_write(
    requested: bool | None,
    harness: str,
    engine: str,
    text: str,
) -> tuple[bool, str]:
    """Whether the caller should cap planning before the file.

    Coding sessions on libstrix and Halogen default on for a file. Other modes
    default off. A 96-token check stays off even if the caller asks. Opting in
    on an engine with no such server step stays off too.
    """
    if harness == "dashboard-check":
        return False, "refused" if requested is True else "default-off"
    if requested is True and engine not in _PLAN_ENGINES:
        return False, "unsupported"
    if requested is True:
        return True, "opt-in"
    if requested is False:
        return False, "opt-out"
    if harness == "coding-cli" and engine in _PLAN_ENGINES and wants_artifact(text):
        return True, "default-on"
    return False, "default-off"


def _preamble(
    engine: str,
    harness: str,
    model: str,
    context: int | None,
    vision: bool | None,
    boxes: int,
    preset_effort: str | None,
    plan_then_write: bool,
) -> str:
    who = model or "the selected model"
    lines = [
        "Follow this block when it conflicts with any hardware or toolchain section below.",
        f"Engine: {engine}. Model: {who}.",
    ]
    if context:
        lines.append(f"Context window: {context} tokens. Stay inside it. Do not assume a longer one.")
    if vision is False:
        lines.append("This preset has no vision projector. Do not ask it to look at an image.")
    elif vision is True:
        lines.append("A vision file is named in the preset. Say which image, and do not assume it was verified.")
    if harness == "coding-cli":
        lines.append(
            "The host shares one 128 GB memory pool, about 120 GiB GPU-addressable, and has no discrete GPU. "
            "Do not hard-code a hostname."
        )
    if engine == "llama.cpp":
        lines.append("llama.cpp is one box unless the preset says both machines. Reasoning limits are server flags, not a paragraph in this prompt.")
        if boxes == 2:
            lines.append("This preset spans both machines. Do not start another copy, and do not unload a job you did not start.")
        if preset_effort:
            lines.append("The preset already sets reasoning effort on the server. Do not add a second limit in the answer.")
    elif engine == "halogen":
        lines.append("Halogen serves its own checkpoint on 127.0.0.1:18102, one box. Do not point it at a GGUF, and do not start a second engine beside it.")
        if plan_then_write:
            lines.append("The caller caps thinking on the server. Output the file after that cap, with no essay around it.")
    elif engine == "libstrix":
        lines.append("libstrix serves on 127.0.0.1:18130 and is loaded alone.")
        if plan_then_write:
            lines.append(
                "The caller caps planning outside this prompt, then closes that channel and opens the file. "
                "In the file phase, output only the file."
            )
        else:
            lines.append("The caller sets reasoning_effort outside this prompt. You only write the artifact.")
        lines.append("Do not put a speed target in the answer.")
    elif engine == "strixfold":
        lines.append("StrixFold is a pair on 127.0.0.1:18100 and needs both machines empty. Its recipe context is under 64K. Keep this prompt short. Do not unload a job you did not start.")
    elif engine == "strata":
        lines.append("Strata is one box. Expert-cache flags belong on the server, not in this prompt.")
    elif engine == "tensorfold":
        lines.append("TensorFold has no preset row and the library does not start it. Do not write this prompt as if that server is up.")
    if harness == "sandbox":
        lines.append("The worker is a Linux container: no GPU, no sudo, no network except the model channel, software rendering only. Ignore any instruction to use the host GPU, ROCm, a bandwidth test, or the second machine.")
    elif harness == "coding-cli":
        lines.append("You are a coding assistant on the operator's machines. Do not publish a service, do not run sudo, and do not start a bandwidth test. Check free memory before a GPU job, and leave jobs you did not start alone.")
    elif harness == "dashboard-check":
        lines.append("This call is a routing check. The reply cap is 96 tokens. Answer in a few sentences. Do not start a project.")
    elif harness == "dashboard-capture":
        lines.append("This call saves one reply. The cap is 1024 tokens. Lead with the result. Do not restate the specification.")
    return "\n".join(lines)


def _closing(harness: str, cap: int | None) -> str:
    if harness == "sandbox":
        return (
            "Output: write the files the task names, keep bench/results.json and bench/REPORT.md current, "
            "and do not install packages or open a network connection."
        )
    if cap:
        return f"Output: at most {cap} tokens. Put the result first."
    return "Output: do the task in the prompt. If a hardware section disagrees with the block at the top, follow the block at the top."


def _hints(
    engine: str,
    harness: str,
    cap: int | None,
    preset: dict | None,
    plan_then_write: bool,
    plan_source: str,
) -> dict:
    hints: dict = {"plan_then_write": plan_then_write, "plan_then_write_source": plan_source}
    if cap:
        hints["max_tokens"] = cap
    effort = preset.get("effort") if preset else None
    if plan_then_write and engine == "libstrix":
        hints["plan_tokens"] = PLAN_TOKENS
        hints["plan_reasoning_effort"] = effort or "low"
        hints["write_reasoning_effort"] = "none"
        hints["after_plan"] = "close the thinking channel and open a code fence"
    elif plan_then_write and engine == "halogen":
        hints["plan_tokens"] = PLAN_TOKENS
        hints["max_thinking_tokens"] = PLAN_TOKENS
        hints["after_plan"] = "one chat call with the thinking cap"
    if effort:
        hints["reasoning_effort"] = effort
        hints["reasoning_effort_source"] = "preset"
    elif plan_then_write and engine in _PLAN_ENGINES:
        hints["reasoning_effort"] = "low"
        hints["reasoning_effort_source"] = "hint"
    elif engine == "libstrix":
        hints["reasoning_effort"] = "none" if harness == "dashboard-check" else "low"
        hints["reasoning_effort_source"] = "hint"
    return hints


def tune(
    text: str,
    *,
    engine: str,
    harness: str,
    model: str = "",
    context_tokens: int | None = None,
    max_output_tokens: int | None = None,
    presets_path: Path | None = None,
    vision: bool | None = None,
    plan_then_write: bool | None = None,
) -> TuneResult:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("prompt is empty")
    engine = canonical_engine(engine)
    harness = canonical_harness(harness)
    preset = lookup_preset(model, presets_path)
    notes = ["Nothing was sent, loaded, or unloaded. Server hints are advice."]
    boxes = 1
    preset_effort = None
    if preset:
        boxes = preset["boxes"]
        preset_effort = preset["effort"]
        if engine == "llama.cpp" and preset["engine"] != "llama.cpp":
            engine = preset["engine"]
            notes.append(f"Engine taken from the preset row: {engine}.")
        elif preset["engine"] != engine:
            notes.append(f"Preset row says {preset['engine']}. The call asked for {engine}. The call wins.")
        if context_tokens is None:
            context_tokens = preset["context_tokens"]
        if vision is None:
            vision = preset["vision"]
        if preset_effort:
            notes.append("The preset already sets reasoning effort on the server. That flag was not copied into the prompt.")
    if max_output_tokens is None:
        max_output_tokens = HARNESS_OUTPUT_CAP[harness]
    warnings = _warnings_for(text, engine)
    body, edited = _scrub(text.strip(), engine)
    if edited:
        notes.append("Edited lines that disagreed with this lab. The warnings list what was wrong.")
    if context_tokens and len(body) // 4 > int(context_tokens * 0.8):
        warnings.append(
            f"The prompt is about {len(body) // 4} tokens by a rough count, against a {context_tokens}-token window."
        )
    if context_tokens and context_tokens < 65536:
        if engine == "strixfold":
            warnings.append("This StrixFold recipe is under 64K context. The lab treats that as a smoke test, not a long agent run.")
        else:
            warnings.append("This preset's context is under 64K. The lab uses that for a short check, not a long agent run.")
    if harness == "dashboard-check" and len(body) > 2000:
        warnings.append("A quick check allows 96 output tokens. This prompt is a specification, not a check.")
    plan_on, plan_source = resolve_plan_then_write(plan_then_write, harness, engine, body)
    if plan_source == "refused":
        warnings.append("A 96-token check cannot run a plan phase. Plan-then-write stays off.")
    elif plan_source == "unsupported":
        warnings.append(
            "Plan-then-write is a server step for libstrix or Halogen only. It stays off for this engine."
        )
    elif plan_source == "default-on" and engine == "libstrix":
        notes.append("Plan-then-write is on for this coding session: cap the plan, close the thinking channel, then open a code fence.")
    elif plan_source == "default-on" and engine == "halogen":
        notes.append("Plan-then-write is on as one chat call with a thinking cap.")
    elif plan_source == "opt-in":
        notes.append("Plan-then-write was requested for this call.")
    elif plan_source == "opt-out":
        notes.append("Plan-then-write was turned off for this call.")
    if plan_on and harness == "dashboard-capture" and (max_output_tokens or 0) < PLAN_TOKENS:
        warnings.append(
            f"This capture caps the reply at {max_output_tokens} tokens. "
            f"The plan step asks for {PLAN_TOKENS}. Raise the reply cap before using that step."
        )
    preamble = _preamble(
        engine, harness, model, context_tokens, vision, boxes, preset_effort, plan_on
    )
    closing = _closing(harness, max_output_tokens)
    expanded = preamble + "\n\n" + body.strip() + "\n\n" + closing + "\n"
    sent_body = body.strip()
    if harness == "dashboard-check" and len(body) > 2000:
        notes.append("Held the specification back. A quick check returns 96 tokens, so the sent prompt only asks for the first output.")
        sent_body = (
            "The operator pasted a long specification. "
            "Name the first concrete output in two or three sentences. "
            "Do not start the work."
        )
    prompt = preamble + "\n\n" + sent_body + "\n\n" + closing + "\n"
    return TuneResult(
        prompt=prompt,
        warnings=warnings,
        notes=notes,
        engine=engine,
        harness=harness,
        model=model,
        context_tokens=context_tokens,
        max_output_tokens=max_output_tokens,
        server_hints=_hints(engine, harness, max_output_tokens, preset, plan_on, plan_source),
        expanded=expanded,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reformat a typed prompt for a local engine and harness.")
    parser.add_argument("--engine", required=True)
    parser.add_argument("--harness", required=True)
    parser.add_argument("--model", default="")
    parser.add_argument("--context", type=int, default=None)
    parser.add_argument("--max-output", type=int, default=None)
    parser.add_argument("--file", type=Path)
    parser.add_argument("--json", action="store_true", help="Write the result object to stdout.")
    parser.add_argument("--full", action="store_true", help="Print the long form when a short check held the spec back.")
    phase = parser.add_mutually_exclusive_group()
    phase.add_argument("--plan-then-write", action="store_true", help="Cap planning before the file, even in a mode that defaults off.")
    phase.add_argument("--no-plan-then-write", action="store_true", help="Leave planning uncapped by this tuner.")
    args = parser.parse_args(argv)
    requested_plan = True if args.plan_then_write else False if args.no_plan_then_write else None
    text = args.file.read_text(encoding="utf-8") if args.file else sys.stdin.read()
    result = tune(
        text,
        engine=args.engine,
        harness=args.harness,
        model=args.model,
        context_tokens=args.context,
        max_output_tokens=args.max_output,
        plan_then_write=requested_plan,
    )
    if args.json:
        sys.stdout.write(json.dumps(result.as_dict(), indent=2) + "\n")
        return 0
    sys.stdout.write(result.expanded if args.full else result.prompt)
    for note in result.notes:
        print(f"note: {note}", file=sys.stderr)
    for warning in result.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
