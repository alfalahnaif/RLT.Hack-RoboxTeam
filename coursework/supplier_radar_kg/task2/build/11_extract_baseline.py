#!/usr/bin/env python3
"""Baseline role and product extraction on development passages."""
from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extraction_lib import admit, claims_for, dedupe, load_passages, split_ids, verified_inns, write_jsonl

OUT = Path(__file__).resolve().parents[1] / "data" / "extraction" / "baseline_predictions.jsonl"


def main() -> int:
    allowed = verified_inns()
    passages = [row for row in admit(load_passages(), allowed, split_ids()) if row["split"] == "development"]
    claims = dedupe([claim for row in passages for claim in claims_for(row, "baseline")])
    write_jsonl(OUT, claims)
    print(f"baseline development claims: {len(claims)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
