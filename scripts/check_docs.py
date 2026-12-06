#!/usr/bin/env python3
"""Check the documentation tree without a network or a lab host.

- every relative Markdown link and image resolves
- no template placeholders survive in a document
- no obvious credential shape is committed in prose
- the manual's four built outputs exist when the manual sources do

Run from the repository root: python3 scripts/check_docs.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", "node_modules", "runs", "receipts", "artifacts", ".venv", "venv", "__pycache__"}
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
SECRET = re.compile(r"(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|xox[baprs]-[A-Za-z0-9-]{10,})")
PLACEHOLDER = re.compile(r"\{\{[^}]+\}\}")


def markdown_files() -> list[Path]:
    files: list[Path] = []
    for name in ("README.md", "AGENTS.md", "DESIGN.md", "CONTRIBUTING.md"):
        path = ROOT / name
        if path.is_file():
            files.append(path)
    for folder in ("docs", "content/blog"):
        base = ROOT / folder
        if base.is_dir():
            files.extend(p for p in base.rglob("*.md") if not (set(p.relative_to(ROOT).parts) & SKIP_DIRS))
    return sorted(set(files))


def target_for(source: Path, raw: str) -> Path | None:
    if raw.startswith(("http://", "https://", "mailto:", "tel:", "data:", "#", "~", "/")):
        return None   # site-absolute routes and anchors are not repository paths
    raw = unquote(raw.split("#", 1)[0].split("?", 1)[0])
    if not raw:
        return None
    manual = ROOT / "docs/manual"
    if manual / "src" in source.parents and raw.startswith("assets/"):
        return manual / raw   # chapters are concatenated into docs/manual before the build
    target = (source.parent / raw).resolve()
    if not target.exists() and (source.parent / "assets" / raw).exists():
        return source.parent / "assets" / raw   # product-diary posts keep their images beside the post
    return target


def check_file(path: Path) -> list[str]:
    errors: list[str] = []
    text = path.read_text(encoding="utf-8")
    in_fence = False
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if "docs/manual/src" not in path.as_posix() and PLACEHOLDER.search(line):
            errors.append(f"{path.relative_to(ROOT)}:{number}: template placeholder")
        if SECRET.search(line):
            errors.append(f"{path.relative_to(ROOT)}:{number}: probable credential")
        for raw in LINK.findall(line):
            target = target_for(path, raw)
            if target is not None and not target.exists():
                errors.append(f"{path.relative_to(ROOT)}:{number}: missing {raw}")
    return errors


def check_manual() -> list[str]:
    errors: list[str] = []
    manual = ROOT / "docs/manual"
    if not (manual / "src").is_dir():
        return errors
    for suffix in (".md", ".html", ".epub", ".pdf"):
        path = manual / f"local-ai-lab-and-m5-manual{suffix}"
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f"missing or empty manual output: {path.relative_to(ROOT)}")
    manifest = manual / ".sources.sha256"
    if manifest.is_file():
        import hashlib
        digest = hashlib.sha256()
        for chapter in sorted((manual / "src").glob("*.md")):
            digest.update(chapter.read_bytes())
        if digest.hexdigest() != manifest.read_text().strip():
            errors.append("manual sources changed; rebuild the manual before committing")
    return errors


def main() -> int:
    files = markdown_files()
    errors: list[str] = []
    for path in files:
        errors.extend(check_file(path))
    errors.extend(check_manual())
    if errors:
        print("docs: FAIL", file=sys.stderr)
        for error in errors:
            print("  " + error, file=sys.stderr)
        return 1
    print(f"docs: ok ({len(files)} Markdown files, {len(errors)} problems)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
