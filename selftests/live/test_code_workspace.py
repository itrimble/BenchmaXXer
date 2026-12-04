#!/usr/bin/env python3
"""Code workspace: editor file rules, agent payload validation, and the page/worker wiring. No SSH, no model call."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bench  # noqa: E402


class CodeFileTests(unittest.TestCase):
    def test_accepts_a_python_file_name(self):
        name, code = bench.code_file({"path": "tokrate.py", "code": "print(1)\n"})
        self.assertEqual(name, "tokrate.py")
        self.assertEqual(code, "print(1)\n")

    def test_defaults_to_main(self):
        self.assertEqual(bench.code_file({"code": "print(1)\n"})[0], "main.py")

    def test_rejects_a_path(self):
        with self.assertRaises(ValueError):
            bench.code_file({"path": "../x.py", "code": "print(1)\n"})

    def test_rejects_another_extension(self):
        with self.assertRaises(ValueError):
            bench.code_file({"path": "notes.rst", "code": "hello\n"})

    def test_agent_accepts_vibe_coder_types(self):
        for name in ("index.html", "style.css", "app.js", "App.tsx", "data.json", "README.md", "icon.svg"):
            self.assertEqual(bench.code_file({"path": name, "code": ""}, allow_empty=True)[0], name)

    def test_run_stays_python(self):
        with self.assertRaises(ValueError):
            bench.code_file({"path": "index.html", "code": "<h1>hi</h1>"})

    def test_extract_code_language(self):
        code, lang, truncated = bench.extract_code("```html\n<h1>hi</h1>\n```")
        self.assertEqual(lang, "html")
        self.assertEqual(code, "<h1>hi</h1>\n")
        self.assertFalse(truncated)

    def test_extract_code_infers_an_unlabelled_html_fence(self):
        code, lang, _ = bench.extract_code("```\n<!doctype html>\n<html><body><div>hi</div></body></html>\n```")
        self.assertEqual(lang, "html")

    def test_infers_languages(self):
        self.assertEqual(bench.infer_language("<!doctype html>\n<html></html>"), "html")
        self.assertEqual(bench.infer_language(".top { color: red; }"), "css")
        self.assertEqual(bench.infer_language("print('hi')"), "python")
        self.assertEqual(bench.infer_language("const x = 1;"), "javascript")

    def test_extract_code_reports_an_unclosed_fence(self):
        code, lang, truncated = bench.extract_code("```html\n<h1>hi</h1>\n")
        self.assertEqual(lang, "html")
        self.assertEqual(code, "<h1>hi</h1>\n")
        self.assertTrue(truncated)

    def test_language_mapping(self):
        self.assertEqual(bench.code_language("index.html")[0], "html")
        self.assertEqual(bench.code_language("app.js")[0], "javascript")
        self.assertEqual(bench.code_language("main.py")[0], "python")

    def test_rejects_an_empty_editor(self):
        with self.assertRaises(ValueError):
            bench.code_file({"path": "tokrate.py", "code": "  \n"})

    def test_agent_files_may_start_empty(self):
        self.assertEqual(bench.code_file({"path": "main.py", "code": ""}, allow_empty=True), ("main.py", ""))

    def test_rejects_more_than_64_kib(self):
        with self.assertRaises(ValueError):
            bench.code_file({"path": "tokrate.py", "code": "#" * 65537})


class AgentPayloadTests(unittest.TestCase):
    def test_rejects_an_empty_prompt(self):
        with self.assertRaises(ValueError):
            bench.code_agent([], {"path": "tokrate.py", "code": "print(1)\n", "prompt": " ", "model": "glm-flash-fast"})

    def test_rejects_a_model_path(self):
        with self.assertRaises(ValueError):
            bench.code_agent([], {"path": "tokrate.py", "code": "print(1)\n", "prompt": "change it", "model": "../glm"})

    def test_rejects_a_long_prompt(self):
        with self.assertRaises(ValueError):
            bench.code_agent([], {"path": "tokrate.py", "code": "print(1)\n", "prompt": "x" * 4001, "model": "glm-flash-fast"})

    def test_rejects_an_unknown_agent(self):
        with self.assertRaises(ValueError):
            bench.code_agent([], {"path": "tokrate.py", "code": "print(1)\n", "prompt": "change it",
                              "model": "glm-flash-fast", "agent": "wat"})

    def test_agent_options(self):
        self.assertEqual(bench.CODE_AGENTS, ("local", "claude", "grok", "deepseek", "minimax"))


class CodePageTests(unittest.TestCase):
    def test_page_loads_the_script(self):
        self.assertIn('/assets/code-workspace.js', (ROOT / "index.html").read_text())

    def test_worker_precaches_the_script(self):
        self.assertIn('"/assets/code-workspace.js"', (ROOT / "assets" / "sw.js").read_text())

    def test_stream_route_exists(self):
        self.assertIn('/code/agent/stream', (ROOT / "bench.py").read_text())

    def test_opencode_and_grok_model_pickers_are_wired(self):
        terminal = (ROOT / "regular_terminal.py").read_text()
        self.assertIn("exec opencode-lab mini", terminal)
        self.assertIn("grok_models(host).get(model)", terminal)
        self.assertIn("exec grok-lab", terminal)
        cli = (ROOT / "assets" / "command-lines.js").read_text()
        self.assertIn("fillModelMenu", cli)
        self.assertIn('request("/lab/models")', cli)

    def test_minimax_and_deepseek_terminals_are_wired(self):
        terminal = (ROOT / "regular_terminal.py").read_text()
        self.assertIn('"deepseek": "exec dsh dsh-tui"', terminal)
        self.assertIn('"minimax": "exec mise exec -- mcode"', terminal)
        self.assertNotIn('if host == "mac"', terminal)
        self.assertFalse((ROOT / "scripts" / "minimax-repl.py").exists())
        self.assertIn('"minimax"', (ROOT / "bench.py").read_text())

    def test_markdown_uses_the_bundled_renderer(self):
        script = (ROOT / "assets" / "code-workspace.js").read_text()
        self.assertIn("window.markdownit", script)
        self.assertIn('/assets/file-viewer.js', (ROOT / "index.html").read_text())

    def test_page_has_both_code_views(self):
        html = (ROOT / "index.html").read_text()
        for token in ('id="cmode-write"', 'id="cmode-terminal"', 'id="code-buffer"', 'id="code-send"', 'id="code-run"',
                      'id="code-agent-select"', 'value="claude"', 'value="grok"', 'value="deepseek"', 'value="minimax"',
                      'id="code-filename"', 'id="code-file-menu"', 'id="code-preview-toggle"', 'id="code-preview"',
                      'id="code-model-select"', 'id="cl-keys"'):
            self.assertIn(token, html)


if __name__ == "__main__":
    unittest.main()
