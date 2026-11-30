"""The prompt tuner rewrites a typed prompt. It does not touch a host.

    python3 -m unittest discover -s selftests/prompt_tuner -v
"""
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import prompt_tuner as tuner


FIXTURE = ROOT / "selftests" / "prompt_tuner" / "presets.tsv"
MISSING = Path("/no/such/presets.tsv")

SAMPLE = """
============================================================
0. HARDWARE, STORAGE, AND TOOLCHAIN
============================================================
Measure the link with iperf3. Use 2.5 GbE. LLM server: 40 GB weights.
Bind the server on 0.0.0.0 if needed. sudo is fine.
prefer compressed textures

============================================================
1. THE TASK
============================================================
Write a playable pinball table as one index.html file.
"""

SPEC = """
============================================================
0. HARDWARE, STORAGE, AND TOOLCHAIN (ground truth, design to it)
============================================================
- GPU: integrated. There is NO discrete GPU and no
  separate VRAM.
- Network: Use 2.5 GbE or better. Measure the
  real throughput first with iperf3 and design transfers around it.
- LLM server on BOX-A: up to 40 GB weights + KV cache.
prefer compressed textures.

============================================================
10. PERFORMANCE BUDGETS (hard numbers)
============================================================
Frame budget at 60 FPS = 16.6 ms total.

============================================================
16. FAILURE RECOVERY AND RESOURCE SAFETY
============================================================
Before any long job, check free disk.
"""


class TuneTests(unittest.TestCase):
    def test_sandbox_edits_bad_hardware_lines_and_keeps_the_task(self):
        result = tuner.tune(SAMPLE, engine="llama.cpp", harness="sandbox", model="flash-next", presets_path=MISSING)
        self.assertNotIn("iperf3", result.prompt)
        self.assertNotIn("2.5 GbE", result.prompt)
        self.assertNotIn("40 GB", result.prompt)
        self.assertNotIn("0.0.0.0", result.prompt)
        self.assertIn("no GPU", result.prompt)
        self.assertNotIn("120 GiB", result.prompt)
        self.assertIn("prefer compressed textures", result.prompt)
        self.assertIn("Write a playable pinball", result.prompt)
        self.assertTrue(any("bandwidth" in warning for warning in result.warnings))
        self.assertTrue(any("0.0.0.0" in warning for warning in result.warnings))
        self.assertTrue(any("40 GB" in warning for warning in result.warnings))

    def test_spec_keeps_later_sections_and_a_correct_gpu_line(self):
        result = tuner.tune(SPEC, engine="llama.cpp", harness="coding-cli", presets_path=MISSING)
        self.assertNotIn("iperf3", result.prompt)
        self.assertNotIn("ground truth", result.prompt)
        self.assertNotIn("40 GB", result.prompt)
        self.assertIn("NO discrete GPU", result.prompt)
        self.assertIn("prefer compressed textures", result.prompt)
        self.assertIn("Frame budget at 60 FPS", result.prompt)
        self.assertIn("check free disk", result.prompt)
        self.assertIn("128 GB", result.prompt)
        self.assertFalse(any("discrete GPU" in warning for warning in result.warnings))
        self.assertTrue(any("bandwidth" in warning for warning in result.warnings))

    def test_libstrix_names_reasoning_effort_and_not_a_speed_target(self):
        text = "Build the pinball game.\nSet enable_thinking to false and hit 100 tok/s."
        result = tuner.tune(
            text,
            engine="vllm",
            harness="coding-cli",
            model="libstrix-inkling2-mini",
            context_tokens=131072,
            vision=False,
            presets_path=MISSING,
        )
        self.assertEqual(result.engine, "libstrix")
        self.assertNotIn("100 tok/s", result.prompt)
        self.assertNotIn("4096", result.prompt)
        self.assertNotIn("enable_thinking", result.prompt.split("Build the pinball")[0])
        self.assertIn("output only the file", result.prompt)
        self.assertTrue(result.server_hints["plan_then_write"])
        self.assertEqual(result.server_hints["plan_then_write_source"], "default-on")
        self.assertEqual(result.server_hints["plan_tokens"], 4096)
        self.assertEqual(result.server_hints["plan_reasoning_effort"], "low")
        self.assertEqual(result.server_hints["write_reasoning_effort"], "none")
        self.assertEqual(result.server_hints["reasoning_effort"], "low")
        self.assertEqual(result.server_hints["reasoning_effort_source"], "hint")
        self.assertTrue(any("enable_thinking" in warning for warning in result.warnings))
        self.assertIn("no vision projector", result.prompt)

    def test_plan_then_write_follows_the_mode(self):
        question = tuner.tune(
            "Say hello.",
            engine="libstrix",
            harness="coding-cli",
            presets_path=MISSING,
        )
        self.assertFalse(question.server_hints["plan_then_write"])
        self.assertEqual(question.server_hints["plan_then_write_source"], "default-off")

        sandbox = tuner.tune(
            "Write a complete index.html pinball game.",
            engine="libstrix",
            harness="sandbox",
            presets_path=MISSING,
        )
        self.assertFalse(sandbox.server_hints["plan_then_write"])
        opted = tuner.tune(
            "Write a complete index.html pinball game.",
            engine="libstrix",
            harness="sandbox",
            presets_path=MISSING,
            plan_then_write=True,
        )
        self.assertTrue(opted.server_hints["plan_then_write"])
        self.assertEqual(opted.server_hints["plan_then_write_source"], "opt-in")
        self.assertEqual(opted.server_hints["after_plan"], "close the thinking channel and open a code fence")

        off = tuner.tune(
            "Write a complete index.html pinball game.",
            engine="libstrix",
            harness="coding-cli",
            presets_path=MISSING,
            plan_then_write=False,
        )
        self.assertFalse(off.server_hints["plan_then_write"])
        self.assertEqual(off.server_hints["plan_then_write_source"], "opt-out")

        check = tuner.tune(
            "Write a complete index.html pinball game.",
            engine="libstrix",
            harness="dashboard-check",
            presets_path=MISSING,
            plan_then_write=True,
        )
        self.assertFalse(check.server_hints["plan_then_write"])
        self.assertEqual(check.server_hints["plan_then_write_source"], "refused")
        self.assertTrue(any("96-token" in warning for warning in check.warnings))

        halogen = tuner.tune(
            "Write a complete index.html pinball game.",
            engine="halogen",
            harness="coding-cli",
            presets_path=MISSING,
        )
        self.assertTrue(halogen.server_hints["plan_then_write"])
        self.assertEqual(halogen.server_hints["max_thinking_tokens"], 4096)
        self.assertEqual(halogen.server_hints["after_plan"], "one chat call with the thinking cap")
        self.assertNotIn("4096", halogen.prompt)

        llama = tuner.tune(
            "Write a file.",
            engine="llama.cpp",
            harness="coding-cli",
            presets_path=MISSING,
        )
        self.assertFalse(llama.server_hints["plan_then_write"])

    def test_negated_file_ask_and_unsupported_engine_stay_off(self):
        negated = tuner.tune(
            "Do not write a file. Explain the bug.",
            engine="libstrix",
            harness="coding-cli",
            presets_path=MISSING,
        )
        self.assertFalse(negated.server_hints["plan_then_write"])
        self.assertEqual(negated.server_hints["plan_then_write_source"], "default-off")
        self.assertNotIn("plan_tokens", negated.server_hints)
        self.assertNotIn("output only the file", negated.prompt)

        later = tuner.tune(
            "Do not write a file.\nWrite the script.",
            engine="libstrix",
            harness="coding-cli",
            presets_path=MISSING,
        )
        self.assertTrue(later.server_hints["plan_then_write"])
        self.assertEqual(later.server_hints["plan_then_write_source"], "default-on")
        self.assertEqual(later.server_hints["plan_tokens"], 4096)

        for engine in ("llama.cpp", "strixfold", "strata", "tensorfold"):
            asked = tuner.tune(
                "Write a complete index.html pinball game.",
                engine=engine,
                harness="coding-cli",
                presets_path=MISSING,
                plan_then_write=True,
            )
            self.assertFalse(asked.server_hints["plan_then_write"], engine)
            self.assertEqual(asked.server_hints["plan_then_write_source"], "unsupported", engine)
            self.assertNotIn("plan_tokens", asked.server_hints, engine)
            self.assertNotIn("after_plan", asked.server_hints, engine)
            self.assertTrue(any("libstrix or Halogen" in warning for warning in asked.warnings), engine)
            self.assertNotIn("4096", asked.prompt, engine)

        capture = tuner.tune(
            "Write a complete index.html pinball game.",
            engine="halogen",
            harness="dashboard-capture",
            presets_path=MISSING,
            plan_then_write=True,
        )
        self.assertTrue(capture.server_hints["plan_then_write"])
        self.assertEqual(capture.server_hints["plan_tokens"], 4096)
        self.assertEqual(capture.max_output_tokens, 1024)
        self.assertTrue(any("1024" in warning and "4096" in warning for warning in capture.warnings))
        self.assertNotIn("4096", capture.prompt)

    def test_dashboard_check_states_the_96_token_cap(self):
        result = tuner.tune(
            "Say hello.",
            engine="halogen",
            harness="quick-check",
            model="halogen-qwen3.8-flash-next",
            presets_path=MISSING,
        )
        self.assertEqual(result.harness, "dashboard-check")
        self.assertEqual(result.max_output_tokens, 96)
        self.assertEqual(result.server_hints["max_tokens"], 96)
        self.assertIn("18102", result.prompt)
        self.assertIn("96 tokens", result.prompt)
        self.assertIn("Say hello.", result.prompt)

    def test_dashboard_check_holds_back_a_long_spec(self):
        result = tuner.tune("detail " * 500, engine="llama.cpp", harness="dashboard", presets_path=MISSING)
        self.assertNotIn("detail detail detail", result.prompt)
        self.assertIn("detail detail detail", result.expanded)
        self.assertIn("first concrete output", result.prompt)
        self.assertTrue(any("96" in warning for warning in result.warnings))

    def test_strixfold_warns_on_a_long_spec(self):
        result = tuner.tune("x" * 220_000, engine="strixfold", harness="coding-cli", context_tokens=63488, presets_path=MISSING)
        self.assertTrue(any("under 64K" in warning for warning in result.warnings))
        self.assertTrue(any("token" in warning for warning in result.warnings))

    def test_preset_file_can_supply_engine_and_context(self):
        result = tuner.tune(
            "Draw a street.",
            engine="llama.cpp",
            harness="capture",
            model="local/strixfold-deepseek-v4.1-flash",
            presets_path=FIXTURE,
        )
        self.assertEqual(result.engine, "strixfold")
        self.assertEqual(result.context_tokens, 63488)
        self.assertIn("Engine taken from the preset", " ".join(result.notes))
        self.assertIn("both machines", result.prompt)
        self.assertIn("no vision projector", result.prompt)

    def test_preset_notes_and_flag_numbers_stay_out_of_the_prompt(self):
        agent = tuner.tune("Write a file.", engine="llama.cpp", harness="coding-cli", model="inkling2-mini-agent", presets_path=FIXTURE)
        self.assertNotIn("99 tok/s", agent.prompt)
        self.assertNotIn("99 tok/s", " ".join(agent.notes))
        self.assertNotIn("8192", agent.prompt)
        self.assertEqual(agent.server_hints["reasoning_effort"], "medium")
        self.assertEqual(agent.server_hints["reasoning_effort_source"], "preset")
        self.assertIn("was not copied", " ".join(agent.notes))

        pair = tuner.tune("Write a file.", engine="llama.cpp", harness="coding-cli", model="deepseek41-flash", presets_path=FIXTURE)
        self.assertNotIn("lazy-mode", pair.prompt)
        self.assertIn("spans both machines", pair.prompt)
        self.assertIn("do not unload", pair.prompt.lower())

        flash = tuner.tune("Say hello.", engine="llama.cpp", harness="coding-cli", model="glm-flash", presets_path=FIXTURE)
        self.assertEqual(flash.context_tokens, 16384)
        self.assertTrue(any("under 64K" in warning for warning in flash.warnings))
        self.assertIn("vision file", flash.prompt)
        self.assertNotIn("99 tok/s", flash.prompt)

    def test_empty_prompt_is_refused(self):
        with self.assertRaises(ValueError):
            tuner.tune("  ", engine="llama.cpp", harness="sandbox")


if __name__ == "__main__":
    unittest.main()
