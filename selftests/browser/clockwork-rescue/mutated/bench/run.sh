#!/usr/bin/env bash
# Mock candidate (self-test only): delegates to the evaluator's Python reference.
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 "${BROWSER_MOCKS:?run through selftests/browser/selftest.sh}/clockwork-rescue/mock_cli.py" --variant mutated "$@"
