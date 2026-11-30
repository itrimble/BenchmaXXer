#!/usr/bin/env python3
"""CLI entrypoint for tiered NVMe <-> NAS <-> Thunderbolt model staging."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import model_stage  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(model_stage.main())
