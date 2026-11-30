"""The CC0 bed cutter accepts only the indexed licence and keeps a loop's seam."""
import importlib.util
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("music_bed", ROOT / "scripts" / "music-bed.py")
bed = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bed)


class MusicBedTest(unittest.TestCase):
    def test_index_is_cc0_only(self):
        rows = bed.load_sources()
        self.assertEqual({"ambient-deep", "water-flow-loop", "music-underwater"},
                         {row["id"] for row in rows})
        self.assertTrue(all(row["license"] == "CC0-1.0" for row in rows))

    def test_other_license_is_refused(self):
        original = bed.load_sources
        bed.load_sources = lambda index=bed.INDEX: [
            {"id": "stems", "license": "stability-ai-community"}]
        try:
            with self.assertRaises(SystemExit):
                bed.source_by_id("stems")
        finally:
            bed.load_sources = original

    def test_equal_power_wrap_joins_the_next_cycle(self):
        rate = bed.RATE
        bpm = 120.0
        frames = bed.bar_frames(bpm, rate)
        length = 4 * frames
        start_at = bed.SKIP_BARS * frames
        count = start_at + length + rate
        samples = np.zeros(count, dtype=np.float32)
        tone = np.arange(length + rate, dtype=np.float32)
        samples[start_at:] = np.sin(2 * np.pi * tone / length)
        loop, wrap, _start = bed.loop_cut(samples, bpm, 4, rate)
        self.assertEqual(loop.size, 4 * frames)
        self.assertGreater(wrap, 0)
        self.assertLess(bed.seam_discontinuity(loop), 1.5)

    def test_library_files_match_the_index(self):
        for row in bed.load_sources():
            path = bed.source_file(row)
            self.assertTrue(path.is_file())
            self.assertEqual(bed.sha256(path), row["sha256"])


if __name__ == "__main__":
    unittest.main()
