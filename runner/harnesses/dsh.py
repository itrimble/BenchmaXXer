"""DeepSeek Harness 0.2.2-rc.5 (`dsh`). Flags checked with `dsh --help`, `dsh headless --help`,
`dsh --profile headless --dump-config` and `--dump-config-schema` on strix2, 2026-11-25.

Non-interactive: the shipped `headless` profile: `dsh --profile headless --json -` reads the task from stdin, answers
it and exits; `--json` prints newline-delimited run events. `--permission-mode danger-full-access --approval-policy
never` is the profile's own preset for "no sandbox, never ask" (dsh's bash sandbox would otherwise confine and ask);
the container is the sandbox. Working directory: the process cwd (/work), as the profile's sandbox-policy uses.
Model: headless has no --model flag. The runner passes `--patch <file>` that replaces the `agent-default-model`
entry's config with {provider: deepseek-official, model: <model>}; verified with --dump-config (the patched model
shows up) but not with a real request. Model ids seen in the shipped config: deepseek-flash, deepseek-pro.
Login: ~/.config/agent-keys/deepseek.env (DEEPSEEK_API_KEY), mounted read-only; inner.py loads only that variable
into the CLI's environment. The headless profile disables dsh's own credential store and account plugins.
Telemetry: the profile exports OTEL logs to dsh-otel-collector.deepseeksvc.com; the egress gate does not admit it.
Local models: not wired (dsh is used here with the DeepSeek API only).
"""
from runner.harnesses import CTL, HOME, Harness


class Dsh(Harness):
    name = "dsh"
    cli = "dsh"
    version_cmd = ["dsh", "--version"]
    prompt_on_stdin = True
    credentials = [(".config/agent-keys/deepseek.env", "env:DEEPSEEK_API_KEY")]
    config_dirs = [f"{HOME}/.dsh"]
    hosts = ["api.deepseek.com"]

    def env(self, ctx):
        return {"DSH_HOME": f"{HOME}/.dsh"}

    def files(self, ctx):
        model = ctx["model"]
        if not all(c.isalnum() or c in "-._" for c in model):
            raise ValueError("invalid DeepSeek model id")
        return {"dsh-model.yml": f"- id: agent-default-model\n  config:\n    provider: deepseek-official\n"
                                 f"    model: {model}\n"}

    def command(self, ctx):
        return ["dsh", "--profile", "headless", "--patch", f"{CTL}/dsh-model.yml", "--json",
                "--permission-mode", "danger-full-access", "--approval-policy", "never", "-"]


ADAPTER = Dsh()
