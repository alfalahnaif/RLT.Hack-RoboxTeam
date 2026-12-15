#!/usr/bin/env python3
"""Error analysis starts only after scientific scores exist."""
from __future__ import annotations

import json
from pathlib import Path
import sys

OUT = Path(__file__).resolve().parents[1] / "evaluation" / "v2" / "error_analysis.jsonl"
METRICS = Path(__file__).resolve().parents[1] / "evaluation" / "v2" / "metrics.json"


def main() -> int:
    metrics = json.loads(METRICS.read_text(encoding="utf-8")) if METRICS.exists() else {"status": "AWAITING_HUMAN_ANNOTATION"}
    if metrics.get("status") != "READY":
        OUT.write_text(json.dumps({"status": "AWAITING_HUMAN_ANNOTATION"}) + "\n", encoding="utf-8")
        print(json.dumps({"status": "AWAITING_HUMAN_ANNOTATION"}))
        return 0
    raise SystemExit("Scores exist, but this run was not given a completed error analysis")


if __name__ == "__main__":
    sys.exit(main())
