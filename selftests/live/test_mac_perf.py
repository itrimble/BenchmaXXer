"""artifact_preview.parse_godot_perf: the unscored frame-time summary from a Mac autoplay (27 Nov 2026)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import artifact_preview as ap  # noqa: E402

REAL = """Godot Engine v4.7.2.stable.official.ed1daf0bf - https://godotengine.org
Requested V-Sync mode: Enabled - FPS will likely be capped to the monitor refresh rate.
OpenGL API 4.1 Metal - 90.5 - Compatibility - Using Device: Apple - Apple M4 Max
"""


class GodotPerfTests(unittest.TestCase):
    def test_no_fps_lines(self):
        self.assertIsNone(ap.parse_godot_perf(REAL))

    def test_summary(self):
        text = REAL + "".join(f"Project FPS: {f} ({1000 / f:.2f} mspf)\n" for f in [30, 45, 120, 119, 120, 60, 120, 118])
        p = ap.parse_godot_perf(text)
        self.assertEqual(p["godot"], "v4.7.2.stable.official.ed1daf0bf")
        self.assertEqual(p["renderer"], "Compatibility")
        self.assertEqual(p["device"], "Apple - Apple M4 Max")
        self.assertEqual(p["samples"], 6)            # the first two (loading) dropped
        self.assertEqual(p["fps_low_5pct"], 60)
        self.assertEqual(p["mspf_p95"], 16.67)
        self.assertTrue(p["vsync_capped"])


    def test_endless_output_is_bounded(self):
        import io
        noise = (b"x" * 100_000 + b"\n") * 50 + b"y" * 1_000_000   # long lines and an unterminated tail
        fps = b"".join(f"Project FPS: 60 (16.67 mspf)\n".encode() for _ in range(ap.PERF_KEEP_LINES + 500))
        kept = ap._perf_lines(io.BytesIO(noise + fps))
        self.assertEqual(kept.count("Project FPS"), ap.PERF_KEEP_LINES)
        self.assertNotIn("xxxx", kept)


if __name__ == "__main__":
    unittest.main()
