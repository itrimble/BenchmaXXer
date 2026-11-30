"""Automated failure diagnosis + persistent editable postmortem & learnings ledger for benchmark runs.

Never writes into the main repository or run-clean worktree: user-recorded learnings are stored cleanly under
ROOT/artifacts/postmortems/<run_id>.json with atomic writes.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
POSTMORTEM_DIR = Path(os.environ.get("BENCH_DATA_DIR") or (Path.home() / "bench-data")).expanduser() / "postmortems"
LEGACY_POSTMORTEM_DIR = ROOT / "artifacts" / "postmortems"
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,150}$")

CATEGORIES = {
    "pass": {"label": "Passed", "tone": "ok"},
    "partial": {"label": "Partial Pass", "tone": "warn"},
    "inference_engine": {"label": "Inference / Context", "tone": "bad"},
    "runner_infra": {"label": "Runner Bug", "tone": "bad"},
    "harness_sandbox": {"label": "Harness / Sandbox", "tone": "bad"},
    "model_behavior": {"label": "Model Behavior", "tone": "warn"},
    "prompt_spec": {"label": "Prompt / Spec", "tone": "info"},
    "in_progress": {"label": "In Progress", "tone": "live"},
    "unclassified": {"label": "Unclassified", "tone": "dim"},
}


def _read_tail(path, max_bytes=24576):
    try:
        size = path.stat().st_size
        with open(path, "rb") as fh:
            if size > max_bytes:
                fh.seek(size - max_bytes)
            return fh.read(max_bytes).decode("utf-8", "replace")
    except OSError:
        return ""


def load_saved_note(run_id):
    if not RUN_ID_RE.fullmatch(str(run_id or "")):
        return None
    for base in (POSTMORTEM_DIR, LEGACY_POSTMORTEM_DIR):
        p = base / f"{run_id}.json"
        if p.is_file() and not p.is_symlink():
            try:
                data = json.loads(p.read_text())
                if isinstance(data, dict):
                    return data
            except (OSError, ValueError):
                pass
    return None


def save_note(run_id, category, summary, lesson, action_item=""):
    if not RUN_ID_RE.fullmatch(str(run_id or "")):
        raise ValueError("Invalid run id.")
    if category not in CATEGORIES:
        raise ValueError(f"Unknown root-cause category '{category}'.")
    summary = str(summary or "").strip()[:500]
    lesson = str(lesson or "").strip()[:2000]
    action_item = str(action_item or "").strip()[:500]
    if not summary and not lesson:
        raise ValueError("Enter a summary or learning note to save.")
    POSTMORTEM_DIR.mkdir(parents=True, exist_ok=True)
    target = POSTMORTEM_DIR / f"{run_id}.json"
    if target.is_symlink():
        raise ValueError("Refusing to write through a symlink.")
    payload = {
        "run_id": run_id,
        "category": category,
        "summary": summary,
        "lesson": lesson,
        "action_item": action_item,
        "source": "documented",
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    import bench_store
    bench_store.atomic_write_json(target, payload)
    try:
        bench_store.upsert_postmortem(payload)
    except Exception:
        pass
    return payload


def _failed_score_details(score):
    if not isinstance(score, dict):
        return []
    checks = score.get("checks") or {}
    out = []
    build = checks.get("build")
    if isinstance(build, dict) and build.get("pass") is False:
        log = str(build.get("log") or "").strip().splitlines()
        out.append(f"build failed: {log[-1][:140] if log else 'no log'}")
    for name, val in (checks.get("inputs") or {}).items():
        if not isinstance(val, dict):
            continue
        if val.get("error"):
            out.append(f"{name}: {str(val['error'])[:140]}")
        elif val.get("rule_errors"):
            errs = "; ".join(str(x) for x in val["rule_errors"][:3])
            out.append(f"{name} rule errors: {errs[:160]}")
    return out[:6]


def diagnose_run(run_dir, status, state=None, receipt=None, score=None):
    """Auto-classify why a run succeeded, partially passed, stalled, or failed, merged with any saved human note."""
    state = state or {}
    receipt = receipt or {}
    score = score or {}
    run_id = run_dir.name
    saved = load_saved_note(run_id)

    sc = receipt.get("score_summary") or {}
    got, of = sc.get("scripted"), sc.get("of")
    if (got is None or of is None) and score:
        import runs_view
        derived = runs_view.score_summary_from(score) or {}
        got, of = derived.get("scripted"), derived.get("of")
    timing = receipt.get("timing") or {}
    err = str(state.get("error") or receipt.get("error") or "")
    last_line = str(state.get("last_line") or "")
    podman_exit = receipt.get("podman_exit")
    resumes = timing.get("resumes") if isinstance(timing.get("resumes"), list) else []
    tail = _read_tail(run_dir / "transcript.jsonl")
    hay = f"{err}\n{last_line}\n{tail}".lower()
    failed_checks = _failed_score_details(score)

    category = "unclassified"
    summary = "No automated root cause detected."
    recommendation = ""
    evidence = []

    if status == "live":
        category = "in_progress"
        summary = "Run is currently executing."
    elif isinstance(got, (int, float)) and isinstance(of, (int, float)) and of > 0 and got >= of:
        category = "pass"
        summary = f"Full scripted pass ({got:g}/{of:g})."
    elif isinstance(got, (int, float)) and isinstance(of, (int, float)) and of > 0 and got > 0:
        category = "partial"
        summary = f"Completed with {got:g}/{of:g} ({round(100 * got / of, 1)}%); failed {len(failed_checks) or 1} scripted rule check(s)."
        recommendation = "Inspect the failed rule check(s) in score.json to distinguish a subtle model logic miss from prompt ambiguity."
        evidence.extend(failed_checks[:3])
    elif "af_unix path too long" in hay:
        category = "runner_infra"
        summary = "Runner egress socket path exceeded Linux's 108-byte AF_UNIX limit."
        recommendation = "Keep run IDs <= 36 chars or mount runner Unix sockets under /tmp/b-<hash>/ instead of ~/.cache/bench-runs/<long-run-id>/sock/."
        evidence.append("OSError: AF_UNIX path too long")
    elif "egress gate did not start" in hay or "not found on" in err.lower() or "is not logged in" in err.lower():
        category = "runner_infra"
        summary = f"Runner preflight/egress failed: {err or 'egress gate did not start'}."
        recommendation = "Check runner egress.log and host container image / credentials before re-running."
        if err:
            evidence.append(err[:180])
    elif "eperm" in hay and ("chmod" in hay or "/home/bench/." in hay):
        category = "harness_sandbox"
        summary = "Harness failed with EPERM trying to chmod/write its read-only credential mount inside the sandbox."
        recommendation = "Copy credentials into a writable tmpfs path inside runner/inner.py instead of direct RO bind mount."
        evidence.append("EPERM on sandbox credential path")
        if "~~~~~~~~" in tail:
            evidence.append("Also emitted degenerate repetition loop ('~~~~')")
    elif "context size has been exceeded" in hay or "exceed_context_size" in hay or "context length exceeded" in hay:
        category = "inference_engine"
        summary = "Model server rejected request: context size exceeded."
        recommendation = "Reload model with >=128K context (or 2-box preset) and enable agent context compaction."
        evidence.append("last_line: Context size has been exceeded")
    elif podman_exit == 137 or (timing.get("dnf_reason") and "exited none" in str(timing.get("dnf_reason")).lower()):
        category = "inference_engine"
        summary = f"Container killed (SIGKILL / exit 137) after {len(resumes)} resume(s) before producing a buildable project."
        recommendation = "Inspect OOM/reasoning-token runaway (e.g. set --reasoning-budget for Inkling-2-Mini) and check host RAM/GTT headroom."
        if podman_exit:
            evidence.append(f"podman_exit={podman_exit}")
        if resumes:
            evidence.append(f"{len(resumes)} crash resume(s)")
    elif isinstance(got, (int, float)) and isinstance(of, (int, float)) and of > 0 and got > 0:
        category = "partial"
        summary = f"Completed with {got:g}/{of:g} ({round(100 * got / of, 1)}%); failed {len(failed_checks) or 1} scripted rule check(s)."
        recommendation = "Inspect the failed rule check(s) in score.json to distinguish a subtle model logic miss from prompt ambiguity."
        evidence.extend(failed_checks[:3])
    elif status == "stale":
        if "~~~~~~~~" in tail:
            category = "model_behavior"
            summary = "Run stalled after degenerate repetition loop ('~~~~')."
            recommendation = "Check repeat-penalty / temperature / sampling recipe for this model family."
            evidence.append("Degenerate repetition in transcript tail")
        else:
            category = "runner_infra"
            summary = "Run went stale (runner stopped updating state.json during harness phase)."
            recommendation = "Check if the controller process exited or SSH dropped; use --continue-from if work/ was saved."
            if last_line:
                evidence.append("last_line: " + last_line[:140])
    elif failed_checks:
        category = "model_behavior"
        summary = f"Scored 0/{of or '?'} — workspace failed scripted build/run checks."
        recommendation = "Inspect transcript to see whether the model misunderstood deliverable paths (e.g. bench/run.sh) or looped."
        evidence.extend(failed_checks[:3])

    meta = CATEGORIES.get(category, CATEGORIES["unclassified"])
    result = {
        "category": category,
        "label": meta["label"],
        "tone": meta["tone"],
        "summary": summary,
        "recommendation": recommendation,
        "evidence": evidence,
        "failed_checks": failed_checks,
        "source": "auto",
        "lesson": "",
        "action_item": "",
        "updated_at": None,
    }
    if saved:
        s_cat = saved.get("category") if saved.get("category") in CATEGORIES else category
        s_meta = CATEGORIES[s_cat]
        result.update({
            "category": s_cat,
            "label": s_meta["label"],
            "tone": s_meta["tone"],
            "summary": saved.get("summary") or summary,
            "lesson": saved.get("lesson") or "",
            "action_item": saved.get("action_item") or recommendation,
            "updated_at": saved.get("updated_at"),
            "source": "documented",
            "auto_category": category,
            "auto_summary": summary,
        })
    return result
