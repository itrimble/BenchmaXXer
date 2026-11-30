"""Offline tests for the dashboard's Showcase view (showcase.py): listing, cover, slug and link checks, and that a
showcase opens on the isolated preview server (its own port, CSP) rather than on the lab origin."""
import json
import os
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import artifact_preview  # noqa: E402
import showcase  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0" + b"\0" * 64


class ShowcaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "showcase"
        self.root.mkdir()
        self._orig = showcase.SHOWCASE_ROOT
        showcase.SHOWCASE_ROOT = self.root

    def tearDown(self):
        showcase.SHOWCASE_ROOT = self._orig
        for key in [k for k in artifact_preview._preview_servers if k.startswith("showcase-")]:
            artifact_preview._close_preview(artifact_preview._preview_servers.pop(key))
        self.tmp.cleanup()

    def make(self, slug, card=None, cover=True):
        d = self.root / slug
        (d / "apps").mkdir(parents=True)
        (d / "manifest.json").write_text(json.dumps({"card": card or {"title": "T", "date": "D", "summary": "S",
                                                                       "facts": ["a", "b"], "cover": cover}}))
        (d / "index.html").write_text("<!doctype html><title>gallery</title><p>gallery")
        (d / "apps" / "app.html").write_text("<script>fetch('/x')</script>")
        if cover:
            (d / "cover.jpg").write_bytes(JPEG)
        return d

    def test_list_reads_cards_newest_first_and_skips_bad_folders(self):
        self.make("apps16-2026-11-29")
        self.make("apps16-2026-12-01", {"title": "Newer", "facts": ["x" * 500]})
        (self.root / "Bad Name").mkdir()
        (self.root / "no-manifest").mkdir()
        broken = self.root / "broken"
        broken.mkdir()
        (broken / "manifest.json").write_text("{not json")
        out = showcase.list_showcases()["showcases"]
        self.assertEqual([s["slug"] for s in out], ["apps16-2026-12-01", "apps16-2026-11-29"])
        self.assertEqual(out[0]["title"], "Newer")
        self.assertEqual(len(out[0]["facts"][0]), 120)       # trimmed
        self.assertEqual(out[1]["facts"], ["a", "b"])

    def test_missing_root_lists_nothing(self):
        showcase.SHOWCASE_ROOT = self.root / "absent"
        self.assertEqual(showcase.list_showcases()["showcases"], [])

    def test_cover_only_jpeg_and_no_traversal(self):
        d = self.make("one")
        self.assertEqual(showcase.cover_jpeg("one"), JPEG)
        (d / "cover.jpg").write_text("<svg onload=alert(1)>")
        with self.assertRaises(ValueError):
            showcase.cover_jpeg("one")
        for bad in ("..", "../one", "one/../one", "ONE", "", "a" * 90, None):
            with self.assertRaises(ValueError):
                showcase.cover_jpeg(bad)

    def test_symlinked_showcase_or_manifest_refused(self):
        real = self.make("real")
        os.symlink(real, self.root / "linked")
        with self.assertRaises(ValueError):
            showcase.open_showcase("linked")
        d = self.root / "mlink"
        d.mkdir()
        os.symlink(real / "manifest.json", d / "manifest.json")
        with self.assertRaises(ValueError):
            showcase.open_showcase("mlink")
        self.assertEqual([s["slug"] for s in showcase.list_showcases()["showcases"]], ["real"])

    def test_open_serves_on_isolated_preview_port(self):
        self.make("one")
        res = showcase.open_showcase("one")
        self.assertTrue(res["url"].startswith("http://127.0.0.1:"))
        self.assertEqual(showcase.open_showcase("one")["url"], res["url"])      # reused while up
        with urllib.request.urlopen(res["url"], timeout=5) as r:
            self.assertIn(b"gallery", r.read())
            csp = r.headers["Content-Security-Policy"]
        self.assertIn("connect-src 'self'", csp)
        with urllib.request.urlopen(res["url"] + "apps/app.html", timeout=5) as r:
            self.assertIn(b"fetch", r.read())
        import shutil
        shutil.rmtree(self.root / "one")          # what build_showcase.py does on a rebuild
        d = self.make("one")
        (d / "index.html").write_text("<!doctype html><title>g</title><p>rebuilt")
        res2 = showcase.open_showcase("one")
        with urllib.request.urlopen(res2["url"], timeout=5) as r:
            self.assertIn(b"rebuilt", r.read())
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(res2["url"] + "../manifest.json/../../etc/passwd", timeout=5)


if __name__ == "__main__":
    unittest.main()
