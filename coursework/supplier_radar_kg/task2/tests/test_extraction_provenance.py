"""Provenance checks. Synthetic rows never enter the corpus files."""
from __future__ import annotations

from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
import extraction_lib as extraction

TASK2 = Path(__file__).resolve().parents[1]


def test_unverified_supplier_is_excluded():
    allowed = extraction.verified_inns()
    assert set(allowed) == {"7806301091", "7811756312"}
    passages = extraction.admit(extraction.load_passages(), allowed, extraction.split_ids())
    assert {row["inn"] for row in passages} <= set(allowed)


def test_fact_id_is_stable_and_span_is_exact():
    passage = {"text": "Мы официальный дистрибьютор принтеров.", "inn": "7806301091", "passage_id": "p",
               "supplier_node_id": "node", "page_id": "page", "final_url": "https://example.test", "title": "",
               "retrieval_timestamp_utc": "", "page_sha256": "a", "passage_sha256": "b",
               "verification_method": "EXACT_OPERATOR_INN", "split": "development"}
    first = extraction.claims_for(passage, "baseline")
    second = extraction.claims_for(passage, "baseline")
    assert first[0]["fact_id"] == second[0]["fact_id"]
    assert first[0]["span"] in passage["text"]


def test_development_and_evaluation_do_not_share_a_passage():
    splits = extraction.split_ids()
    development = {key for key, value in splits.items() if value == "development"}
    evaluation = {key for key, value in splits.items() if value == "evaluation"}
    assert development.isdisjoint(evaluation)
    assert len(development) == 86
    assert len(evaluation) == 87


def test_hash_mismatch_is_rejected(tmp_path):
    raw = extraction.load_passages()[0]
    raw = dict(raw)
    raw["text"] = raw["text"] + " "
    path = tmp_path / "bad.jsonl"
    path.write_text(json.dumps(raw, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        extraction.load_passages(path)
    except ValueError as error:
        assert "hash" in str(error)
    else:
        raise AssertionError("A changed passage was accepted")


def test_annotation_template_keeps_human_fields_blank():
    path = TASK2 / "evaluation" / "annotation_template.csv"
    text = path.read_text(encoding="utf-8")
    assert "role_label" in text
    assert "predicted" not in text
