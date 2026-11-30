"""thinking_info (probe_host.py): how a served model thinks, from its chat template and server flags.

probe_host.py runs its probe at import time, so the function is compiled on its own from the file's source.
"""
import ast
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_thinking_info():
    tree = ast.parse((ROOT / "probe_host.py").read_text())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "thinking_info")
    scope = {"json": json}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "probe_host.py", "exec"), scope)
    return scope["thinking_info"]


thinking_info = load_thinking_info()

GLM = ("{%- set effective_reasoning_effort = reasoning_effort if reasoning_effort is defined and reasoning_effort "
       "in ['low', 'high'] else 'max' -%}<think></think>")
QWEN = ("{%- if enable_thinking is undefined or enable_thinking is true %}"
        "{%- set resolved_reasoning_effort = reasoning_effort|default('xhigh') %}<think>")


class ThinkingInfoTests(unittest.TestCase):
    def test_glm_template_default_is_max_with_budget(self):
        info = thinking_info(GLM, ["llama-server", "--reasoning-budget", "4096", "-c", "131072"])
        self.assertEqual((info["on"], info["effort"], info["effort_source"], info["budget"]),
                         (True, "max", "template default", 4096))

    def test_server_flag_overrides_template_default(self):
        info = thinking_info(GLM, ["--chat-template-kwargs", '{"reasoning_effort":"low"}'])
        self.assertEqual((info["effort"], info["effort_source"]), ("low", "server flag"))

    def test_qwen_default_filter(self):
        info = thinking_info(QWEN, [])
        self.assertEqual((info["effort"], info["budget"]), ("xhigh", None))

    def test_thinking_off(self):
        self.assertFalse(thinking_info(QWEN, ["--chat-template-kwargs", '{"enable_thinking": false}'])["on"])
        self.assertFalse(thinking_info(GLM, ["--reasoning-budget", "0"])["on"])

    def test_no_reasoning_block_and_unknown(self):
        self.assertEqual(thinking_info("{{ messages }}", []), {"capable": False, "on": False})
        self.assertIsNone(thinking_info(None, []))
        self.assertIsNone(thinking_info("", ["--reasoning-budget", "10"]))

    def test_bad_flag_values_are_ignored(self):
        info = thinking_info(GLM, ["--chat-template-kwargs", "{not json", "--reasoning-budget", "lots"])
        self.assertEqual((info["on"], info["effort"], info["budget"]), (True, "max", None))


if __name__ == "__main__":
    unittest.main()
