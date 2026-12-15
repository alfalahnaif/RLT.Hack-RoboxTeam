#!/usr/bin/env python3
"""Score methods only after every held-out passage has a completed human annotation."""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluation_score import category_counts, relation_counts, role_counts, span_counts
import importlib.util

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evaluation" / "v2"


def _validate():
    spec = importlib.util.spec_from_file_location("validate_annotations", Path(__file__).resolve().parent / "18_validate_annotations.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.validate(module.load_gold())


def main() -> int:
    progress = _validate()
    if progress["status"] != "READY" or not progress.get("valid"):
        payload = {"status": "AWAITING_HUMAN_ANNOTATION", "metrics": None,
                   "annotated_passages": progress.get("annotated_passages", 0),
                   "unannotated_passages": progress.get("unannotated_passages")}
        (OUT / "metrics.json").write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (OUT / "method_comparison.csv").write_text("status\nAWAITING_HUMAN_ANNOTATION\n", encoding="utf-8")
        print(json.dumps({"status": "AWAITING_HUMAN_ANNOTATION"}))
        return 0
    # The ready path is implemented for a future completed gold file. It is not used while labels are absent.
    raise SystemExit("Completed gold labels were found, but the reference loader for that file has not been supplied with this run")


if __name__ == "__main__":
    # Keep the metric functions importable. This run does not invent scores.
    _ = (span_counts, role_counts, relation_counts, category_counts)
    sys.exit(main())
