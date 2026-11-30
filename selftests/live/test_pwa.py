"""The dashboard as a PWA: a valid manifest with real icons, a service worker that precaches only files that exist and
never claims live data, and the page wired to both."""
import json
import re
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bench  # noqa: E402

ASSETS = ROOT / "assets"


def png_size(path):
    data = path.read_bytes()[:24]
    assert data[:8] == b"\x89PNG\r\n\x1a\n", path
    return struct.unpack(">II", data[16:24])


class PwaTests(unittest.TestCase):
    def test_manifest_is_valid_and_its_icons_are_real(self):
        m = json.loads((ASSETS / "manifest.webmanifest").read_text())
        self.assertEqual((m["start_url"], m["scope"], m["display"]), ("/", "/", "standalone"))
        purposes = set()
        for icon in m["icons"]:
            path = ROOT / icon["src"].lstrip("/")
            w, h = png_size(path)
            self.assertEqual(f"{w}x{h}", icon["sizes"], icon["src"])
            purposes.add(icon["purpose"])
        self.assertTrue({"any", "maskable"} <= purposes)
        self.assertIn(".webmanifest", bench.TYPES)

    def test_worker_precaches_existing_files_and_never_live_data(self):
        sw = (ASSETS / "sw.js").read_text()
        shell = re.findall(r'"(/[^"]*)"', sw.split("const SHELL = [", 1)[1].split("];", 1)[0])
        for url in shell:
            if url in ("/", "/manifest.webmanifest"):
                continue
            self.assertTrue((ROOT / url.lstrip("/")).is_file(), url)
        page = (ROOT / "index.html").read_text()
        for url in re.findall(r'(?:href|src)="(/assets/[^"]+\.(?:css|js))"', page):
            self.assertIn(url, shell, f"{url} is loaded by the page but not precached")
        for live in ("/catalog", "/events", "/runs", "/smoke", "/load", "/judge", "/media", "/artifact"):
            self.assertNotIn(f'"{live}', sw, live)
        self.assertIn('request.method !== "GET"', sw)   # POSTs (loads, switches, judging) are never intercepted

    def test_page_links_manifest_and_registers_worker(self):
        page = (ROOT / "index.html").read_text()
        self.assertIn('<link rel="manifest" href="/manifest.webmanifest">', page)
        self.assertIn('navigator.serviceWorker.register("/sw.js")', page)
        self.assertIn('<meta name="theme-color"', page)


if __name__ == "__main__":
    unittest.main()
