"""Antigravity CLI 1.5.17 (`agy`). Flags checked with `agy --help` on strix2, 2026-11-25.

Non-interactive: print mode, `agy --output-format stream-json --dangerously-skip-permissions --model <m>
--print-timeout 0 -p <prompt>` ("Run a single prompt non-interactively and print the response"; 0 = wait until the
turn completes). All other flags go before -p: agy uses Go-style flag parsing, which stops at the first positional
argument, and -p works whether it takes the prompt as its value or as the following argument.
`--sandbox` (agy's own terminal restrictions) is not used: the container is the sandbox.
Model: `--model <name>` (`agy models` lists them; not run, it needs the login).
Login: ~/.gemini/antigravity-cli/antigravity-oauth-token and ~/.config/antigravity/credential-user-scope, copied to
tmpfs folders. UNTESTED: whether agy also wants an OS keyring (Secret Service) that the container does not have.
Local models: not wired.
"""
from runner.harnesses import HOME, Harness


class Antigravity(Harness):
    name = "antigravity"
    cli = "agy"
    version_cmd = ["agy", "--version"]
    credentials = [(".gemini/antigravity-cli/antigravity-oauth-token",
                    f"{HOME}/.gemini/antigravity-cli/antigravity-oauth-token"),
                   (".config/antigravity/credential-user-scope", f"{HOME}/.config/antigravity/credential-user-scope")]
    config_dirs = [f"{HOME}/.gemini", f"{HOME}/.config/antigravity"]
    hosts = [".googleapis.com", "accounts.google.com"]

    def command(self, ctx):
        return ["agy", "--output-format", "stream-json", "--dangerously-skip-permissions", "--model", ctx["model"],
                "--print-timeout", "0", "-p", "{PROMPT_TEXT}"]


ADAPTER = Antigravity()
