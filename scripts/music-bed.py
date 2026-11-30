#!/usr/bin/env python3
"""Tile a CC0 music bed to an exact length.

The cut follows the rules proved on the faceless-video pipeline: whole bars,
the flattest bar-aligned window, and an equal-power wrap so a loop does not
dip or click. Only entries in media/cc0-music/sources.json whose license is
CC0-1.0 are accepted. A bed made here is cleared audio. It does not clear
last-train-below-trailer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "media" / "cc0-music"
INDEX = LIBRARY / "sources.json"
RATE = 44100
BEATS_PER_BAR = 4
WRAP_MS = 60
SKIP_BARS = 2
MAX_UNSTEADINESS = 2.2
MAX_SEAM = 1.5
PEAK_TARGET = 0.89
ALLOWED_LICENSE = "CC0-1.0"


def bar_frames(bpm: float, sample_rate: int = RATE) -> int:
    return round(sample_rate * BEATS_PER_BAR * 60 / bpm)


def unsteadiness(segment: np.ndarray) -> float:
    n = segment.size // 8
    if n == 0:
        return float("inf")
    rms = [float(np.sqrt(np.mean(segment[i * n:(i + 1) * n] ** 2))) for i in range(8)]
    return max(rms) / max(min(rms), 1e-9)


def seam_discontinuity(loop: np.ndarray) -> float:
    jump = float(np.max(np.abs(loop[-1] - loop[0])))
    slopes = np.abs(np.diff(loop))
    reference = float(np.percentile(slopes, 99)) if slopes.size else 0.0
    return jump / max(reference, 1e-9)


def best_window(audio: np.ndarray, bpm: float, bars: int, sample_rate: int = RATE) -> int:
    frames = bar_frames(bpm, sample_rate)
    length = bars * frames
    best: int | None = None
    best_score = float("inf")
    for start in range(SKIP_BARS * frames, audio.size - length + 1, frames):
        window = audio[start:start + length]
        if float(np.sqrt(np.mean(window ** 2))) < 1e-4:
            continue
        score = unsteadiness(window)
        if score < best_score:
            best, best_score = start, score
    if best is None:
        raise ValueError(f"no {bars}-bar window at {bpm} BPM in {audio.size} frames")
    return best


def loop_cut(audio: np.ndarray, bpm: float, bars: int, sample_rate: int = RATE) -> tuple[np.ndarray, int, int]:
    frames = bar_frames(bpm, sample_rate)
    length = bars * frames
    need = SKIP_BARS * frames + length
    if audio.size < need:
        raise ValueError(f"source has {audio.size} frames, needs {need}")
    start = best_window(audio, bpm, bars, sample_rate)
    loop = np.array(audio[start:start + length], dtype=np.float32, copy=True)
    wrap = min(int(sample_rate * WRAP_MS / 1000), length // 4)
    tail = audio[start + length:start + length + wrap]
    if wrap > 0 and tail.size == wrap:
        t = np.linspace(0.0, 1.0, wrap, dtype=np.float32)
        loop[:wrap] = loop[:wrap] * np.sin(t * math.pi / 2) + tail * np.cos(t * math.pi / 2)
    else:
        wrap = 0
    return loop, wrap, start


def tile(loop: np.ndarray, seconds: float, sample_rate: int = RATE, fade_seconds: float = 0.4) -> np.ndarray:
    total = int(round(seconds * sample_rate))
    if total <= 0:
        raise ValueError("target duration must be positive")
    bed = np.tile(loop, math.ceil(total / loop.size))[:total].astype(np.float32, copy=False)
    fade = min(int(fade_seconds * sample_rate), bed.size // 2)
    if fade > 0:
        bed[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    return bed


def decode(path: Path) -> np.ndarray:
    result = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip() or "ffmpeg failed")
    samples = np.frombuffer(result.stdout, dtype="<f4")
    if samples.size == 0:
        raise ValueError(f"no samples in {path}")
    return np.array(samples, dtype=np.float32, copy=True)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_sources(index: Path = INDEX) -> list[dict[str, Any]]:
    payload = json.loads(index.read_text())
    sources = payload.get("sources")
    if not isinstance(sources, list):
        raise ValueError(f"{index} has no sources list")
    return sources


def source_by_id(source_id: str, index: Path = INDEX) -> dict[str, Any]:
    matches = [row for row in load_sources(index) if row.get("id") == source_id]
    if len(matches) != 1:
        raise SystemExit(f"unknown source {source_id}")
    row = matches[0]
    if row.get("license") != ALLOWED_LICENSE:
        raise SystemExit(f"{source_id} is {row.get('license')}, not {ALLOWED_LICENSE}")
    return row


def source_file(row: dict[str, Any], library: Path = LIBRARY) -> Path:
    name = row.get("file")
    if not isinstance(name, str) or "/" in name or name.startswith("."):
        raise SystemExit("source file must be a plain filename")
    path = library / name
    if not path.is_file():
        raise SystemExit(f"missing {path}")
    recorded = row.get("sha256")
    if recorded and sha256(path) != recorded:
        raise SystemExit(f"{name} does not match the sha256 in sources.json")
    return path


def metrics(loop: np.ndarray) -> dict[str, float]:
    return {
        "unsteadiness": round(unsteadiness(loop), 2),
        "seam_discontinuity": round(seam_discontinuity(loop), 2),
        "peak": round(float(np.max(np.abs(loop))), 3),
    }


def write_wav(samples: np.ndarray, path: Path) -> None:
    pcm = np.clip(samples, -1.0, 1.0)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        handle.writeframes((pcm * 32767).astype(np.int16).tobytes())


def loudnorm(raw: Path, output: Path, lufs: float, true_peak: float) -> None:
    result = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(raw),
         "-af", f"loudnorm=I={lufs}:TP={true_peak}:LRA=7",
         "-ar", str(RATE), str(output)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip() or "loudnorm failed")


def make_bed(row: dict[str, Any], output: Path, seconds: float, bpm: float | None,
             bars: int, fade_seconds: float, lufs: float, true_peak: float) -> dict[str, Any]:
    path = source_file(row)
    audio = decode(path)
    pre_looped = bool(row.get("pre_looped"))
    if pre_looped:
        loop, wrap, cut_at = np.array(audio, dtype=np.float32, copy=True), 0, 0
    else:
        if not bpm or bpm <= 0:
            raise SystemExit(f"{row['id']} has no stored tempo; pass --bpm")
        loop, wrap, cut_at = loop_cut(audio, bpm, bars)
    peak = float(np.max(np.abs(loop)))
    if peak > 0:
        loop = loop / peak * PEAK_TARGET
    report = metrics(loop)
    bed = tile(loop, seconds, fade_seconds=fade_seconds)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "raw.wav"
        write_wav(bed, raw)
        loudnorm(raw, output, lufs, true_peak)
    warnings = []
    if report["unsteadiness"] > MAX_UNSTEADINESS:
        warnings.append(f"unsteadiness {report['unsteadiness']}")
    if report["seam_discontinuity"] > MAX_SEAM:
        warnings.append(f"seam {report['seam_discontinuity']}")
    return {
        "source_id": row["id"],
        "license": row["license"],
        "origin": row.get("origin"),
        "source_sha256": row.get("sha256"),
        "output": str(output),
        "target_seconds": seconds,
        "pre_looped": pre_looped,
        "bpm": bpm,
        "bars": None if pre_looped else bars,
        "loop_cut_frame": cut_at,
        "crossfade_frames": wrap,
        "loop_metrics": report,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Make a CC0 music bed of an exact length.")
    parser.add_argument("command", choices=("sources", "make"))
    parser.add_argument("--source", help="Id from media/cc0-music/sources.json")
    parser.add_argument("--output", type=Path, help="Output WAV path")
    parser.add_argument("--target-seconds", type=float)
    parser.add_argument("--bpm", type=float)
    parser.add_argument("--bars", type=int, default=4)
    parser.add_argument("--fade-seconds", type=float, default=0.4)
    parser.add_argument("--lufs", type=float, default=-21.0)
    parser.add_argument("--true-peak", type=float, default=-2.0)
    args = parser.parse_args()
    if args.command == "sources":
        print(json.dumps([{"id": row["id"], "license": row["license"], "pre_looped": row["pre_looped"],
                           "seconds": row["seconds"]} for row in load_sources()], indent=1))
        return 0
    if not args.source or not args.output or not args.target_seconds:
        raise SystemExit("make requires --source, --output and --target-seconds")
    if args.output.suffix.lower() != ".wav":
        raise SystemExit("output must be a .wav path")
    receipt = make_bed(source_by_id(args.source), args.output, args.target_seconds, args.bpm,
                       args.bars, args.fade_seconds, args.lufs, args.true_peak)
    receipt_path = args.output.with_suffix(".json")
    receipt_path.write_text(json.dumps(receipt, indent=1) + "\n")
    print(json.dumps(receipt, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
