#!/usr/bin/env python3
"""The image benches' cached fixtures must match their lock file by file, or the run refuses before it starts."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from runner import fixtures as f  # noqa: E402


class ImageLockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name) / "cache"
        for rel, data in (("fixture/stills/a.png", b"a"), ("fixture/models.json", b"{}"), ("hidden/graphs/a.json", b"g")):
            (self.base / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.base / rel).write_bytes(data)
        self.lock = Path(self.tmp.name) / "fixture.lock.json"
        self.lock.write_text(json.dumps({"files": f.image_tree_files(self.base)}))
        p = mock.patch.object(f, "image_lock_path", return_value=self.lock)
        p.start()
        self.addCleanup(p.stop)

    def test_matching_cache_passes(self):
        self.assertEqual(f.image_lock_problems("comfyui-game-trailer", self.base), [])
        self.assertEqual(f.image_lock_problems("godot-golf", self.base), [])   # not an image bench

    def test_changed_missing_and_extra_files_are_caught(self):
        (self.base / "fixture/stills/a.png").write_bytes(b"changed")
        (self.base / "hidden/graphs/a.json").unlink()
        (self.base / "fixture/stills/new.png").write_bytes(b"n")
        got = f.image_lock_problems("comfyui-damage-states", self.base)
        self.assertEqual(len(got), 3)
        self.assertTrue(any("differs" in g for g in got) and any("missing" in g for g in got)
                        and any("not part of" in g for g in got))

    def test_no_lock_refuses(self):
        self.lock.unlink()
        self.assertIn("no fixture lock", f.image_lock_problems("comfyui-game-trailer", self.base)[0])

    def test_the_real_locks_cover_the_reviewed_stills(self):
        for bench, still in (("comfyui-game-trailer", "fixture/stills/platform.png"),
                             ("comfyui-damage-states", "hidden/sources/foundry.png")):
            files = json.loads((ROOT / "benchmarks" / bench / "fixture.lock.json").read_text())["files"]
            self.assertIn(still, files)
        self.assertEqual(f.BLOCKED, {})


if __name__ == "__main__":
    unittest.main()
