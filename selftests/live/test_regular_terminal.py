import base64
import os
import subprocess
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import regular_terminal


class TerminalTests(unittest.TestCase):
    def test_program_is_allowlisted_before_session_creation(self):
        terminals = regular_terminal.Terminals(["strix1"])
        with patch.object(regular_terminal, "Session") as session:
            with self.assertRaises(ValueError):
                terminals.dispatch("open", {"host": "strix1", "cols": 80, "rows": 24, "program": "opencode; id"})
            session.assert_not_called()
            terminals.dispatch("open", {"host": "strix1", "cols": 80, "rows": 24, "program": "opencode"})
            session.assert_called_once_with("strix1", 80, 24, "opencode", None)

    def test_grok_inherits_agent_keys(self):
        source = Path(regular_terminal.__file__).read_text()
        self.assertIn('.config/agent-keys/', source)
        self.assertIn("keys_env + \"exec grok\"", source)

    def test_model_is_passed_only_to_model_harnesses(self):
        terminals = regular_terminal.Terminals(["strix1"])
        with patch.object(regular_terminal, "Session") as session:
            terminals.dispatch("open", {"host": "strix1", "cols": 80, "rows": 24,
                                        "program": "opencode", "model": "mellum"})
            session.assert_called_once_with("strix1", 80, 24, "opencode", "mellum")
            with self.assertRaises(ValueError):
                terminals.dispatch("open", {"host": "strix1", "cols": 80, "rows": 24,
                                            "program": "minimax", "model": "mellum"})

    def test_host_validation_precedes_process_launch(self):
        terminals = regular_terminal.Terminals(["strix1"])
        with patch.object(regular_terminal, "Session") as session:
            for host in ("other", "strix1;id", None):
                with self.assertRaises(ValueError):
                    terminals.dispatch("open", {"host": host, "cols": 80, "rows": 24})
            session.assert_not_called()

    def test_unknown_token_and_invalid_preview_are_rejected(self):
        terminals = regular_terminal.Terminals(["strix1"])
        with self.assertRaises(ValueError):
            terminals.dispatch("input", {"session": "unknown", "data": "hi"})
        with self.assertRaises(ValueError):
            terminals.dispatch("preview", {"host": "strix1", "path": "bad\x00path"})

    def test_real_pty_input_output_and_resize(self):
        real_popen = subprocess.Popen

        def local_shell(_args, **kwargs):
            return real_popen(["/bin/sh", "-i"], **kwargs)

        with patch.object(regular_terminal.subprocess, "Popen", side_effect=local_shell):
            session = regular_terminal.Session("unused", 80, 24)
        try:
            session.resize(120, 30)
            session.write("printf 'pty-check-ok\\n'; stty size\n")
            deadline = time.monotonic() + 5
            output = b""
            cursor = 0
            while time.monotonic() < deadline:
                result = session.poll(cursor)
                output += base64.b64decode(result["data"])
                cursor = result["cursor"]
                if b"pty-check-ok\r\n" in output and b"30 120" in output:
                    break
                time.sleep(.03)
            self.assertIn(b"pty-check-ok\r\n", output)
            self.assertIn(b"30 120", output)
            with self.assertRaises(ValueError):
                session.write("x" * (regular_terminal.MAX_INPUT + 1))
            with self.assertRaises(ValueError):
                session.resize(0, 24)
        finally:
            if session.process.poll() is None:
                try:
                    session.write("exit\n")
                except OSError:
                    pass
            session.process.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
