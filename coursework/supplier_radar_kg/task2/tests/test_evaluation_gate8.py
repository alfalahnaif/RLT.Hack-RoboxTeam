"""Gate 8 scoring rules. These tests use synthetic labels and do not report research metrics."""
import csv
import json
from pathlib import Path
import sys

import pytest

BUILD = Path(__file__).resolve().parents[1] / "build"
sys.path.insert(0, str(BUILD))
from evaluation_score import annotation_status, category_counts, prf, relation_counts, role_counts, span_counts
import importlib.util

spec = importlib.util.spec_from_file_location("validate_annotations", BUILD / "18_validate_annotations.py")
validate_annotations = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validate_annotations)

V2 = Path(__file__).resolve().parents[1] / "evaluation" / "v2"
LOCKED = {
    "holdout_predictions.jsonl": "d12e0bacd41ca6a104f3d7ade3e3d8e5962b9a2162f88e80c97d5fab79e6deb6",
    "holdout_category_links.jsonl": "7b6d327852dfd1694216fa9033b4c10df1be2db854113c960223409a03689de0",
}


def test_undefined_metrics_are_not_perfect():
    empty = prf(0, 0, 0)
    assert empty["precision"] is None
    assert empty["recall"] is None
    assert empty["f1"] is None
    no_predictions = prf(0, 0, 2)
    assert no_predictions["precision"] is None
    assert no_predictions["recall"] == 0


def test_exact_span_and_role_counts():
    gold = [{"passage_id": "p", "start": 0, "end": 4, "label": "принтер"}]
    pred = [{"passage_id": "p", "start": 0, "end": 4, "label": "принтер"},
            {"passage_id": "p", "start": 5, "end": 8, "label": "принтер"}]
    scored = span_counts(pred, gold)
    assert (scored["tp"], scored["fp"], scored["fn"]) == (1, 1, 0)
    roles = role_counts(
        [{"passage_id": "p", "label": "GENERAL_SUPPLIER"}, {"passage_id": "p", "label": "DISTRIBUTOR"}],
        [{"passage_id": "p", "label": "GENERAL_SUPPLIER"}, {"passage_id": "p", "label": "MANUFACTURER"}],
    )
    assert (roles["tp"], roles["fp"], roles["fn"]) == (1, 1, 1)


def test_relation_and_exact_category_do_not_treat_broad_codes_as_exact():
    relations = relation_counts(
        [{"passage_id": "p", "start": 0, "end": 3, "relation": "MENTIONS_PRODUCT"}],
        [{"passage_id": "p", "start": 0, "end": 3, "relation": "SELLS_PRODUCT"}],
    )
    assert relations["tp"] == 0 and relations["fp"] == 1 and relations["fn"] == 1
    categories = category_counts(
        [{"passage_id": "p", "mention": "принтер", "code": "26.20"}],
        [{"passage_id": "p", "mention": "принтер", "code": "26.20.16.123"}],
    )
    assert categories["tp"] == 0


def test_missing_annotations_block_scoring():
    progress = annotation_status([
        {"passage_id": "a", "annotation_status": "completed", "facts": []},
        {"passage_id": "b", "annotation_status": "unannotated", "facts": []},
    ])
    assert progress["status"] == "AWAITING_HUMAN_ANNOTATION"
    assert progress["annotated_passages"] == 1
    assert progress["ready"] is False
    completed = annotation_status([{"passage_id": "a", "annotation_status": "completed", "facts": []}])
    assert completed["ready"] is True


def test_blank_gold_file_is_not_valid_human_data():
    result = validate_annotations.validate({"status": "AWAITING_HUMAN_ANNOTATION", "facts": []})
    assert result["status"] == "AWAITING_HUMAN_ANNOTATION"
    assert result["valid"] is False


def test_span_validation_rejects_a_mismatched_offset():
    result = validate_annotations.validate(
        {"passages": [{"passage_id": "p", "annotation_status": "completed", "facts": [
            {"span": "нет", "start": 0, "end": 3, "role_label": "GENERAL_SUPPLIER"}]}]},
        {"p": "да"},
    )
    assert result["valid"] is False


def test_locked_holdout_files_keep_their_hashes():
    import hashlib
    root = Path(__file__).resolve().parents[1] / "data" / "extraction_v2"
    for name, digest in LOCKED.items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == digest


def test_blind_package_hides_model_fields_when_present():
    path = V2 / "blind_annotation_template.csv"
    if not path.exists():
        pytest.skip("Gate 8 package has not been generated")
    header = next(csv.reader(path.open(encoding="utf-8")))
    forbidden = {"relevant", "decision", "cosine", "code", "e5", "prediction", "fact_state", "method"}
    assert forbidden.isdisjoint(set(header))
    payload = json.loads((V2 / "metrics.json").read_text(encoding="utf-8"))
    assert payload["status"] == "AWAITING_HUMAN_ANNOTATION"
    assert payload["metrics"] is None
