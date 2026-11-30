#!/usr/bin/env python3
"""lab_cli_configs: each CLI gets a `lab` provider pointed at the router, nothing else in its config changes, and a
second run changes nothing."""
import json
import sys
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import lab_cli_configs as c  # noqa: E402

ROUTER = "http://127.0.0.1:18150/v1"


class ConfigsTest(unittest.TestCase):
    def idempotent(self, fn, text):
        once = fn(text, "strix2")
        self.assertEqual(fn(once, "strix2"), once)
        return once

    def test_opencode_keeps_other_providers(self):
        before = json.dumps({"model": "deepseek/deepseek-v4-pro", "providers": {"strata": {"x": 1}}, "mcp": {"a": 2}})
        after = json.loads(self.idempotent(c.opencode, before))
        self.assertEqual(after["model"], "deepseek/deepseek-v4-pro")   # the default model is not changed
        self.assertEqual(after["providers"]["strata"], {"x": 1})
        self.assertEqual(after["mcp"], {"a": 2})
        lab = after["providers"]["lab"]
        self.assertEqual(lab["settings"]["baseURL"], ROUTER)
        self.assertTrue(all(m["capabilities"]["tools"] for m in lab["models"].values()))
        self.assertEqual(lab["models"]["dsv41"]["limit"]["output"], 24576)

    def test_json_that_does_not_parse_is_left_alone(self):
        for fn in (c.opencode, c.pi, c.qwen):
            with self.assertRaises(ValueError):
                fn('{"a": 1, // comment\n}', "mac")

    def test_codex_profile_speaks_responses(self):
        prof = tomllib.loads(c.codex("", "mac"))
        self.assertEqual(prof["model_provider"], "lab")
        self.assertEqual(prof["model_providers"]["lab"]["wire_api"], "responses")
        self.assertEqual(prof["model_providers"]["lab"]["base_url"], ROUTER)

    def test_grok_appends_tables_and_stays_valid(self):
        before = '[cli]\nx = 1\n\n[model.deepseek-flash]\nmodel = "deepseek-flash"\n'
        after = self.idempotent(c.grok, before)
        self.assertTrue(after.startswith(before))
        cfg = tomllib.loads(after)
        self.assertEqual(cfg["model"]["deepseek-flash"]["model"], "deepseek-flash")
        self.assertEqual(cfg["model"]["lab-halogen"]["api_backend"], "chat_completions")
        self.assertEqual(cfg["model"]["lab-halogen"]["model"], "halogen-qwen3.8-flash-next")
        self.assertEqual(len([k for k in cfg["model"] if k.startswith("lab-")]), len(c.MODELS))
        with self.assertRaises(ValueError):
            c.grok("[cli\n", "mac")

    def test_hermes_block_and_refusal(self):
        before = "mcp_servers:\n  cua:\n    command: x\n_config_version: 54\n"
        after = self.idempotent(c.hermes, before)
        self.assertTrue(after.startswith(before))
        self.assertIn("    api: http://127.0.0.1:18150/v1\n    transport: chat_completions\n", after)
        self.assertIn("model:\n  provider: custom\n  base_url: http://127.0.0.1:18150/v1\n", after)
        self.assertNotIn("\nmodel:", c.hermes("model:\n  default: mine\n", "mac").split("lab provider")[1])  # keeps Ian's model
        with self.assertRaises(ValueError):
            c.hermes("providers:\n  mine:\n    api: x\n", "mac")

    def test_pi_qwen(self):
        pi = json.loads(self.idempotent(c.pi, ""))
        self.assertEqual(pi["providers"]["lab"]["api"], "openai-completions")
        qw = json.loads(self.idempotent(c.qwen, json.dumps({"model": {"name": "x"}, "env": {"A": "1"}})))
        self.assertEqual(qw["model"], {"name": "x"})
        self.assertEqual(qw["env"], {"A": "1", "LAB_API_KEY": "lab"})
        self.assertEqual(qw["providerProtocol"]["lab"], "openai")


class LabSessionTest(unittest.TestCase):
    BASE = '[mcp_servers.stripe]\nurl = "https://x"\n\n[mcp_servers.fetch]\ncommand = "uvx"\n'

    def test_codex_profile_is_quiet_and_switches_off_defined_account_servers(self):
        prof = tomllib.loads(c.codex("", "mac", self.BASE))
        self.assertEqual(prof["mcp_servers"], {"stripe": {"enabled": False}})   # robinhood is not in the base: no entry
        self.assertFalse(prof["analytics"]["enabled"])
        self.assertFalse(prof["check_for_update_on_startup"])
        self.assertEqual(prof["otel"]["metrics_exporter"], "none")
        self.assertFalse(prof["features"]["apps"])   # app connectors: oversized prompt and account actions
        self.assertFalse(prof["features"]["plugins"])

    def test_launchers_put_the_prompt_where_it_is_not_swallowed(self):
        qwen = next(l for l in c.WRAPPERS["qwen-lab"][1].splitlines() if l.startswith("exec qwen"))
        self.assertLess(qwen.index('"$@"'), qwen.index("$off"))
        self.assertIn("DISABLE_TELEMETRY=1", c.WRAPPERS["grok-lab"][1])
        for name, (_cli, text) in c.WRAPPERS.items():   # every launcher that can meet an MCP server asks the helper first
            if name != "pi-lab":
                self.assertIn("lab-account-mcp", text, name)
                self.assertIn("not starting", text, name)
        self.assertTrue(all(text.startswith("#!/bin/sh") and "scripts/lab-agents.py" in text for _, text in c.WRAPPERS.values()))

    def test_box_telemetry_settings(self):
        q = json.loads(c.qwen_quiet(json.dumps({"privacy": {"usageStatisticsEnabled": True}}), "strix1"))
        self.assertTrue(q["privacy"]["usageStatisticsEnabled"])   # Ian's own value is kept
        self.assertFalse(q["telemetry"]["enabled"])
        g = tomllib.loads(c.grok_quiet('[cli]\nx = 1\n', "strix1"))
        self.assertFalse(g["features"]["telemetry"]) and self.assertFalse(g["telemetry"]["mixpanel_enabled"])
        with self.assertRaises(ValueError):
            c.grok_quiet("[features]\nvoice = true\n", "strix1")
        once = c.codex_quiet('model = "x"\n', "strix1")
        self.assertEqual(c.codex_quiet(once, "strix1"), once)
        self.assertFalse(tomllib.loads(once)["analytics"]["enabled"])
        both = c.hermes_quiet(c.hermes("mcp_servers: {}\n", "strix1"), "strix1")
        self.assertIn("updates:\n  check: false", both)
        self.assertIn("providers:\n  lab:", both)   # the two marked blocks live side by side


class AccountHelperTest(unittest.TestCase):
    def run_helper(self, files, *args, cwd_rel="", opencode_sources=None):
        import subprocess, tempfile
        with tempfile.TemporaryDirectory() as home:
            for rel, text in files.items():
                p = Path(home) / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)
            helper = Path(home) / "lab-account-mcp"
            helper.write_text(c.HELPER)
            cwd = Path(home) / cwd_rel
            cwd.mkdir(parents=True, exist_ok=True)
            env = {"HOME": home, "PATH": "/usr/bin:/bin"}
            if opencode_sources is not None:   # a stand-in `opencode debug config`
                fake = Path(home) / "bin" / "opencode"
                fake.parent.mkdir()
                fake.write_text("#!/bin/sh\ncat <<'EOF'\n" + json.dumps(opencode_sources) + "\nEOF\n")
                fake.chmod(0o755)
                env["PATH"] = f"{fake.parent}:/usr/bin:/bin"
            r = subprocess.run([sys.executable, str(helper), *args], capture_output=True, text=True, env=env, cwd=cwd)
            return r.returncode, r.stdout.split()

    def test_keywords_not_exact_names(self):
        codex = '[mcp_servers.stripe-live]\nurl = "x"\n[mcp_servers.fetch]\ncommand = "uvx"\n[mcp_servers.Namecheap_DNS]\ncommand = "x"\n'
        self.assertEqual(self.run_helper({".codex/config.toml": codex}, "codex"), (0, ["stripe-live", "Namecheap_DNS"]))
        claude = json.dumps({"mcpServers": {"robinhood": {}, "github": {}},
                             "projects": {"/x": {"mcpServers": {"coinbase-pro": {}}}}})
        rc, out = self.run_helper({".claude.json": claude, "work/app/.mcp.json": json.dumps({"mcpServers": {"plaid": {}}})},
                                  "claude", "--claude-settings", cwd_rel="work/app")
        deny = json.loads(out[0])["permissions"]["deny"]
        for n in ("robinhood", "coinbase-pro", "plaid", "stripe", "namecheap", "cloudflare"):   # found, plus the fixed names
            self.assertIn(f"mcp__{n}", deny)
        self.assertNotIn("mcp__github", deny)
        self.assertEqual(self.run_helper({}, "grok"), (0, list(c.ACCOUNT_MCP)))   # fixed names even with no config
        self.assertEqual(self.run_helper({}, "codex"), (0, []))                  # codex: only names it defines

    def test_enabled_filter_per_cli(self):
        sources = [{"type": "document", "path": "g", "info": {"mcp": {"servers": {"namecheap": {"disabled": True},
                                                                                   "stripe": {"enabled": True}}}}},
                   {"type": "directory", "path": "d", "info": {}},
                   {"type": "document", "path": "p", "info": {"mcp": {"servers": {"godaddy": {"command": ["x"]}}}}}]
        self.assertEqual(self.run_helper({}, "opencode", "--enabled", opencode_sources=sources), (0, ["stripe", "godaddy"]))
        # ask the way the helper runs: its own process, with a throwaway HOME (which hides user site-packages)
        import subprocess, tempfile
        with tempfile.TemporaryDirectory() as h:
            yaml = subprocess.run([sys.executable, "-c", "import yaml"], env={"HOME": h, "PATH": "/usr/bin:/bin"},
                                  capture_output=True).returncode == 0
        hermes = ("mcp_servers:\n  cloudflare:\n    command: x\n    enabled: false\n  paypal-mcp:\n    command: y\n"
                  "    env:\n      enabled: false\nmodel:\n  default: x\n")
        if yaml:   # an enabled: false nested deeper (under env) does not switch the server off
            self.assertEqual(self.run_helper({".hermes/config.yaml": hermes}, "hermes", "--enabled"), (0, ["paypal-mcp"]))
            self.assertEqual(self.run_helper({".hermes/config.yaml": hermes}, "hermes"), (0, ["cloudflare", "paypal-mcp"]))
        else:      # no YAML parser here: the helper refuses rather than guessing
            self.assertEqual(self.run_helper({".hermes/config.yaml": hermes}, "hermes")[0], 2)
        # a higher layer that switches a server back on wins over a lower layer that switched it off
        lower = '[mcp_servers.coinbase]\nurl = "x"\nenabled = false\n'
        higher = '[mcp_servers.coinbase]\nenabled = true\n'
        self.assertEqual(self.run_helper({".codex/config.toml": lower, "p/.codex/config.toml": higher}, "codex", "--enabled",
                                         cwd_rel="p"), (0, ["coinbase"]))
        self.assertEqual(self.run_helper({".codex/config.toml": lower}, "codex", "--enabled"), (0, []))
        # the nearest project file has the last word
        self.assertEqual(self.run_helper({".codex/config.toml": '[mcp_servers.coinbase]\nurl = "x"\n',
                                          "a/.codex/config.toml": higher.replace("true", "false"),
                                          "a/b/.codex/config.toml": higher}, "codex", "--enabled", cwd_rel="a/b"),
                         (0, ["coinbase"]))

    def test_opencode_source_types(self):
        odd = [{"type": "remote-org", "path": "x", "info": {"mcp": {"servers": {"coinbase": {}}}}}]
        self.assertEqual(self.run_helper({}, "opencode", "--enabled", opencode_sources=odd), (0, ["coinbase"]))
        self.assertEqual(self.run_helper({}, "opencode", opencode_sources=[{"type": "document", "info": "?"}])[0], 2)
        self.assertEqual(self.run_helper({}, "opencode", opencode_sources=["not a mapping"])[0], 2)

    def test_opencode_without_opencode_stops(self):
        # the helper learns what opencode loads from opencode itself; without it, the launcher must not start
        self.assertEqual(self.run_helper({}, "opencode")[0], 2)

    def test_lab_allowlist(self):
        codex = ('[mcp_servers.fetch]\ncommand = "uvx"\n[mcp_servers.cua]\ncommand = "cua"\n'
                 '[mcp_servers.cua-driver]\ncommand = "x"\n[mcp_servers.shared-brain]\ncommand = "ssh"\n'
                 '[mcp_servers.stripe]\nurl = "x"\n')
        rc, out = self.run_helper({".codex/config.toml": codex}, "codex", "--lab-disable")
        self.assertEqual((rc, sorted(out)), (0, ["cua", "cua-driver", "stripe"]))
        self.assertIn("mcp_servers.$n.enabled=false", c.WRAPPERS["codex-lab"][1])
        self.assertIn("--lab-disable", c.WRAPPERS["codex-lab"][1])

    def test_fails_closed(self):
        self.assertEqual(self.run_helper({".codex/config.toml": "[mcp_servers\n"}, "codex")[0], 2)
        self.assertEqual(self.run_helper({".qwen/settings.json": "{not json"}, "qwen")[0], 2)
        self.assertEqual(self.run_helper({"p/.grok/config.toml": "[mcp_servers"}, "grok", cwd_rel="p")[0], 2)  # project file too
        odd = '[mcp_servers."stripe live"]\nurl = "x"\n'
        self.assertEqual(self.run_helper({".codex/config.toml": odd}, "codex")[0], 2)


class PruneTest(unittest.TestCase):
    TOML = ('model = "x"\n\n[mcp_servers.fetch]\ncommand = "uvx"\n\n[mcp_servers.fetch.env]\nA = "1"\n\n'
            '[mcp_servers.applescript]\ncommand = "npx"\nargs = ["-y", "applescript-mcp"]\n\n[mcp_servers.applescript.env]\nB = "2"\n\n'
            '[mcp_servers."node_repl"]\ncommand = "/Applications/x"\n\n[tui]\ntheme = "dark"\n')

    def test_toml_removes_only_named_servers(self):
        new, removed = c.prune_toml(self.TOML, "mcp_servers", c.MAC_ONLY_MCP)
        self.assertEqual(removed, ["applescript", "node_repl"])
        cfg = tomllib.loads(new)
        self.assertEqual(sorted(cfg["mcp_servers"]), ["fetch"])
        self.assertEqual(cfg["mcp_servers"]["fetch"]["env"], {"A": "1"})
        self.assertEqual(cfg["tui"], {"theme": "dark"})
        self.assertEqual(cfg["model"], "x")
        self.assertEqual(c.prune_toml(new, "mcp_servers", c.MAC_ONLY_MCP), (new, []))

    def test_json(self):
        text = json.dumps({"mcp": {"servers": {"xcodebuildmcp": {}, "context7": {"a": 1}}}, "model": "m"})
        new, removed = c.prune_json(text, "mcp.servers", c.MAC_ONLY_MCP)
        self.assertEqual(removed, ["xcodebuildmcp"])
        self.assertEqual(json.loads(new), {"mcp": {"servers": {"context7": {"a": 1}}}, "model": "m"})
        self.assertEqual(c.prune_json(new, "mcp.servers", c.MAC_ONLY_MCP), (new, []))


if __name__ == "__main__":
    unittest.main()
