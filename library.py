"""Local copies of model replies. Public receipts stay routing-only and omit the text."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import re

import fleet

ROOT = Path(__file__).resolve().parent
ARTIFACTS = ROOT / "artifacts"
ART_ID = re.compile(r"^[0-9a-f]{16}$")
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
DIGEST = re.compile(r"^[0-9a-f]{64}$")
MAX_CHARS = 200_000
CAPTURE_TOKENS = 1024
CAPTURE_SYSTEM = (
    "Write the requested deliverable as text in this reply. "
    "If the token budget runs out, stop at a clean point and say the capture was cut off. "
    "Do not claim a check passed unless you include the command and its result."
)
ROUTING_NOTE = (
    "Routing reply. The model was asked not to build the task. "
    "Timings on this reply are not a speed measurement."
)
CAPTURE_NOTE = (
    "Text capture for this generation only. The token cap can cut it off. "
    "Not a score and not a built project. Tokens per second are the model server's "
    "timings when it reported them, not a rate computed on the client."
)
NUMBERS = (
    "prompt_per_second", "predicted_per_second", "prompt_ms", "predicted_ms",
    "prompt_n", "predicted_n", "prompt_tokens", "completion_tokens", "cache_n",
    "ppt_w", "edge_c",
)
SUMMARY_KEYS = (
    "id", "benchmark", "title", "host", "selected_model", "returned_model",
    "prompt_sha256", "saved_at", "kind", "max_tokens", "finish_reason", "chars",
    "truncated", "engine", *NUMBERS,
)


def number(value):
    """A finite, non-negative measurement. Booleans are not numbers."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and (value != value or abs(value) == float("inf")):
        return None
    if value < 0:
        return None
    if isinstance(value, float) and not value.is_integer():
        return round(value, 3)
    return int(value)


def timings_from(reply):
    """Copy llama.cpp timings and token counts. Never invent a rate."""
    if not isinstance(reply, dict):
        return {}
    found = {}
    timings = reply.get("timings")
    if isinstance(timings, dict):
        for key in ("prompt_per_second", "predicted_per_second", "prompt_ms", "predicted_ms",
                    "prompt_n", "predicted_n", "cache_n"):
            value = number(timings.get(key))
            if value is not None:
                found[key] = value
    usage = reply.get("usage")
    if isinstance(usage, dict):
        for key in ("prompt_tokens", "completion_tokens"):
            value = number(usage.get(key))
            if value is not None:
                found[key] = value
    choices = reply.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        reason = choices[0].get("finish_reason")
        if isinstance(reason, str) and reason.strip():
            found["finish_reason"] = "".join(ch for ch in reason if ch >= " ")[:40]
    return found


def _directory(directory):
    directory = directory or ARTIFACTS
    if directory.is_symlink():
        raise ValueError("Refusing to write through a symlink.")
    return directory


def remember(fields, directory=None):
    """Write one artifact. The id is not the routing-receipt id, so history can accumulate."""
    if not isinstance(fields, dict):
        raise ValueError("Artifact must be a JSON object.")
    kind = fields.get("kind")
    if kind not in ("routing-reply", "capture"):
        raise ValueError("Unknown artifact kind.")
    output = fields.get("output")
    if not isinstance(output, str) or not output:
        raise ValueError("Artifact has no text.")
    truncated = len(output) > MAX_CHARS
    output = output[:MAX_CHARS]
    benchmark = fleet.check_name(fields.get("benchmark"), "benchmark")
    host = fleet.check_name(fields.get("host"), "host")
    selected = fleet.check_name(fields.get("selected_model"), "model")
    returned = fleet.check_name(fields.get("returned_model"), "model")
    digest = str(fields.get("prompt_sha256", "")).strip().lower()
    if not DIGEST.fullmatch(digest):
        raise ValueError("Prompt hash is missing.")
    max_tokens = fields.get("max_tokens")
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or not 1 <= max_tokens <= 8192:
        raise ValueError("Token cap is missing.")
    saved_at = fields.get("saved_at") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not isinstance(saved_at, str) or not STAMP.fullmatch(saved_at):
        raise ValueError("Timestamp is missing.")
    art_id = hashlib.sha256("\n".join((
        benchmark, selected, saved_at, hashlib.sha256(output.encode()).hexdigest(),
    )).encode()).hexdigest()[:16]
    record = {
        "id": art_id,
        "benchmark": benchmark,
        "title": "".join(ch for ch in str(fields.get("title") or "") if ch >= " ")[:120],
        "host": host,
        "selected_model": selected,
        "returned_model": returned,
        "prompt_sha256": digest,
        "saved_at": saved_at,
        "kind": kind,
        "max_tokens": max_tokens,
        "chars": len(output),
        "truncated": truncated,
        "output": output,
        "note": CAPTURE_NOTE if kind == "capture" else ROUTING_NOTE,
    }
    for key in NUMBERS:
        value = number(fields.get(key))
        if value is not None:
            record[key] = value
    reason = fields.get("finish_reason")
    if isinstance(reason, str) and reason.strip():
        record["finish_reason"] = "".join(ch for ch in reason if ch >= " ")[:40]
    eng = fields.get("engine")
    if isinstance(eng, dict) and isinstance(eng.get("name"), str) and eng["name"].strip():
        clean_eng = {}
        for k in ("name", "commit", "backend"):
            v = eng.get(k)
            if isinstance(v, str) and v.strip():
                clean_eng[k] = "".join(ch for ch in v if ch >= " ")[:80]
        if clean_eng.get("name"):
            record["engine"] = clean_eng
    directory = _directory(directory)
    directory.mkdir(exist_ok=True)
    path = directory / (art_id + ".json")
    if path.is_symlink():
        raise ValueError("Refusing to write through a symlink.")
    if path.exists():
        old = json.loads(path.read_text())
        if old.get("output") != output:
            raise ValueError("A different artifact is already saved with this id.")
        return old
    temporary = directory / (art_id + ".json.tmp")
    if temporary.is_symlink():
        raise ValueError("Refusing to write through a symlink.")
    temporary.write_text(json.dumps(record, indent=1) + "\n")
    temporary.replace(path)
    return record


def record_reply(meta, reply, output, sample=None, directory=None):
    """Attach server timings to a reply. sample may add one power and temperature reading."""
    fields = dict(meta)
    fields["output"] = output
    fields.update(timings_from(reply))
    if isinstance(sample, dict) and sample.get("online") and not sample.get("error"):
        for key in ("ppt_w", "edge_c"):
            value = number(sample.get(key))
            if value is not None:
                fields[key] = value
    return remember(fields, directory)


def summaries(directory=None):
    directory = directory or ARTIFACTS
    if directory.is_symlink() or not directory.is_dir():
        return []
    rows = []
    for path in directory.iterdir():
        if path.suffix != ".json" or path.is_symlink() or not ART_ID.fullmatch(path.stem):
            continue
        try:
            item = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if item.get("id") != path.stem or "output" not in item:
            continue
        rows.append({key: item[key] for key in SUMMARY_KEYS if key in item})
    rows.sort(key=lambda item: (item.get("saved_at", ""), item.get("id", "")), reverse=True)
    return rows


def read_artifact(art_id, directory=None):
    if not isinstance(art_id, str) or not ART_ID.fullmatch(art_id):
        raise ValueError("Unknown artifact.")
    directory = directory or ARTIFACTS
    path = directory / (art_id + ".json")
    if path.is_symlink() or not path.is_file():
        raise ValueError("Unknown artifact.")
    try:
        item = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise ValueError("Unknown artifact.") from error
    if item.get("id") != art_id or not isinstance(item.get("output"), str):
        raise ValueError("Unknown artifact.")
    return item
