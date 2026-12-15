#!/usr/bin/env python3
"""Validate human gold annotations. Incomplete files stay in the awaiting state."""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluation_score import annotation_status

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "evaluation" / "v2" / "gold_annotations.jsonl"
PROGRESS = ROOT / "evaluation" / "v2" / "annotation_progress.json"
ROLES = {"MANUFACTURER", "DISTRIBUTOR", "GENERAL_SUPPLIER"}
RELATIONS = {"SELLS_PRODUCT", "SUPPLIES_PRODUCT", "OFFERS_PRODUCT", "MANUFACTURES_PRODUCT", "DISTRIBUTES_PRODUCT",
             "SERVICES_PRODUCT", "REFILLS_PRODUCT", "MENTIONS_PRODUCT"}


def load_gold(path=GOLD) -> dict:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(rows) == 1 and rows[0].get("status") == "AWAITING_HUMAN_ANNOTATION":
        return rows[0]
    return {"status": "SUBMITTED", "passages": rows}


def validate(payload: dict, passages_by_id: dict[str, str] | None = None) -> dict:
    if payload.get("status") == "AWAITING_HUMAN_ANNOTATION":
        return {"status": "AWAITING_HUMAN_ANNOTATION", "annotated_passages": 0, "valid": False, "errors": []}
    errors = []
    passages = payload.get("passages", [])
    for passage in passages:
        if passages_by_id is not None and passage.get("passage_id") not in passages_by_id:
            errors.append(f"Unknown passage {passage.get('passage_id')}")
            continue
        text = passages_by_id.get(passage["passage_id"], "") if passages_by_id else ""
        if passage.get("annotation_status") not in {"completed", "unannotated"}:
            errors.append(f"Bad status for {passage.get('passage_id')}")
        for fact in passage.get("facts") or []:
            start, end = fact.get("start"), fact.get("end")
            if text and (not isinstance(start, int) or not isinstance(end, int) or text[start:end] != fact.get("span")):
                errors.append(f"Span does not match offsets in {passage.get('passage_id')}")
            if fact.get("role_label") and fact["role_label"] not in ROLES:
                errors.append(f"Role is not allowed: {fact.get('role_label')}")
            if fact.get("relation") and fact["relation"] not in RELATIONS:
                errors.append(f"Relation is not allowed: {fact.get('relation')}")
    progress = annotation_status(passages)
    progress["errors"] = errors
    progress["valid"] = not errors and progress["ready"]
    return progress


def main() -> int:
    payload = load_gold()
    progress = validate(payload)
    PROGRESS.write_text(json.dumps(progress, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({key: progress[key] for key in ("status", "annotated_passages", "valid")}, ensure_ascii=False))
    return 0 if progress["status"] == "AWAITING_HUMAN_ANNOTATION" or progress["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
