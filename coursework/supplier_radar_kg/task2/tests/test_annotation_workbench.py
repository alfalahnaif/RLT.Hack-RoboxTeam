"""The annotation workbench stores human decisions and does not score them."""
import hashlib
import json
from pathlib import Path
import sys

import pytest

APP = Path(__file__).resolve().parents[1] / "evaluation" / "annotation_app"
sys.path.insert(0, str(APP))
import workbench

V2 = Path(__file__).resolve().parents[1] / "evaluation" / "v2"
PREDICTIONS = (
    "predictions_method_a.jsonl",
    "predictions_method_b.jsonl",
    "predictions_method_c.jsonl",
)


def _hashes() -> dict[str, str]:
    names = list(PREDICTIONS) + ["gold_annotations.jsonl", "blind_annotation_template.jsonl", "source_review_results.csv"]
    return {name: hashlib.sha256((V2 / name).read_bytes()).hexdigest() for name in names}


def _passage(text="поставляет компьютеры"):
    return {
        "passage_id": "p", "supplier_node_id": "supplier-1", "inn": "1", "source_url": "https://example.test",
        "page_title": "title", "russian_text": text, "annotation_status": "unannotated",
        "annotator": "", "annotation_date": "", "reviewer_notes": "", "facts": [],
    }


def _fact(text="поставляет компьютеры", span="компьютеры", role="", relation="SUPPLIES_PRODUCT"):
    start = text.index(span)
    return {
        "span": span, "start": start, "end": start + len(span), "fact_type": "product",
        "role_label": role, "normalized_concept": "компьютер", "relation": relation,
        "supplier_node_id": "supplier-1", "okpd2_code": "", "evidence_state": "positive",
        "uncertainty": "", "category_decision": "",
    }


def test_all_evaluation_passages_are_blind_and_ordered():
    before = _hashes()
    passages = workbench.load_blind_passages()
    assert len(passages) == 87
    assert [row["passage_id"] for row in passages] == sorted(row["passage_id"] for row in passages)
    assert all(row["annotation_status"] == "unannotated" and row["facts"] == [] for row in passages)
    assert _hashes() == before


def test_interface_code_does_not_read_predictions():
    source = (APP / "app.py").read_text(encoding="utf-8") + (APP / "workbench.py").read_text(encoding="utf-8")
    for forbidden in ("predictions_method", "holdout_predictions", "extraction_v2", "semantic_encoder"):
        assert forbidden not in source


def test_blank_session_is_not_a_negative_label(tmp_path):
    passage = _passage()
    session = workbench.empty_session([passage])
    assert session["passages"]["p"]["facts"] == []
    assert session["passages"]["p"]["work_status"] == "unannotated"
    exported = workbench.export_passages(session, [passage])
    assert exported[0]["annotation_status"] == "unannotated"
    assert exported[0]["facts"] == []
    counts = workbench.progress(session)
    assert counts["explicit_negative_annotations"] == 0
    assert counts["status"] == "AWAITING_HUMAN_ANNOTATION"


def test_explicit_negative_and_multiple_facts():
    text = "поставляет компьютеры"
    passage = _passage(text)
    session = workbench.empty_session([passage], "Ada")
    session["passages"]["p"].update({
        "work_status": "with_facts", "annotator": "Ada", "annotation_date": "2026-12-15",
        "facts": [_fact(text, "компьютеры", relation="SUPPLIES_PRODUCT"), _fact(text, "поставляет", role="GENERAL_SUPPLIER", relation="")],
    })
    errors = workbench.validate_session(session, [passage], [])
    assert errors == []
    exported = workbench.export_passages(session, [passage])
    assert len(exported[0]["facts"]) == 2
    session["passages"]["p"]["work_status"] = "no_relevant_facts"
    session["passages"]["p"]["facts"] = []
    negative = workbench.export_passages(session, [passage])
    assert negative[0]["annotation_status"] == "completed"
    assert negative[0]["facts"] == []
    assert workbench.progress(session)["explicit_negative_annotations"] == 1


def test_span_must_match_and_duplicates_are_rejected():
    text = "принтер и принтер"
    assert [item["start"] for item in workbench.locate_span(text, "принтер")] == [0, text.rindex("принтер")]
    passage = _passage(text)
    fact = _fact(text, "принтер")
    session = workbench.empty_session([passage], "Ada")
    session["passages"]["p"].update({"work_status": "with_facts", "annotator": "Ada", "annotation_date": "2026-12-15", "facts": [fact, dict(fact)]})
    assert any("duplicate" in error for error in workbench.validate_session(session, [passage], []))
    broken = dict(fact, end=fact["end"] + 1)
    session["passages"]["p"]["facts"] = [broken]
    assert any("span" in error for error in workbench.validate_session(session, [passage], []))


def test_save_recovers_and_refuses_silent_deletion(tmp_path):
    passage = _passage()
    session = workbench.empty_session([passage], "Ada")
    session["passages"]["p"]["facts"] = [_fact()]
    session["passages"]["p"]["work_status"] = "with_facts"
    path = tmp_path / "session.json"
    workbench.save_session(path, session)
    reloaded = workbench.load_session(path, [passage])
    assert reloaded["passages"]["p"]["facts"][0]["span"] == "компьютеры"
    smaller = workbench.empty_session([passage])
    with pytest.raises(workbench.AnnotationLoss):
        workbench.save_session(path, smaller, allow_shrink=False)
    path.write_text("{", encoding="utf-8")
    recovered = workbench.load_session(path, [passage])
    assert recovered["passages"]["p"]["facts"][0]["span"] == "компьютеры"


def test_gold_export_is_blocked_until_confirmation_and_completion():
    before = _hashes()
    passages = workbench.load_blind_passages()
    catalog = workbench.load_taxonomy()
    session = workbench.empty_session(passages)
    with pytest.raises(workbench.GoldExportBlocked):
        workbench.export_gold(session, passages, catalog, confirm=False)
    with pytest.raises(workbench.GoldExportBlocked):
        workbench.export_gold(session, passages, catalog, confirm=True)
    assert _hashes() == before
    passage = _passage()
    ready = workbench.empty_session([passage], "Ada")
    ready["passages"]["p"].update({"work_status": "no_relevant_facts", "annotator": "Ada", "annotation_date": "2026-12-15"})
    gold = workbench.export_gold(ready, [passage], [], confirm=True)
    assert gold[0]["annotation_status"] == "completed"


def test_gold_rows_match_the_existing_validator():
    build = Path(__file__).resolve().parents[1] / "build"
    sys.path.insert(0, str(build))
    import importlib.util
    spec = importlib.util.spec_from_file_location("validate_annotations", build / "18_validate_annotations.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    passage = _passage()
    session = workbench.empty_session([passage])
    exported = workbench.export_passages(session, [passage])
    progress = module.validate({"passages": exported}, {passage["passage_id"]: passage["russian_text"]})
    assert progress["status"] == "AWAITING_HUMAN_ANNOTATION"
    assert progress["valid"] is False


def test_source_review_hides_held_out_claims_and_does_not_approve_them():
    passages = workbench.load_blind_passages()
    evaluation_ids = {row["passage_id"] for row in passages}
    rows = workbench.load_source_review()
    visible, hidden = workbench.visible_source_reviews(rows, evaluation_ids, blind_complete=False)
    assert len(rows) == 81
    assert hidden
    assert {row["passage_id"] for row in hidden} <= evaluation_ids
    assert all(row.get("passage_id") not in evaluation_ids for row in visible)
    assert all(not row["review_decision"] for row in visible)
    shown, none_hidden = workbench.visible_source_reviews(rows, evaluation_ids, blind_complete=True)
    assert len(shown) == 81 and none_hidden == []


def test_taxonomy_search_uses_code_order_without_a_score():
    catalog = workbench.load_taxonomy()
    assert catalog
    assert [row["code"] for row in catalog] == sorted(row["code"] for row in catalog)
    found = workbench.search_taxonomy(catalog, "26.20")
    assert found
    assert [row["code"] for row in found] == sorted(row["code"] for row in found)
    assert all(row["name"] and "score" not in row and "cosine" not in row for row in found)


def test_workbench_screen_hides_prediction_files():
    streamlit = pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(APP / "app.py"), default_timeout=120).run()
    assert not app.exception
    visible = "\n".join(str(element.value) for kind in ("title", "header", "subheader", "markdown", "caption", "text")
                        for element in app.get(kind))
    assert "Supplier Radar human annotation" in visible
    for forbidden in ("predictions_method", "holdout_predictions", "E5_MARGIN", "semantic_accept"):
        assert forbidden not in visible
    assert streamlit.__version__
