"""StrixFold as a lab model and runner target: detection, lock rule, load refusal, OpenCode output limit. No SSH."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import fleet  # noqa: E402
import strixfold  # noqa: E402
from runner.harnesses import opencode  # noqa: E402

SF = {"preset": "strixfold-deepseek-v4.1-flash", "recipe_engine": "StrixFold", "state": "stopped", "port": None}
SF_ENGINE = {"name": "StrixFold", "backend": "HIP"}


class AttachTests(unittest.TestCase):
    def test_rank0_on_port_marks_the_preset_running(self):
        models = [dict(SF)]
        strixfold.attach(models, [{"port": 18100, "engine": SF_ENGINE, "ctx": 63470}])
        self.assertEqual((models[0]["state"], models[0]["port"], models[0]["running_ctx"]), ("running", 18100, 63470))

    def test_rank1_worker_without_port_does_not(self):
        models = [dict(SF)]
        strixfold.attach(models, [{"port": None, "engine": SF_ENGINE}])
        self.assertEqual(models[0]["state"], "stopped")


class LockTests(unittest.TestCase):
    def test_owner_parsing(self):
        self.assertEqual(strixfold.owner_of("FREE\n"), "FREE")
        self.assertEqual(strixfold.owner_of(json.dumps({"owner": "strixfold", "pid": 1})), "strixfold")
        self.assertEqual(strixfold.owner_of(json.dumps({"owner": "runner"})), "runner")
        self.assertEqual(strixfold.owner_of("garbage"), "unknown")

    def test_both_boxes_must_be_strixfolds(self):
        self.assertTrue(strixfold.locks_ok({"strix1": "strixfold", "strix2": "strixfold"}))
        for owners in ({"strix1": "strixfold", "strix2": "FREE"}, {"strix1": "runner", "strix2": "strixfold"}, {}):
            with self.subTest(owners=owners), self.assertRaises(RuntimeError):
                strixfold.locks_ok(owners)

    def test_peek_owners_asks_both_hosts(self):
        asked = []
        owners = strixfold.peek_owners(lambda h, sc: asked.append(h) or json.dumps({"owner": "strixfold"}))
        self.assertEqual(sorted(asked), ["strix1", "strix2"])
        self.assertEqual(set(owners.values()), {"strixfold"})


class LoadTests(unittest.TestCase):
    def test_refuses_while_anything_else_is_loaded(self):
        statuses = [{"host": "strix2", "models": [{"preset": "halogen-qwen3.8-flash-next", "state": "running"}],
                     "extra_servers": [{"engine": {"name": "Halogen"}}]},
                    {"host": "strix1", "models": [dict(SF)], "extra_servers": []}]
        with mock.patch.object(strixfold, "_agent_ssh") as ssh, self.assertRaises(ValueError) as err:
            strixfold.load(statuses)
        ssh.assert_not_called()
        self.assertIn("halogen", str(err.exception).lower())

    def test_runs_up_on_node1_with_agent_forwarding_when_free(self):
        statuses = [{"host": "strix1", "models": [dict(SF)], "extra_servers": []},
                    {"host": "strix2", "models": [dict(SF)], "extra_servers": []}]
        with mock.patch.object(strixfold.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=0, stdout="ok", stderr="")
            strixfold.load(statuses)
        argv = run.call_args[0][0]
        self.assertEqual(argv[:2], ["ssh", "-A"])
        self.assertIn("ControlPath=none", argv)
        self.assertEqual(argv[-2], "strix1")
        self.assertTrue(argv[-1].endswith('exec bash "$s" up'))


class OpenCodeLimitTests(unittest.TestCase):
    def test_strixfold_gets_a_smaller_output_limit(self):
        self.assertEqual(opencode.output_limit({"preset": "x", "engine": SF_ENGINE}), strixfold.OUTPUT_LIMIT)
        self.assertEqual(opencode.output_limit({"preset": "glm-flash-fast", "engine": {"name": "llama.cpp"}}), 32768)
        self.assertEqual(opencode.output_limit(None), 32768)


class PortTests(unittest.TestCase):
    def test_runner_and_chat_accept_rank0s_port(self):
        self.assertEqual(fleet.check_port(strixfold.PORT), 18100)
        with self.assertRaises(ValueError):
            fleet.check_port(18101)

    def test_single_host_unload_refuses_strixfold(self):
        with mock.patch.object(fleet, "ssh") as ssh, self.assertRaises(ValueError):
            fleet.unload("strix2", strixfold.PORT)
        ssh.assert_not_called()


if __name__ == "__main__":
    unittest.main()
