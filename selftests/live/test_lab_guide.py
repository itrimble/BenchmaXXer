#!/usr/bin/env python3
"""lab_guide: the generated block, and splicing it into an instructions file without touching anything else."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import lab_guide  # noqa: E402


def data():
    inv = {"host": "strix2", "online": True, "media": [],
           "presets": [{"name": "halogen-qwen3.8-flash-next", "model": "halogen/qwen3.8-flash-next/x.hgn"},
                       {"name": "flash-next", "model": "official/flash/x.gguf"},
                       {"name": "recipe-only", "model": "official/not-downloaded/x.gguf"}],
           "dirs": {"halogen": ["qwen3.8-flash-next"], "official": ["flash"]}}
    return {"built": "2026-11-28 16:20", "hosts": [inv, {"host": "strix1", "online": False}],
            "groups": [{"cap": "Speech", "use": "Dialogue", "rows": [{"model": "Kokoro 82M", "rocm": "cpu", "hosts": ["strix2"]},
                                                                     {"model": "Not wired", "rocm": "wait", "hosts": ["strix2"]}]}],
            "suites": {"compare": [{"version": 3, "benchmarks": ["a", "b"], "rows": [
                {"model": "local/halogen-qwen3.8-flash-next", "pct": 99.2}]}]}}


class GuideTest(unittest.TestCase):
    def test_block(self):
        b = lab_guide.block(data())
        self.assertTrue(b.startswith(lab_guide.START) and b.rstrip().endswith(lab_guide.END))
        self.assertIn("127.0.0.1:18150/v1", b)
        halogen = next(l for l in b.splitlines() if l.startswith("| `halogen-qwen3.8-flash-next`"))
        plain = next(l for l in b.splitlines() if l.startswith("| `flash-next`"))
        self.assertIn("99.2%", halogen)
        self.assertNotIn("99.2%", plain)   # a suffix is not the same model
        self.assertIn("Kokoro 82M (strix2)", b)
        self.assertNotIn("Not wired", b)   # only working media tools are offered
        self.assertNotIn("strix1", halogen)  # offline host: nothing claimed for it
        self.assertNotIn("recipe-only", b)   # a preset without its weights is not offered
        self.assertEqual(lab_guide.complete(data()), ["strix1"])

    def test_splice_keeps_the_rest(self):
        b = lab_guide.block(data())
        self.assertEqual(lab_guide.splice("", b), b)
        mine = "# My rules\n\n- keep this\n"
        once = lab_guide.splice(mine, b)
        self.assertTrue(once.startswith(mine))
        self.assertEqual(lab_guide.current(once), b)
        newer = b.replace("Ian's coding workstation", "Ian's workstation")
        twice = lab_guide.splice(once + "\n## After\n\n- also keep\n", newer)
        self.assertTrue(twice.startswith(mine))
        self.assertTrue(twice.endswith("## After\n\n- also keep\n"))
        self.assertEqual(twice.count(lab_guide.START), 1)
        self.assertEqual(lab_guide.current(twice), newer)

    def test_digest_ignores_the_scan_time(self):
        b = lab_guide.block(data())
        later = b.replace("2026-11-28 16:20", "2026-11-29 09:00")
        self.assertEqual(lab_guide.digest(b), lab_guide.digest(later))
        self.assertNotEqual(lab_guide.digest(b), lab_guide.digest(b.replace("99.2%", "98%")))


class InventoryDigestTest(unittest.TestCase):
    """The boxes compute the digest with stdlib code inside lab_map.INVENTORY_PY; it must agree with lab_guide's."""

    def test_same_digest_on_the_boxes(self):
        import re
        import lab_map
        src = lab_map.INVENTORY_PY
        start = src.index("def guide_digest(path):")
        func = src[start:src.index('out["guides"]', start)]
        ns = {"hashlib": __import__("hashlib"), "re": re}
        exec(func, ns)
        import tempfile
        b = lab_guide.block(data())
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "AGENTS.md"
            f.write_text("# mine\n\n" + b + "\n## after\n")
            self.assertEqual(ns["guide_digest"](str(f)), lab_guide.file_digest(f.read_text()))
            self.assertEqual(ns["guide_digest"](str(Path(d) / "none.md")), "missing")
        self.assertIn(json_files(), src)

    def test_lab_watch_flags_stale_copies(self):
        import lab_watch
        b = lab_guide.block(data())
        want = lab_guide.digest(b)
        invs = [{"host": "strix2", "online": True, "guides": {"codex": want, "opencode": "missing", "pi": "0" * 16}}]
        from unittest import mock
        with mock.patch.object(Path, "home", return_value=Path("/nonexistent-home")):
            items = lab_watch.guide_drift(invs, want)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["host"], "strix2")
        self.assertIn("opencode, pi", items[0]["text"])


class RouterDriftTest(unittest.TestCase):
    def test_stale_and_missing_router_copies(self):
        import tempfile
        from unittest import mock
        import lab_watch
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            for n in lab_watch.ROUTER_FILES:
                (repo / n).write_text(n)
            want = {n: lab_watch._sha12(repo / n) for n in lab_watch.ROUTER_FILES}
            invs = [{"host": "strix1", "online": True, "router_files": dict(want)},
                    {"host": "strix2", "online": True, "router_files": dict(want, **{"lab_router.py": "old"})}]
            with mock.patch.object(Path, "home", return_value=repo / "nohome"):
                items = lab_watch.router_drift(invs, repo=repo)
        self.assertEqual([(i["host"], i["text"]) for i in items],
                         [("strix2", "lab router files differ from this checkout: lab_router.py"), ("Mac", "lab router not installed")])
        self.assertIn('out["router_files"]', __import__("lab_map").INVENTORY_PY)


def json_files():
    import json
    return json.dumps(lab_guide.GUIDE_FILES)


if __name__ == "__main__":
    unittest.main()
