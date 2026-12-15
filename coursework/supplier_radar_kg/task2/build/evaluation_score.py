"""Scoring helpers. Blank human fields are not labels, and a zero denominator is not a perfect score."""
from __future__ import annotations


def prf(tp: int, fp: int, fn: int) -> dict:
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    if precision is None or recall is None or precision + recall == 0:
        f1 = None
    else:
        f1 = 2 * precision * recall / (precision + recall)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1,
            "predicted_positives": tp + fp, "reference_positives": tp + fn}


def span_counts(predictions: list[dict], references: list[dict]) -> dict:
    pred = {(row["passage_id"], row["start"], row["end"], row["label"]) for row in predictions}
    gold = {(row["passage_id"], row["start"], row["end"], row["label"]) for row in references}
    return prf(len(pred & gold), len(pred - gold), len(gold - pred))


def role_counts(predictions: list[dict], references: list[dict]) -> dict:
    def pairs(rows):
        return {(row["passage_id"], row["label"]) for row in rows}
    pred, gold = pairs(predictions), pairs(references)
    return prf(len(pred & gold), len(pred - gold), len(gold - pred))


def relation_counts(predictions: list[dict], references: list[dict]) -> dict:
    def pairs(rows):
        return {(row["passage_id"], row["start"], row["end"], row["relation"]) for row in rows}
    pred, gold = pairs(predictions), pairs(references)
    return prf(len(pred & gold), len(pred - gold), len(gold - pred))


def category_counts(predictions: list[dict], references: list[dict]) -> dict:
    """Exact code match only. A broader predicted code is not an exact hit."""
    def pairs(rows):
        return {(row["passage_id"], row["mention"], row["code"]) for row in rows if row.get("code")}
    pred, gold = pairs(predictions), pairs(references)
    return prf(len(pred & gold), len(pred - gold), len(gold - pred))


def annotation_status(passages: list[dict]) -> dict:
    completed = [row for row in passages if row.get("annotation_status") == "completed"]
    unannotated = [row for row in passages if row.get("annotation_status") != "completed"]
    return {"passages": len(passages), "annotated_passages": len(completed), "unannotated_passages": len(unannotated),
            "ready": bool(passages) and not unannotated,
            "status": "READY" if passages and not unannotated else "AWAITING_HUMAN_ANNOTATION"}
