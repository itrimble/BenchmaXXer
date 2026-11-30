"""Showcases: galleries of finished model-written apps (for example the 29 Nov 16-app Inkling-vs-Halogen run), built
by scripts/build_showcase.py into runs/showcase/<slug>/ and opened from the dashboard's Showcase view.

Every file in a showcase folder except manifest.json is either model-written HTML or the gallery page that loads it,
so the lab origin never serves any of it. `open_showcase` starts the same isolated read-only preview server that run
previews use (artifact_preview._start_web_preview: its own 127.0.0.1 port, files opened beneath the folder without
following links, CSP keeping fetches on that port). The dashboard shows that port in an iframe.
The lab origin serves only the listing (from manifest.json) and each showcase's cover JPEG.
"""
import json
import os
from pathlib import Path
import re
import stat

import artifact_preview

ROOT = Path(__file__).resolve().parent
SHOWCASE_ROOT = Path(os.environ.get("LAB_SHOWCASE_DIR") or ROOT / "runs" / "showcase")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}$")
MANIFEST_MAX = 1024 * 1024
COVER_MAX = 2 * 1024 * 1024


def _check_slug(slug):
    if not isinstance(slug, str) or not SLUG.match(slug):
        raise ValueError("Unknown showcase.")
    return slug


def _read_regular(parts, limit):
    """Bytes of SHOWCASE_ROOT/parts..., refusing links, non-regular files and anything over `limit`."""
    try:
        fd = artifact_preview.open_beneath(str(SHOWCASE_ROOT), parts)
    except OSError:
        raise ValueError("Unknown showcase.") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > limit:
            raise ValueError("Unknown showcase.")
        with os.fdopen(fd, "rb", closefd=True) as fh:
            fd = -1
            return fh.read(limit + 1)
    finally:
        if fd >= 0:
            os.close(fd)


def _manifest(slug):
    data = json.loads(_read_regular([_check_slug(slug), "manifest.json"], MANIFEST_MAX))
    if not isinstance(data, dict):
        raise ValueError("Unknown showcase.")
    return data


def list_showcases():
    """One card per built showcase, newest first. Only short display fields leave the manifest."""
    out = []
    try:
        names = sorted(os.listdir(SHOWCASE_ROOT), reverse=True)
    except OSError:
        return {"root": str(SHOWCASE_ROOT), "showcases": []}
    for name in names:
        if not SLUG.match(name):
            continue
        try:
            card = _manifest(name).get("card") or {}
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
            continue
        out.append({
            "slug": name,
            "title": str(card.get("title") or name)[:200],
            "date": str(card.get("date") or "")[:40],
            "summary": str(card.get("summary") or "")[:600],
            "facts": [str(f)[:120] for f in (card.get("facts") or [])[:8]],
            "cover": bool(card.get("cover")),
        })
    return {"root": str(SHOWCASE_ROOT), "showcases": out}


def cover_jpeg(slug):
    """The showcase's cover.jpg (a screenshot the builder made, not model output)."""
    data = _read_regular([_check_slug(slug), "cover.jpg"], COVER_MAX)
    if not data.startswith(b"\xff\xd8\xff"):
        raise ValueError("Unknown showcase.")
    return data


_served = {}   # slug -> identity of the folder its preview server holds open


def open_showcase(slug):
    """Serve the showcase folder on an isolated 127.0.0.1 port (reused while it is up); returns its URL.
    The builder replaces the whole folder, and a running server keeps the old one open, so a rebuilt folder (new
    inode or manifest) gets a fresh server."""
    _manifest(slug)                      # exists, is a showcase, slug is clean
    folder = SHOWCASE_ROOT / slug
    st, mt = os.lstat(folder), os.lstat(folder / "manifest.json")
    ident = (st.st_dev, st.st_ino, mt.st_ino, mt.st_mtime_ns)
    key = f"showcase-{slug}"
    with artifact_preview._preview_lock:
        if _served.get(slug) != ident and key in artifact_preview._preview_servers:
            artifact_preview._close_preview(artifact_preview._preview_servers.pop(key))
    _served[slug] = ident
    port = artifact_preview._start_web_preview(key, folder, anchor=folder)
    return {"ok": True, "url": f"http://127.0.0.1:{port}/"}
