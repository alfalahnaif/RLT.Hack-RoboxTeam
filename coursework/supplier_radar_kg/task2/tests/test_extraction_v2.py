"""Offline checks for Gate 6B relations and category decisions. No model is loaded."""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
import linking_v2
import relations_lib
import semantic_encoder

TASK2 = Path(__file__).resolve().parents[1]
CONFIG = {"linking": {"fuzzy_accept": 90, "fuzzy_margin": 8, "semantic_accept": 0.78, "semantic_margin": 0.03}}


def _row(code, name, official, historical, phrases):
    return {"code": code, "name": name, "normalized": name, "official_lemmas": set(official),
            "historical_lexemes": set(historical), "historical_phrases": phrases}


def _rows():
    return [
        _row("26.20.40.120", "элементы замены", [], ["картридж", "электрографическ"], ["картридж для электрографических печатающих устройств"]),
        _row("26.20.40.170", "ресурсные детали", ["принтер"], ["картридж", "лазерн"], ["картридж лазерный"]),
        _row("26.20.16.120", "принтеры", ["принтер"], ["принтер"], ["принтер"]),
    ]


def test_refill_is_not_supply():
    text = "Выполняем заправку картриджей для принтеров."
    start = text.index("картридж")
    relation = relations_lib.relation_for(text, start, start + 8)
    assert relation["relation"] == "REFILLS_PRODUCT"
    assert relation["relation_state"] == "STATED"


def test_service_is_not_supply():
    text = "ИТ-аутсорсинг и обслуживание компьютеров."
    start = text.index("компьютер")
    relation = relations_lib.relation_for(text, start, start + 10)
    assert relation["relation"] == "SERVICES_PRODUCT"


def test_explicit_supply_is_separate_from_a_mention():
    text = "Компания поставляет компьютеры организациям."
    start = text.index("компьютер")
    relation = relations_lib.relation_for(text, start, start + 10)
    assert relation["relation"] == "SUPPLIES_PRODUCT"
    assert relation["relation_state"] == "STATED"


def test_negation_and_third_party_do_not_create_supply_or_manufacturing():
    negated = "Мы не поставляем компьютеры."
    start = negated.index("компьютер")
    assert relations_lib.relation_for(negated, start, start + 10)["relation_reason"] == "NEGATED_RELATION"
    third = "Производитель HP указан на упаковке картриджа."
    start = third.index("картридж")
    relation = relations_lib.relation_for(third, start, start + 8)
    assert relation["relation"] == "MENTIONS_PRODUCT"
    assert relation["relation_reason"] == "THIRD_PARTY_MANUFACTURER"


def test_soap_cartridge_stays_out_of_scope():
    decision = linking_v2.decide("картридж", "картриджи с жидким мылом", _rows(), CONFIG, None, "transformer")
    assert decision["decision"] == "UNRESOLVED"
    assert decision["reason"] == "OUT_OF_SCOPE_CONTEXT"
    assert decision["code"] == ""


def test_bare_cartridge_is_ambiguous_for_morphology_and_unresolved_for_exact_titles():
    baseline = linking_v2.decide("картридж", "нужен картридж", _rows(), CONFIG, None, "baseline")
    morphology = linking_v2.decide("картридж", "нужен картридж", _rows(), CONFIG, None, "morphology")
    assert baseline["decision"] == "UNRESOLVED"
    assert morphology["decision"] == "AMBIGUOUS"
    assert baseline["fact_state"] != "STATED"


def test_high_cosine_without_lexical_support_is_not_accepted():
    ranked = [{"code": "26.20.16.120", "cosine": 0.95}, {"code": "26.20.40.120", "cosine": 0.2}]
    decision = linking_v2.decide("монитор", "нужен монитор", _rows(), CONFIG, ranked, "transformer")
    assert decision["decision"] == "UNRESOLVED"
    assert decision["reason"] == "NO_LEXICAL_SUPPORT"


def test_compatibility_mention_is_not_a_sale_of_that_product():
    text = "Комплект чернил для струйных принтеров. В корзину."
    start = text.index("принтер")
    relation = relations_lib.relation_for(text, start, start + 8)
    assert relation["relation"] == "MENTIONS_PRODUCT"
    assert relation["relation_reason"] == "COMPATIBILITY_MENTION"


def test_broad_ancestor_does_not_win_when_specific_codes_are_close():
    rows = _rows()
    rows[0]["parent"] = "26.20"
    rows[1]["parent"] = "26.20"
    rows.append(_row("26.20", "компьютеры и периферийное оборудование", [], ["картридж"], ["картридж"]))
    rows[-1]["parent"] = ""
    ranked = [{"code": "26.20", "cosine": 0.90}, {"code": "26.20.40.120", "cosine": 0.86}, {"code": "26.20.40.170", "cosine": 0.85}]
    decision = linking_v2.decide("картридж", "лазерный картридж", rows, CONFIG, ranked, "transformer")
    assert decision["decision"] == "AMBIGUOUS"
    assert decision["code"] != "26.20"


def test_e5_accepts_only_a_lexical_candidate_with_margin():
    ranked = [{"code": "26.20.40.120", "cosine": 0.86}, {"code": "26.20.40.170", "cosine": 0.80}]
    decision = linking_v2.decide("картридж", "лазерный картридж", _rows(), CONFIG, ranked, "transformer")
    assert decision["decision"] == "INFERRED"
    assert decision["code"] == "26.20.40.120"
    assert decision["fact_state"] == "INFERRED"


def test_prefixes_and_dimension_are_the_e5_contract():
    assert semantic_encoder.QUERY_PREFIX == "query: "
    assert semantic_encoder.PASSAGE_PREFIX == "passage: "
    assert semantic_encoder.DIM == 384
    assert semantic_encoder.REVISION == "614241f622f53c4eeff9890bdc4f31cfecc418b3"


def test_gate6_freeze_remains_the_incomplete_embedding_record():
    freeze = json.loads((TASK2 / "evaluation" / "method_freeze_manifest.json").read_text(encoding="utf-8"))
    assert freeze["embedding_executed"] is False


def test_development_split_is_unchanged():
    manifest = json.loads((TASK2 / "evaluation" / "split_manifest.json").read_text(encoding="utf-8"))
    development = [row for row in manifest["passages"] if row["split"] == "development"]
    evaluation = [row for row in manifest["passages"] if row["split"] == "evaluation"]
    assert len(development) == 86 and len(evaluation) == 87
    assert {row["passage_id"] for row in development}.isdisjoint({row["passage_id"] for row in evaluation})
