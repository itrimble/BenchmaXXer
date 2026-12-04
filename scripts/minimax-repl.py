#!/usr/bin/env python3
"""Interactive MiniMax chat for the dashboard's local terminal tab."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

MMX = Path.home() / ".npm-global" / "lib" / "node_modules" / "mmx-cli" / "dist" / "mmx.mjs"
NODE = shutil.which("node") or "/opt/homebrew/bin/node"
MAX_HISTORY = 20


def main():
    if not MMX.exists():
        print("MiniMax CLI is not installed (~/.npm-global/.../mmx.mjs).")
        return 1
    print("MiniMax chat · this Mac")
    print("Type a message. Ctrl+D exits.")
    history = []
    while True:
        try:
            line = input("minimax> ")
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line.strip():
            continue
        messages = [{"role": "system", "content": "You are MiniMax, a concise coding assistant in a terminal."}]
        messages += history[-MAX_HISTORY:]
        messages.append({"role": "user", "content": line})
        try:
            result = subprocess.run(
                [NODE, str(MMX), "text", "chat", "--messages-file", "-", "--output", "text",
                 "--quiet", "--max-tokens", "4096"],
                input=json.dumps(messages), text=True, capture_output=True, timeout=180)
        except subprocess.TimeoutExpired:
            print("[MiniMax did not answer within 180 seconds.]")
            continue
        reply = (result.stdout or "").strip()
        if not reply:
            detail = (result.stderr or "MiniMax returned nothing.").strip().splitlines()[-1]
            print(f"[{detail}]")
            continue
        print(reply)
        history.append({"role": "user", "content": line})
        history.append({"role": "assistant", "content": reply})
        history = history[-MAX_HISTORY:]


if __name__ == "__main__":
    sys.exit(main())
