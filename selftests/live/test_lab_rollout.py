#!/usr/bin/env python3
"""lab_rollout: a router is installed only after every box answers every peer command it calls."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import lab_rollout as lr  # noqa: E402

NEW_ROUTER = '''
PEER = "sh ~/.local/share/lab-router/lab_router_peer.sh"
probe = run_on(host, f"{PEER} probe")
state = run_on(host, f"{PEER} state")
args = ["sh", str(Path.home() / ".local/share/lab-router/lab_router_peer.sh"), "claim"]
args = ssh_base() + [host, PEER + " claim"]
'''
OLD_PEER = '''case "$what" in
  probe)
    exec python3 x ;;
  state)
    echo LOCK ;;
  *)
    exit 2 ;;
esac'''
NEW_PEER = OLD_PEER.replace("  state)", "  claim)\n    echo LOCKED ;;\n  state)")


class RolloutTest(unittest.TestCase):
    def test_verbs_from_source(self):
        self.assertEqual(lr.router_verbs(NEW_ROUTER), ["claim", "probe", "state"])
        self.assertEqual(lr.router_verbs((ROOT / "lab_router.py").read_text()), ["probe", "state"])
        self.assertEqual(lr.peer_verbs(NEW_PEER), ["claim", "probe", "state"])

    def test_a_router_ahead_of_its_peer_is_refused(self):
        self.assertEqual(lr.missing_verbs(NEW_ROUTER, OLD_PEER), ["claim"])
        self.assertEqual(lr.missing_verbs(NEW_ROUTER, NEW_PEER), [])

    def test_the_other_sessions_work_in_progress(self):
        """Read-only: runner-fixes' uncommitted router calls claim; the committed peer cannot answer it."""
        wip = ROOT.parent / "aibenchmarksuite-fixes"
        router, peer = wip / "lab_router.py", wip / "lab_router_peer.sh"
        if not (router.exists() and "claim" in router.read_text()):
            self.skipTest("no work-in-progress router with claim to check")
        self.assertIn("claim", lr.router_verbs(router.read_text()))
        self.assertEqual(lr.missing_verbs(router.read_text(), (ROOT / "lab_router_peer.sh").read_text()), ["claim"])
        self.assertEqual(lr.missing_verbs(router.read_text(), peer.read_text()), [])

    def test_replies(self):
        self.assertTrue(lr.check_reply("probe", 'x\n{"servers": []}'))
        self.assertFalse(lr.check_reply("probe", "lab-router-peer: only 'probe' and 'state' are allowed"))
        self.assertTrue(lr.check_reply("state", "LOCK \nBENCH \n"))
        self.assertTrue(lr.check_reply("claim", "BUSY\n"))      # a benchmark holds it: the command still works
        self.assertFalse(lr.check_reply("claim", "lab-router-peer: only 'probe' and 'state' are allowed"))

    def test_each_router_is_checked_over_its_own_path(self):
        self.assertEqual(lr.verify_cmd("strix2", "strix2", "claim"),
                         "sh ~/.local/share/lab-router/lab_router_peer.sh claim </dev/null")
        remote = lr.verify_cmd("strix1", "strix2", "claim")
        self.assertIn("lab-router_ed25519", remote)   # strix1's router uses its restricted key
        self.assertIn('strix2 "sh ~/.local/share/lab-router/lab_router_peer.sh claim"', remote)

    def test_verify_collects_failures(self):
        replies = {"probe": '{"a": 1}', "state": "LOCK x", "claim": "lab-router-peer: only 'probe' and 'state' are allowed"}
        res = lr.verify(lambda m, cmd: replies[cmd.split()[-3].strip('"\\\\')] if False else
                        next(v for k, v in replies.items() if f" {k}" in cmd), ["mac"], ["probe", "state", "claim"], log=lambda *_: None)
        self.assertEqual([(r[1], r[2]) for r in res if not r[3]], [("strix1", "claim"), ("strix2", "claim")])


if __name__ == "__main__":
    unittest.main()
