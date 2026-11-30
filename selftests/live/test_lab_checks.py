#!/usr/bin/env python3
"""The lab checks behind the lab map: parity, orphans, warnings, readiness (and its drift guards), suite summaries,
version watch and the pin sync plan. No SSH and no network: inventories, receipts and caches are built here."""
import importlib.util
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import lab_watch  # noqa: E402
import readiness  # noqa: E402
import suite_report  # noqa: E402
import version_watch  # noqa: E402

spec = importlib.util.spec_from_file_location("sync_pins", ROOT / "scripts" / "sync-pins.py")
sync_pins = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync_pins)


def inv(host, **kw):
    base = {"host": host, "online": True, "media": [], "voices": [], "images": [], "presets": [], "dirs": {},
            "comfy": {"version": "0.46.3", "nodes": ["ComfyUI-GGUF"], "templates": "0.11.118"}, "llama_cpp": "b12779",
            "podman": "6.1.4", "torch": "2.15", "opencode": ["2.4.2"], "hashes": {}, "comfy_8188": {}, "gpu_lock": "",
            "gpu_lock_host_pid_alive": None, "containers_started": {}, "partials": [], "fetch_fail": [], "now": 1_000_000,
            "disk_free_gib": 250, "disk_gib": 1900}
    base.update(kw)
    return base


class WatchTest(unittest.TestCase):
    def test_parity_lists_only_what_differs(self):
        a = inv("strix1", media=[{"path": "media/x/a.safetensors"}], voices=["af_heart"], images=["s:2026-11-25"])
        b = inv("strix2", media=[{"path": "media/x/a.safetensors"}, {"path": "media/x/b.safetensors"}],
                voices=["af_heart", "am_michael"], images=["s:2026-11-25", "s:2026-11-28"])
        with mock.patch.object(lab_watch, "_mac_hashes", return_value={}):
            items = {r["item"]: r["values"] for r in lab_watch.parity([a, b])}
        self.assertEqual(items["media/x/b.safetensors"], {"strix1": "missing", "strix2": "present"})
        self.assertNotIn("media/x/a.safetensors", items)
        self.assertIn("Kokoro voices", items)
        self.assertIn("sandbox images", items)
        self.assertNotIn("llama.cpp build", items)

    def test_orphans_comfy_dead_lock_and_old_container(self):
        a = inv("strix1", comfy_8188={"pid": 42, "owned": False, "started": 1_000_000 - 18 * 3600},
                gpu_lock='{"owner": "h3-timing", "pid": 7}', gpu_lock_host_pid_alive=False,
                containers_started={"bench-run-abc": 1_000_000 - 6 * 3600, "halogen-18102": 1})
        b = inv("strix2", comfy_8188={"pid": 43, "owned": True})
        kinds = [(i["host"], i["text"].split()[0]) for i in lab_watch.orphans([a, b])]
        self.assertIn(("strix1", "ComfyUI"), kinds)
        self.assertIn(("strix1", "GPU"), kinds)
        self.assertIn(("strix1", "bench-run-abc"), kinds)
        self.assertNotIn(("strix2", "ComfyUI"), kinds)

    def test_warnings_disk_downloads_heat(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "lab.sqlite"
            con = sqlite3.connect(db)
            con.execute("create table run_telemetry (host, ts, edge_c, gtt_used_gib, gen_tps, run_id)")
            now = time.time()
            con.executemany("insert into run_telemetry values (?,?,?,?,?,?)",
                            [("strix1", now - 1800 + i * 60, 97.0, 60, 10, "r") for i in range(30)])
            con.commit(); con.close()
            a = inv("strix1", partials=[{"path": "media/x.part", "bytes": 2**30, "age_s": 3600}], disk_free_gib=40)
            fake = mock.Mock(free=5 * 2**30)
            with mock.patch.object(lab_watch, "DB", db), mock.patch.object(lab_watch.shutil, "disk_usage", return_value=fake):
                kinds = {(i["host"], i["kind"]) for i in lab_watch.warnings([a, {"host": "strix2", "online": False, "error": "x"}], now)}
        self.assertTrue({("Mac", "disk"), ("strix1", "disk"), ("strix1", "download"), ("strix1", "heat"), ("strix2", "offline")} <= kinds)


class ReadinessTest(unittest.TestCase):
    def test_every_frozen_prompt_hash_still_matches(self):
        # The tracker is the record of what each v3 run saw. A prompt edit needs a tracker amendment, or this fails.
        frozen = readiness.frozen_hashes()
        self.assertGreaterEqual(len(frozen), 24)
        changed = {b: (h, readiness.prompt_hash(b)) for b, h in frozen.items() if readiness.prompt_hash(b) != h}
        self.assertEqual(changed, {})

    def test_blocked_benchmarks_are_really_still_unfrozen(self):
        # A blocked benchmark must not have a frozen fixture lock, and the scheduler must not block one that does.
        from runner import fixtures, schedule
        for bench in fixtures.BLOCKED:   # blocked means "not frozen": no committed lock may exist for it
            self.assertFalse((ROOT / "benchmarks" / bench / "fixture.lock.json").exists(), f"{bench} has a lock but is blocked")
        for bench in schedule.BLOCKED:
            self.assertNotIn(bench, fixtures.SPECS, f"{bench}: scheduler blocks a benchmark with a frozen fixture")

    def test_table_covers_the_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = readiness.table(Path(tmp))
        ids = [r["id"] for r in rows]
        self.assertEqual(len(ids), 25)
        self.assertEqual({r["id"] for r in rows if r["fixture"] == "blocked"}, set())   # image fixtures frozen 28 Nov


def receipt(runs, rid, bench, model, score, of, version=3, timed_out=False, error=None, wall=600):
    d = runs / rid
    d.mkdir()
    (d / "receipt.json").write_text(json.dumps({
        "run_id": rid, "benchmark": bench, "model": {"id": model}, "error": error, "timed_out": timed_out, "wall_s": wall,
        "prompt": {"version": version}, "score_summary": None if score is None else {"scripted": score, "of": of},
        "started": time.time()}))


class SuiteTest(unittest.TestCase):
    def test_same_set_comparison_ignores_what_only_one_model_ran(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp)
            receipt(runs, "v3-a-golf-opencode-local-a-r1", "golf", "local/a", 70, 70)
            receipt(runs, "v3-a-voxel-opencode-local-a-r1", "voxel", "local/a", 40, 80, timed_out=True)
            receipt(runs, "v3-b-golf-opencode-local-b-r1", "golf", "local/b", 35, 70)
            receipt(runs, "v3-b-voxel-opencode-local-b-r1", "voxel", "local/b", 80, 80)
            receipt(runs, "v3-b-pinball-opencode-local-b-r1", "pinball", "local/b", 80, 80)   # only b ran it
            receipt(runs, "v3-b-trailer-opencode-local-b-r1", "trailer", "local/b", None, None,
                    error="RuntimeError: trailer: fixture blocked: no stills")
            receipt(runs, "20261128-golf-opencode-local-c", "golf", "local/c", 70, 70)   # single run, not a suite
            r = suite_report.report(runs)
        v3 = r["compare"][0]
        self.assertEqual(v3["benchmarks"], ["golf", "voxel"])
        rows = {x["model"]: x for x in v3["rows"]}
        self.assertEqual(rows["local/a"]["pct"], 73.3)
        self.assertEqual(rows["local/b"]["pct"], 76.7)
        self.assertEqual(rows["local/a"]["timeouts"], 1)
        b = next(s for s in r["suites"] if s["suite"] == "v3-b")
        self.assertEqual((b["scored"], b["failed"]), (3, 1))
        self.assertEqual(b["reasons"], {"fixture blocked": 1})
        self.assertNotIn("20261128", [s["suite"][:8] for s in r["suites"]])


class EscapeTest(unittest.TestCase):
    def test_receipt_text_never_reaches_the_page_as_markup(self):
        import lab_map_sections
        evil = '<img src=x onerror="alert(1)">'
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp)
            receipt(runs, "v3-x-golf-opencode-local-x-r1", "golf", "local/" + evil, 70, 70)
            receipt(runs, "v3-y-golf-opencode-local-y-r1", "golf", "local/y", 35, "70" + evil)
            receipt(runs, "v3-x-voxel-opencode-local-x-r1", "voxel", "local/" + evil, None, None,
                    error="RuntimeError: voxel: " + evil)
            html = lab_map_sections.suites(suite_report.report(runs))
            rows = readiness.table(runs)
        self.assertNotIn("<img", html)
        self.assertIn("&lt;img", html)
        self.assertNotIn("<img", lab_map_sections.readiness(rows))


class VersionTest(unittest.TestCase):
    def test_compare_rules(self):
        self.assertEqual(version_watch._compare("llama.cpp", "b12779", "b12835"), ("behind", "56 builds behind"))
        self.assertEqual(version_watch._compare("ComfyUI", "0.46.3", "0.46.0")[0], "current")   # built past the release
        self.assertEqual(version_watch._compare("podman", "6.1.4", "6.2.1")[0], "behind")
        self.assertEqual(version_watch._compare("x", None, "1")[0], "unknown")

    def test_report_reads_the_cache_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "vw.json"
            cache.write_text(json.dumps({"checked": time.time(), "latest": {"llama.cpp": "b12780"}, "errors": {}}))
            with mock.patch.object(version_watch, "CACHE", cache), mock.patch.object(version_watch, "_get") as net:
                rows = {r["name"]: r for r in version_watch.report([inv("strix1"), inv("strix2", llama_cpp="b12700")])["rows"]}
                net.assert_not_called()
        self.assertEqual(rows["llama.cpp"]["detail"], "80 builds behind")   # the worst host decides


class SyncPinsTest(unittest.TestCase):
    def test_manifest_parses_and_plan_copies_host_to_host(self):
        rows = sync_pins.pins()
        self.assertTrue(any(r["rel"].endswith("voices/bm_george.pt") for r in rows))
        pin = next(r for r in rows if r["rel"].endswith("voices/bm_george.pt"))
        state = {"strix1": {"sizes": {pin["rel"]: None}, "lock": ""}, "strix2": {"sizes": {pin["rel"]: pin["size"]}, "lock": ""}}
        copies, missing = sync_pins.plan([pin], state)
        self.assertEqual([(src, dst) for _p, src, dst in copies], [("strix2", "strix1")])
        self.assertEqual(missing, [])
        send, verify = sync_pins.copy_cmd(pin, "strix1")
        self.assertIn("ssh -o BatchMode=yes strix1", send)
        self.assertIn(".part", send)
        self.assertIn(pin["sha"], verify)
        self.assertIn("chmod 444", verify)
        none = {"strix1": {"sizes": {pin["rel"]: None}, "lock": ""}, "strix2": {"sizes": {pin["rel"]: 1}, "lock": ""}}
        self.assertEqual(sync_pins.plan([pin], none)[1], [pin])   # a wrong size counts as missing, never a source

    def test_bad_rows_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "pins.tsv"
            bad.write_text("repo\trev\t../etc/passwd\t" + "a" * 64 + "\t1\tmedia\n")
            with self.assertRaises(SystemExit):
                sync_pins.pins(bad)


if __name__ == "__main__":
    unittest.main()
