"""Offline tests for the telemetry probe, the sampler's rate maths and llama-bench cards.

    python3 -m unittest discover -s selftests/telemetry -v

No host, SSH or GPU is touched: the probe reads a fake /sys and /proc tree, systemctl and journalctl are stubbed,
/slots and /metrics come from a loopback HTTP server, and fleet.ssh is replaced for the sampler and card tests.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import probe_telemetry as probe_host  # noqa: E402  (safe to import: the sampler only runs under __main__)
import telemetry  # noqa: E402
import llamabench  # noqa: E402

GIB = 2**30


def write(root, rel, text):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(text) + "\n")


def fake_tree(root, rx=1000, tx=2000, jiffies="100 0 50 1000 10 0 0 0 0 0"):
    s = f"{root}/sys"
    for rel, value in {
        "class/hwmon/hwmon0/name": "acpitz", "class/hwmon/hwmon0/temp1_input": 54000,
        "class/hwmon/hwmon1/name": "nvme", "class/hwmon/hwmon1/temp1_input": 41850, "class/hwmon/hwmon1/temp1_label": "Composite",
        "class/hwmon/hwmon2/name": "amdgpu", "class/hwmon/hwmon2/power1_average": 18879000,
        "class/hwmon/hwmon2/power1_input": 18857000, "class/hwmon/hwmon2/power1_label": "PPT",
        "class/hwmon/hwmon2/temp1_input": 40000, "class/hwmon/hwmon2/temp1_label": "edge",
        "class/hwmon/hwmon2/freq1_input": 600000000, "class/hwmon/hwmon2/freq1_label": "sclk",
        "class/hwmon/hwmon2/in0_input": 0, "class/hwmon/hwmon2/in0_label": "vddgfx",
        "class/hwmon/hwmon3/name": "k10temp", "class/hwmon/hwmon3/temp1_input": 57250, "class/hwmon/hwmon3/temp1_label": "Tctl",
        "class/drm/card1/device/mem_info_gtt_total": 120 * GIB, "class/drm/card1/device/mem_info_gtt_used": 9 * GIB,
        "class/drm/card1/device/mem_info_vram_total": GIB, "class/drm/card1/device/mem_info_vram_used": GIB // 2,
        "class/net/thunderbolt0/operstate": "up", "class/net/thunderbolt0/speed": 20000, "class/net/thunderbolt0/mtu": 1500,
        "class/net/thunderbolt0/statistics/rx_bytes": rx, "class/net/thunderbolt0/statistics/tx_bytes": tx,
        "class/net/thunderbolt0/device/uevent": "", "class/net/lo/statistics/rx_bytes": 5, "class/net/lo/operstate": "unknown",
        "bus/thunderbolt/devices/1-0/generation": 4, "bus/thunderbolt/devices/1-2/rx_speed": "10.0 Gb/s",
        "bus/thunderbolt/devices/1-2/tx_speed": "10.0 Gb/s", "bus/thunderbolt/devices/1-2/rx_lanes": 2,
        "bus/thunderbolt/devices/1-2/tx_lanes": 2, "bus/thunderbolt/devices/1-2/device_name": "strix2",
        "bus/thunderbolt/devices/1-2/vendor_name": "Linux", "bus/thunderbolt/devices/1-2/1-2.0/net/thunderbolt0/uevent": "",
    }.items():
        write(s, rel, value)
    p = f"{root}/proc"
    write(p, "meminfo", "MemTotal: 130000000 kB\nMemAvailable: 90000000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB")
    write(p, "stat", f"cpu  {jiffies}\ncpu0 1 2 3")
    write(p, "loadavg", "0.15 0.29 0.46 1/900 1234")
    write(p, "sys/kernel/random/boot_id", "boot-a")
    return s, p


JOURNAL = [
    {"__REALTIME_TIMESTAMP": "1795639803414004", "_PID": "266919", "_SYSTEMD_USER_UNIT": "llama-server-18083.service",
     "MESSAGE": "4.08.554.507 I slot print_timing: id  3 | task 2377 | prompt eval time =     282.48 ms /   601 tokens "
                "(    0.47 ms per token,  2127.61 tokens per second)"},
    {"__REALTIME_TIMESTAMP": "1795639803414004", "_PID": "266919", "_SYSTEMD_USER_UNIT": "llama-server-18083.service",
     "MESSAGE": "4.08.554.511 I slot print_timing: id  3 | task 2377 |        eval time =     963.44 ms /    96 tokens "
                "(   10.14 ms per token,    98.60 tokens per second)"},
    {"__REALTIME_TIMESTAMP": "1795639803414004", "_PID": "266919", "_SYSTEMD_USER_UNIT": "llama-server-18083.service",
     "MESSAGE": "4.08.554.511 I slot print_timing: id  3 | task 2377 |       total time =    1245.92 ms /   697 tokens"},
    {"__REALTIME_TIMESTAMP": "1795639803500000", "_PID": "266919", "MESSAGE": [1, 2, 3]},  # binary message: skipped
]

SLOTS = [{"id": 0, "n_ctx": 65536, "is_processing": True, "id_task": 7, "n_prompt_tokens": 600,
          "n_prompt_tokens_processed": 600, "n_prompt_tokens_cache": 0, "prompt": "SECRET PROMPT TEXT",
          "params": {"temperature": 0.0}, "next_token": [{"has_next_token": True, "n_decoded": 40, "n_remain": 56}]},
         {"id": 1, "n_ctx": 65536, "is_processing": False}]
METRICS = ("# HELP llamacpp:prompt_tokens_total Number of prompt tokens processed.\n"
           "# TYPE llamacpp:prompt_tokens_total counter\nllamacpp:prompt_tokens_total 1200\n"
           "llamacpp:tokens_predicted_total 300\nllamacpp:prompt_seconds_total 0.6\n"
           "llamacpp:tokens_predicted_seconds_total 3\nllamacpp:requests_processing 1\n")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps(SLOTS) if self.path == "/slots" else METRICS if self.path == "/metrics" else None
        self.send_response(200 if body else 404)
        self.end_headers()
        if body:
            self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sys, self.proc = fake_tree(self.tmp.name)
        patches = [mock.patch.object(probe_host, "SYS", self.sys), mock.patch.object(probe_host, "PROC", self.proc)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def test_sensors_report_only_what_exists(self):
        with mock.patch.object(probe_host, "_run", return_value=""):
            sample = probe_host.telemetry_sample()
        self.assertEqual(sample["power_w"], {"amdgpu/PPT": 18.86, "amdgpu/PPT avg": 18.88})
        self.assertEqual(sample["temp_c"]["amdgpu/edge"], 40.0)
        self.assertEqual(sample["temp_c"]["k10temp/Tctl"], 57.25)
        self.assertEqual(sample["temp_c"]["nvme/Composite"], 41.85)
        self.assertEqual(sample["freq_mhz"], {"amdgpu/sclk": 600})
        self.assertEqual(sample["fan_rpm"], {})
        self.assertIn("fan_rpm", sample["absent"])
        self.assertEqual(sample["volt_mv"], {}, "a 0 mV reading is not a voltage")
        self.assertIn("volt_mv:amdgpu/vddgfx", sample["absent"])
        self.assertEqual(sample["gpu_mem"]["gtt_total"], 120 * GIB)
        self.assertEqual(list(sample["net"]), ["thunderbolt0"], "lo has no device link and is skipped")
        self.assertEqual(sample["net"]["thunderbolt0"]["speed_mbps"], 20000)
        link = sample["thunderbolt"][0]
        self.assertEqual((link["peer_name"], link["rx_gbps"], link["generation"], link["net"]), ("strix2", 20.0, 4, ["thunderbolt0"]))
        self.assertEqual(sample["mem"]["available"], 90000000 * 1024)
        self.assertEqual(sample["cpu"]["jiffies"][:4], [100, 0, 50, 1000])
        self.assertEqual(sample["boot_id"], "boot-a")
        self.assertNotIn("link_ip", json.dumps(sample))

    def test_journal_timings_pair_prompt_and_generation(self):
        text = "\n".join(json.dumps(entry) for entry in JOURNAL) + "\nnot json\n"
        with mock.patch.object(probe_host, "_run", return_value=text):
            requests = probe_host._timings(0)
        self.assertEqual(len(requests), 1)
        r = requests[0]
        self.assertEqual((r["port"], r["pid"], r["slot"], r["task"]), (18083, 266919, 3, 2377))
        self.assertEqual((r["prompt_tokens"], r["gen_tokens"]), (601, 96))
        self.assertAlmostEqual(r["prompt_tps"], 2127.6, places=0)  # llama-server logged 2127.61
        self.assertAlmostEqual(r["gen_tps"], 99.6, places=0)  # logged 98.60 is per-token mean; tokens/ms is 99.64
        self.assertAlmostEqual(r["t"], 1795639803.414004)

    def test_units_and_server_flags(self):
        show = ("Id=llama-server-18083.service\nActiveState=active\nMainPID=4242\n\n"
                "Id=llama-rpc-50052.service\nActiveState=inactive\nMainPID=0\n")
        cmdline = "\0".join([os.path.expanduser("~/.local/src/llama.cpp/build-vk/bin/llama-server"), "-m", "/m/x.gguf",
                             "--port", "18083", "-c", "65536", "--alias", "mellum", "--metrics"]) + "\0"
        write(self.proc, "4242/cmdline", "")
        Path(self.proc, "4242/cmdline").write_bytes(cmdline.encode())
        with mock.patch.object(probe_host, "_run", return_value=show):
            units = probe_host._units()
        self.assertEqual([u["Id"] for u in units], ["llama-server-18083.service", "llama-rpc-50052.service"])
        with mock.patch("os.path.realpath", return_value=os.path.expanduser("~/.local/src/llama.cpp/build-vk/bin/llama-server")):
            server = probe_host._server(units[0])
        self.assertEqual((server["port"], server["alias"], server["model_file"], server["ctx"]), (18083, "mellum", "x.gguf", 65536))
        self.assertEqual(server["engine"], "llama.cpp")
        self.assertEqual(server["backend"], "Vulkan")
        self.assertEqual(server["build"], "llama.cpp/build-vk")
        self.assertTrue(server["metrics_enabled"])

    def test_engine_identification_variants(self):
        home = os.path.expanduser("~")
        # 1. Strata runs through Python venv serve/server.py --engine strata
        name, backend, _ = probe_host._identify_engine(
            "100", "/usr/bin/python3.13",
            [f"{home}/.local/src/strata/terminal/.venv/bin/python", "serve/server.py", "--engine", "strata"])
        self.assertEqual(name, "Strata")
        self.assertIn("HIP", backend)

        # 2. StrixFold vs TensorFold share binary basename 'tensorfold-native': path MUST distinguish them
        sf_name, sf_backend, _ = probe_host._identify_engine(
            "101", f"{home}/.local/src/strixfold/zig-out/native-hip/bin/tensorfold-native",
            [f"{home}/.local/src/strixfold/zig-out/native-hip/bin/tensorfold-native", "serve"])
        tf_name, tf_backend, _ = probe_host._identify_engine(
            "102", f"{home}/.local/src/tensorfold/zig-out/native-hip/bin/tensorfold-native",
            [f"{home}/.local/src/tensorfold/zig-out/native-hip/bin/tensorfold-native", "serve"])
        self.assertEqual(sf_name, "StrixFold")
        self.assertIn("TP2", sf_backend)
        self.assertEqual(tf_name, "TensorFold")
        self.assertNotIn("TP2", tf_backend)

        # 3. StrixFold rank-1 worker (tf-dsv41-lanes)
        r1_name, r1_backend, _ = probe_host._identify_engine(
            "103", f"{home}/tfp/deploy/current/bin/tf-dsv41-lanes", ["tf-dsv41-lanes"])
        self.assertEqual(r1_name, "StrixFold")
        self.assertIn("worker", r1_backend)

        # 4. Halogen container detected via podman ps JSON
        podman_json = json.dumps([{
            "Image": "ghcr.io/peonist-ai/halogen-flash-server:0.20.7",
            "Command": ["/usr/local/bin/flash_serve"],
            "Ports": [{"host_ip": "127.0.0.1", "host_port": 18105}],
        }])
        def fake_run(args, timeout=2):
            if args[:2] == ["podman", "ps"]:
                return podman_json
            return ""
        with mock.patch.object(probe_host, "_run", side_effect=fake_run):
            extra = probe_host._extra_servers(set())
        self.assertEqual(len(extra), 1)
        self.assertEqual((extra[0]["engine"], extra[0]["port"]), ("Halogen", 18105))
        self.assertIn("0.20.7", extra[0]["backend"])

    def test_fetch_whitelists_slots_and_parses_metrics(self):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        server = {"port": httpd.server_address[1], "slots_enabled": True, "metrics_enabled": True}
        probe_host._fetch(server)
        self.assertNotIn("fetch_error", server)
        self.assertNotIn("SECRET", json.dumps(server), "prompt text must never leave the host")
        self.assertEqual(server["slots"][0]["n_decoded"], 40)
        self.assertIsNone(server["slots"][1]["n_decoded"])
        self.assertEqual(server["metrics"]["tokens_predicted_total"], 300.0)
        self.assertEqual(server["metrics"]["requests_processing"], 1.0)


def raw(t, mono, rx, tx, jiffies, slots=None, metrics=None, boot="boot-a", pid=10):
    servers = [] if slots is None else [{"port": 18083, "pid": pid, "alias": "m", "slots": slots, "metrics": metrics}]
    return {"t": t, "mono": mono, "boot_id": boot, "cost_ms": 20.0, "power_w": {"amdgpu/PPT": 30.0}, "temp_c": {},
            "freq_mhz": {}, "gpu_mem": {"gtt_used": 9 * GIB, "gtt_total": 120 * GIB}, "cpu": {"count": 32, "load1": 0.5, "jiffies": jiffies},
            "mem": {"total": 124 * GIB, "available": 96 * GIB, "swap_total": 0, "swap_free": 0},
            "net": {"thunderbolt0": {"rx_bytes": rx, "tx_bytes": tx, "speed_mbps": 20000, "oper": "up"}},
            "servers": servers, "requests": [], "absent": {"fan_rpm": "none"}}


def slot(task, processing, processed, decoded, sid=0):
    return {"id": sid, "id_task": task, "is_processing": processing, "n_prompt_tokens_processed": processed, "n_decoded": decoded}


class DeriveTests(unittest.TestCase):
    def test_bandwidth_cpu_and_first_point(self):
        a = raw(100.0, 10.0, 1_000_000, 0, [100, 0, 50, 1000, 0, 0, 0, 0])
        b = raw(102.0, 12.0, 1_000_000 + 250_000_000, 125_000, [200, 0, 100, 1050, 0, 0, 0, 0])
        first = telemetry.derive(None, a)
        self.assertIsNone(first["dt_s"])
        self.assertIsNone(first["net"]["thunderbolt0"]["rx_mbps"])
        point = telemetry.derive(a, b)
        self.assertEqual(point["dt_s"], 2.0)
        self.assertEqual(point["net"]["thunderbolt0"]["rx_mbps"], 1000.0)  # 250 MB in 2 s = 1000 Mbit/s
        self.assertEqual(point["net"]["thunderbolt0"]["tx_mbps"], 0.5)
        self.assertEqual(point["cpu"]["pct"], 75.0)  # 150 busy of 200 jiffies
        self.assertEqual(point["gpu"]["gtt_total_gib"], 120.0)

    def test_counter_reset_and_reboot_give_no_rate(self):
        a, b = raw(100.0, 10.0, 5000, 5000, None), raw(101.0, 11.0, 10, 10, None)
        self.assertIsNone(telemetry.derive(a, b)["net"]["thunderbolt0"]["rx_mbps"])
        self.assertIsNone(telemetry.derive(a, raw(101.0, 1.0, 9000, 9000, None, boot="boot-b"))["dt_s"])

    def test_slot_token_rates(self):
        a = raw(100.0, 10.0, 0, 0, None, slots=[slot(7, True, 600, 10), slot(5, False, 0, 0, sid=1)])
        b = raw(102.0, 12.0, 0, 0, None, slots=[slot(7, True, 600, 70), slot(9, True, 300, 4, sid=1)])
        server = telemetry.derive(a, b)["servers"][0]
        self.assertEqual(server["busy_slots"], 2)
        self.assertEqual(server["gen_tps"], 32.0)  # (60 same task + 4 new task) / 2 s
        self.assertEqual(server["prompt_tps"], 150.0)  # 300 prompt tokens of the new task / 2 s
        restarted = telemetry.derive(a, raw(102.0, 12.0, 0, 0, None, slots=[slot(1, True, 50, 5)], pid=11))["servers"][0]
        self.assertIsNone(restarted["gen_tps"], "a new server process has no previous sample to diff against")

    def test_slot_stage_prefill_decode_and_no_answer(self):
        idle = telemetry.slot_stage([slot(None, False, None, None)])
        self.assertEqual(idle["stage"], "idle")
        prefill = telemetry.slot_stage([{**slot(7, True, 300, 0), "n_prompt_tokens": 900, "n_ctx": 65536, "n_remain": -1}])
        self.assertEqual((prefill["stage"], prefill["slot_tokens"], prefill["slot_ctx"]), ("prefill", 900, 65536))
        decode = telemetry.slot_stage([{**slot(7, True, 900, 40), "n_prompt_tokens": 900, "n_remain": 984}])
        self.assertEqual((decode["stage"], decode["decoded"], decode["remain"], decode["slot_tokens"]), ("decode", 40, 984, 940))
        self.assertEqual(telemetry.slot_stage([slot(1, True, 9, 0), slot(2, True, 9, 5, sid=1)])["stage"], "prefill + decode")
        self.assertEqual(telemetry.slot_stage(None, "TimeoutError")["stage"], "no /slots answer")
        self.assertIsNone(telemetry.slot_stage(None)["stage"])
        point = telemetry.derive(None, raw(1.0, 1.0, 0, 0, None, slots=[slot(7, True, 600, 10)]))
        self.assertEqual(point["servers"][0]["stage"], "decode")

    def test_metrics_rates(self):
        m1 = {"prompt_tokens_total": 1000, "tokens_predicted_total": 100, "prompt_seconds_total": 0.5,
              "tokens_predicted_seconds_total": 2.0, "requests_processing": 1}
        m2 = {"prompt_tokens_total": 3000, "tokens_predicted_total": 300, "prompt_seconds_total": 1.5,
              "tokens_predicted_seconds_total": 4.0, "requests_processing": 0}
        rates = telemetry.derive(raw(100.0, 10.0, 0, 0, None, slots=[], metrics=m1),
                                 raw(104.0, 14.0, 0, 0, None, slots=[], metrics=m2))["servers"][0]["metrics_rates"]
        self.assertEqual((rates["gen_tps"], rates["prompt_tps"]), (50.0, 500.0))
        self.assertEqual((rates["gen_speed_tps"], rates["prompt_speed_tps"]), (100.0, 2000.0))

    def test_halogen_metrics_derivation_and_requests(self):
        # Halogen /slots has only id + n_ctx (no is_processing/n_decoded); all live stats come from /metrics
        hal_slots = [{"id": 0, "n_ctx": 262144}, {"id": 1, "n_ctx": 262144}]
        m1 = {"prompt_tokens_total": 10000, "prompt_seconds_total": 10.0,
              "tokens_predicted_total": 4000, "tokens_predicted_seconds_total": 50.0,
              "predicted_tokens_seconds": 0.0, "prompt_tokens_seconds": 0.0,
              "requests_processing": 1.0, "kv_cache_tokens": 65536.0, "kv_cache_usage_ratio": 0.125,
              "halogen_kv_pool_positions": 524288.0, "halogen_busy_for_seconds": 12.4,
              "halogen_draft_tokens_total": 1000.0, "halogen_draft_tokens_accepted_total": 780.0}
        m2 = {**m1, "prompt_tokens_total": 12000, "prompt_seconds_total": 11.0,
              "tokens_predicted_total": 4900, "tokens_predicted_seconds_total": 60.0,
              "predicted_tokens_seconds": 90.0, "prompt_tokens_seconds": 2000.0,
              "requests_processing": 0.0, "halogen_busy_for_seconds": 0.0}
        s1 = raw(100.0, 10.0, 0, 0, None, slots=hal_slots, metrics=m1, pid=0)
        s2 = raw(101.5, 11.5, 0, 0, None, slots=hal_slots, metrics=m2, pid=0)
        s1["servers"][0].update({"port": 18102, "alias": "halogen-qwen3.8-flash-next", "engine": "Halogen", "ctx": 262144})
        s2["servers"][0].update({"port": 18102, "alias": "halogen-qwen3.8-flash-next", "engine": "Halogen", "ctx": 262144})

        # Sample 1 (in-flight): busy_slots=1, stage=decode, session avg + KV pool + busy_for_s
        p1 = telemetry.derive(None, s1)["servers"][0]
        self.assertEqual((p1["busy_slots"], p1["stage"], p1["busy_for_s"]), (1, "decode", 12.4))
        self.assertEqual((p1["metrics_gen_avg_tps"], p1["metrics_prompt_avg_tps"]), (80.0, 1000.0))
        self.assertEqual((p1["slot_tokens"], p1["slot_ctx"], p1["kv_pct"]), (65536, 524288, 12.5))
        self.assertEqual(p1["draft_accept_pct"], 78.0)

        # Sample 2 (turn completed): exact per-turn gen_tps & prompt_tps from server counter deltas
        p2 = telemetry.derive(s1, s2)["servers"][0]
        self.assertEqual((p2["busy_slots"], p2["stage"]), (0, "idle"))
        self.assertEqual((p2["gen_tps"], p2["prompt_tps"]), (90.0, 2000.0))

        # Sampler records the completed turn as last_request
        replies = iter([json.dumps({"telemetry": s1}), json.dumps({"telemetry": s2})])
        with mock.patch.object(telemetry.fleet, "ssh", lambda *a, **k: next(replies)):
            t = telemetry.Telemetry(("strix2",), interval=1.5, window=600)
            t.poll_all()
            t.poll_all()
        srv = t.snapshot()["hosts"]["strix2"]["servers"][0]
        self.assertEqual(srv["last_request"]["gen_tps"], 90.0)
        self.assertEqual(srv["last_request"]["prompt_tps"], 2000.0)
        self.assertEqual(srv["last_request"]["gen_tokens"], 900)
        self.assertEqual(srv["metrics_gen_avg_tps"], 81.67)

    def test_kv_cache_slots_and_metrics(self):
        s_slots = [{**slot(7, True, 30000, 2768), "n_prompt_tokens": 30000, "n_prompt_tokens_cache": 25000, "n_ctx": 65536}]
        d1 = telemetry.derive(None, raw(1.0, 1.0, 0, 0, None, slots=s_slots))["servers"][0]
        self.assertEqual(d1["kv_source"], "/slots")
        self.assertEqual(d1["kv_pct"], 50.0)
        self.assertAlmostEqual(d1["kv_cached_pct"], 38.1, places=1)
        d2 = telemetry.derive(None, raw(1.0, 1.0, 0, 0, None, slots=s_slots,
                                        metrics={"kv_cache_usage_ratio": 0.625, "kv_cache_tokens": 40960}))["servers"][0]
        self.assertEqual((d2["kv_source"], d2["kv_pct"], d2["kv_tokens"]), ("/metrics", 62.5, 40960))

    def test_gpu_metrics_tb_rtt_and_wall_power(self):
        import struct
        with tempfile.TemporaryDirectory() as tmp:
            s_dir, p_dir = fake_tree(tmp)
            gm = bytearray(264)
            struct.pack_into("<HBB", gm, 0, 264, 3, 0)
            struct.pack_into("<HH", gm, 4, 6500, 6200)
            struct.pack_into("<HH", gm, 42, 87, 0)
            struct.pack_into("<HH", gm, 94, 41000, 2500)
            struct.pack_into("<HH", gm, 174, 2850, 1400)
            Path(s_dir, "class/drm/card1/device/gpu_metrics").write_bytes(gm)
            wp = Path(tmp) / "wall-power.json"
            wp.write_text(json.dumps({"watts": 118.4, "updated": 1e12, "source": "shelly"}))

            def fake_run(args, timeout=2):
                if args[:2] == ["ip", "neigh"]:
                    return "169.254.99.2 lladdr aa:bb:cc:dd:ee:ff REACHABLE\n"
                if args[0] == "ping":
                    return "64 bytes from 169.254.99.2: icmp_seq=1 ttl=64 time=0.245 ms\n"
                return ""

            with mock.patch.object(probe_host, "SYS", s_dir), \
                    mock.patch.object(probe_host, "PROC", p_dir), \
                    mock.patch.object(probe_host, "WALL_POWER_FILE", str(wp)), \
                    mock.patch.object(probe_host, "_run", side_effect=fake_run), \
                    mock.patch("time.time", return_value=1e12 + 2):
                sample = probe_host.telemetry_sample()
            self.assertEqual(sample["gpu_metrics"]["gfx_act_pct"], 87)
            self.assertEqual(sample["gpu_metrics"]["gfx_clk_mhz"], 2850)
            self.assertNotIn("gpu_busy_pct", sample["absent"])
            self.assertEqual(sample["tb_rtt_us"], 245.0)
            self.assertNotIn("169.254.99.2", json.dumps(sample), "link-local peer IP must never leak")
            self.assertEqual(sample["wall_power"]["watts"], 118.4)
            self.assertNotIn("wall_power_w", sample["absent"])


class SamplerTests(unittest.TestCase):
    def test_poll_dedups_requests_and_keeps_window(self):
        request = {"t": 999.0, "port": 18083, "pid": 10, "task": 1, "slot": 0, "gen_tps": 50.0, "prompt_tps": 900.0}
        old = {"t": 1.0, "port": 18083, "pid": 3, "task": 9, "slot": 0, "gen_tps": 5.0}
        samples = [raw(1000.0, 10.0, 0, 0, None, slots=[]), raw(1001.5, 11.5, 1000, 0, None, slots=[])]
        samples[0]["requests"], samples[1]["requests"] = [request, old], [request]
        replies = iter(json.dumps({"telemetry": s}) for s in samples)
        commands = []
        def fake_ssh(host, command, stdin=None, timeout=20):
            commands.append(command)
            return next(replies)
        with mock.patch.object(telemetry.fleet, "ssh", fake_ssh):
            t = telemetry.Telemetry(("strix1",), interval=1.5, window=600)
            t.poll_all()
            t.poll_all()
        self.assertEqual(commands, ["python3 - telemetry", "python3 - telemetry 990.000"])
        snap = t.snapshot()
        view = snap["hosts"]["strix1"]
        self.assertEqual(snap["schema"], telemetry.SCHEMA)
        self.assertTrue(view["online"])
        self.assertEqual(len(view["series"]), 2)
        self.assertEqual([r["task"] for r in view["requests"]], [1], "duplicate dropped, request older than the window pruned")
        self.assertEqual(view["requests"][0]["alias"], "m")
        self.assertEqual(view["servers"][0]["last_request"]["gen_tps"], 50.0)
        self.assertEqual(snap["models"]["strix1/m"]["mean_gen_tps"], 50.0)
        self.assertEqual(snap["interconnect"]["thunderbolt0"]["hosts"]["strix1"]["rx_mbps"], round(8000 / 1.5 / 1e6, 3))
        json.dumps(snap)

    def test_offline_host_stays_listed(self):
        def fail(*args, **kwargs):
            raise OSError("strix2: ssh: connect to host strix2 port 22: Connection refused")
        with mock.patch.object(telemetry.fleet, "ssh", fail):
            t = telemetry.Telemetry(("strix2",))
            t.poll_all()
        view = t.snapshot()["hosts"]["strix2"]
        self.assertFalse(view["online"])
        self.assertIn("Connection refused", view["error"])
        self.assertIn("offline", telemetry.meter_line("strix2", view))


BENCH_JSON = [{"build_commit": "2392423", "build_number": 12670, "cpu_info": "AMD RYZEN AI MAX+ 395", "gpu_info": "AMD Radeon 8060S",
               "backends": "Vulkan", "model_type": "x 12B Q4_K - Medium", "n_gpu_layers": 99, "n_prompt": 512, "n_gen": 0,
               "n_depth": 0, "avg_ts": 800.5, "stddev_ts": 3.2, "samples_ts": [797.0, 801.0, 803.5], "avg_ns": 1},
              {"build_commit": "2392423", "build_number": 12670, "n_prompt": 0, "n_gen": 128, "n_depth": 0,
               "avg_ts": 70.1, "stddev_ts": 0.4, "samples_ts": [70.0, 69.8, 70.5], "avg_ns": 2}]
INFO = {"build": {"dir": ".local/src/llama.cpp/build", "source_head": "239242322d", "tag": "b12670", "rocm": "10.2.0",
                  "rocm_path": ".local/opt/rocm-10.2.0", "cmake": {"GGML_HIP": "ON"}},
        "model": {"path": "~/models/extras/x.gguf", "file": "x.gguf", "size_bytes": 8 * GIB, "shards": 1,
                  "sha256_first_64mib": "ab" * 32, "hashed_bytes": 64 << 20}, "busy": []}
PARAMS = {"ngl": 99, "p": 512, "n": 128, "r": 3, "fa": None}


class CardTests(unittest.TestCase):
    def test_model_paths_are_validated(self):
        self.assertEqual(llamabench.check_model("~/models/extras/a b.gguf".replace(" ", "_")), "extras/a_b.gguf")
        for bad in ("../x.gguf", "extras/../../etc/passwd.gguf", "x.gguf; rm -rf ~", "/etc/x.gguf", "x.bin", "$(id).gguf"):
            with self.assertRaises(ValueError, msg=bad):
                llamabench.check_model(bad)

    def test_command_and_parse(self):
        card = llamabench.make_card("strix2", "rocm", "extras/x.gguf", PARAMS, INFO)
        self.assertEqual(card["command"]["argv"][:3], ["$HOME/.local/src/llama.cpp/build/bin/llama-bench", "-m", "$HOME/models/extras/x.gguf"])
        self.assertEqual(card["command"]["argv"][-2:], ["-o", "json"])
        self.assertTrue(card["command"]["shell"].startswith('ROCM_PATH="$HOME"/.local/opt/rocm-10.2.0 "$HOME"/.local/src/'))
        self.assertTrue(card["command"]["repro"].startswith("ssh strix2 "))
        self.assertTrue(llamabench.CARD_ID.match(card["card_id"]))
        rows = llamabench.parse_results(BENCH_JSON)
        self.assertEqual([(r["test"], r["avg_ts"], r["stddev_ts"], r["repetitions"]) for r in rows],
                         [("pp512", 800.5, 3.2, 3), ("tg128", 70.1, 0.4, 3)])

    def test_busy_host_is_refused_and_nothing_runs(self):
        busy = dict(INFO, busy=["llama-server-18083.service"])
        with mock.patch.object(llamabench, "gather", return_value=busy), \
                mock.patch.object(llamabench.fleet, "ssh_run", side_effect=AssertionError("must not run")):
            card = llamabench.run("strix2", "vulkan", "extras/x.gguf", PARAMS)
        self.assertEqual(card["status"], "refused")
        self.assertIn("llama-server-18083", card["error"])

    def test_run_records_results(self):
        done = mock.Mock(returncode=0, stdout=json.dumps(BENCH_JSON), stderr="ggml_vulkan: Found 1 Vulkan devices:\n")
        with mock.patch.object(llamabench, "gather", return_value=INFO), \
                mock.patch.object(llamabench.fleet, "ssh_run", return_value=done) as ssh_run:
            card = llamabench.run("strix2", "rocm", "extras/x.gguf", PARAMS)
        command = ssh_run.call_args[0][1]
        self.assertIn("exit 75", command, "the busy guard runs in the same shell as llama-bench")
        self.assertIn("exec timeout", command)
        self.assertEqual(card["status"], "ok")
        self.assertEqual(card["build"]["binary_commit"], "2392423")
        self.assertEqual(card["system"]["gpu_info"], "AMD Radeon 8060S")
        self.assertEqual(card["stderr_tail"], ["ggml_vulkan: Found 1 Vulkan devices:"])
        self.assertIn("pp512", llamabench.summary(card))


if __name__ == "__main__":
    unittest.main()
