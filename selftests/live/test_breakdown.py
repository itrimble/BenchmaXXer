#!/usr/bin/env python3
"""Technical breakdown: the section, its script and the Rankings wiring are present. No browser."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class BreakdownPageTests(unittest.TestCase):
    def test_section_and_script(self):
        html = (ROOT / "index.html").read_text()
        for token in ('id="breakdown"', 'id="breakdown-body"', '/assets/breakdown.js'):
            self.assertIn(token, html)

    def test_worker_precaches_the_script(self):
        self.assertIn('"/assets/breakdown.js"', (ROOT / "assets" / "sw.js").read_text())

    def test_rankings_offers_the_view(self):
        app = (ROOT / "assets" / "app.js").read_text()
        self.assertIn('"breakdown"', app)
        self.assertIn('views: ["leaderboard", "breakdown"]', app)

    def test_renderer_reads_only_the_live_catalog(self):
        script = (ROOT / "assets" / "breakdown.js").read_text()
        self.assertIn('request("/runs")', script)
        self.assertIn("state.data", script)
        self.assertNotIn("Math.random", script)


if __name__ == "__main__":
    unittest.main()
