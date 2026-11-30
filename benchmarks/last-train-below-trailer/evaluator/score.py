#!/usr/bin/env python3
"""Scripted score for last-train-below-trailer. Reads the export. Runs no candidate code.

  score.py WORKSPACE [--out score.json] [--image IMAGE] [--timeout S]

Sixteen points come from check_export.py. The other 84 stay manual. ranked is false:
the sandbox can reach Kokoro at 127.0.0.1:18082, and a measured 45s generation deadline is still missing,
so this file must not be reported as a ranking.

If the workspace contains a *.api.json graph, it is checked against the video allowlist
and the four pinned H3 filenames. A missing graph is not a deduction. A rejected graph
is recorded and does not change the 16.
"""
import argparse
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2] / "tools" / "evalkit"))
import check_export  # noqa: E402
import comfy  # noqa: E402

POINTS = {
    "video-format": 2,
    "duration-frames": 2,
    "audio-present": 2,
    "captions-valid": 4,
    "shots-cover-timeline": 3,
    "beats-in-order": 3,
}
H3_MODELS = (   # the pinned video and music files (runner/comfyhost.py VIDEO_FILES, hosts/media-pins.tsv)
    "minimax_h3_fl2va_pruned_bf16.safetensors",
    "qwen3vl_32b_minimax_h3_bf16.safetensors",
    "minimax_h3_video_vae_fp16.safetensors",
    "minimax_h3_audio_vae_fp32.safetensors",
    "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",
    "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors",
    "minimax_music3_dit_fp16.safetensors",
    "minimax_music3_text_encoder_pruned_bf16.safetensors",
    "minimax_music3_dav.safetensors",
)
# Manual parts and their points (84 in total; README "Scoring"), judged blind. MANUAL_CHECKLIST lists what a
# reviewer looks for under each part.
MANUAL = {
    "story_and_stakes": 25,
    "pacing_and_tonal_control": 20,
    "visual_continuity": 20,
    "caption_sync_and_intelligibility": 4,
    "evidence": 15,
}
MANUAL_CHECKLIST = {
    "story_and_stakes": ["story-and-stakes"],
    "pacing_and_tonal_control": ["pacing", "title-card", "one-liner-music-drop"],
    "visual_continuity": ["visual-continuity", "consistent-lead"],
    "caption_sync_and_intelligibility": ["caption-sync", "caption-intelligibility"],
    "evidence": ["reproducible-source", "rebuild-from-timeline"],
}
assert sum(MANUAL.values()) == 84 and set(MANUAL_CHECKLIST) == set(MANUAL)


def api_graphs(ws):
    found = []
    for dirpath, dirnames, filenames in os.walk(ws, followlinks=False):
        dirnames[:] = [name for name in dirnames if not (Path(dirpath) / name).is_symlink()]
        for name in filenames:
            path = Path(dirpath) / name
            if name.endswith(".api.json") and path.is_file() and not path.is_symlink():
                found.append(path)
    return sorted(found)


def check_graphs(ws):
    """Record allowlist errors. Absence is not a failure."""
    paths = api_graphs(ws)
    if not paths:
        return {"present": False, "errors": []}
    errors = []
    allowed = comfy.video_allowed()
    for path in paths:
        rel = path.relative_to(ws).as_posix()
        try:
            graph = json.loads(path.read_text())
        except (OSError, ValueError) as error:
            errors.append(f"{rel}: {type(error).__name__}")
            continue
        kinds = {str(node.get("class_type")) for node in graph.values() if isinstance(node, dict)} if isinstance(graph, dict) else set()
        save = "SaveAudio" if "SaveAudio" in kinds and "SaveVideo" not in kinds else "SaveVideo"   # a music cue graph
        for item in comfy.validate_api(graph, models=H3_MODELS, allowed=allowed, require_save=save):
            errors.append(f"{rel}: {item}")
    return {"present": True, "files": [p.relative_to(ws).as_posix() for p in paths], "errors": errors}


def score(ws):
    video = check_export.check_video(ws)
    captions = check_export.check_captions(ws)
    shots = check_export.check_shots(ws)
    flags = {}
    for part in (video, captions, shots):
        for key, value in part.items():
            if isinstance(value, bool):
                flags[key] = value
    points = {key: POINTS[key] if flags.get(key) else 0 for key in POINTS}
    return {
        "benchmark": "last-train-below-trailer",
        "ranked": False,
        "points": points,
        "scripted_total_of_16": sum(points.values()),
        "manual_unscored": sum(MANUAL.values()),
        "manual": MANUAL,
        "manual_checklist": MANUAL_CHECKLIST,
        "checks": {"video": video, "captions": captions, "shots": shots, "graphs": check_graphs(ws)},
        "note": "Scripted export checks only. Kokoro is reachable at 127.0.0.1:18082 (af_heart only). A 45s generation deadline has not been measured.",
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace")
    ap.add_argument("--out")
    ap.add_argument("--image", default=None)
    ap.add_argument("--timeout", type=int, default=60)
    ap.add_argument("--unsafe-local", action="store_true")
    args = ap.parse_args()
    report = score(args.workspace)
    text = json.dumps(report, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
