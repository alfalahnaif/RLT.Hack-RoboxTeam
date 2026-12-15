"""Synthetic checks for the morphology-aware extractor. These sentences are not supplier evidence."""
from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
import extraction_lib as extraction


def test_lemma_supply_statement_is_recovered():
    text = "Компания занимается поставкой офисного оборудования."
    baseline = extraction.extract_roles(text, "baseline")
    improved = extraction.extract_roles(text, "improved")
    assert not any(item["status"] == "ACCEPTED" for item in baseline)
    assert any(item["label"] == "GENERAL_SUPPLIER" and item["status"] == "ACCEPTED" for item in improved)


def test_third_party_manufacturer_is_not_the_operator():
    claims = extraction.extract_roles("Производитель HP указан на упаковке картриджа.", "improved")
    assert not any(item["label"] == "MANUFACTURER" and item["status"] == "ACCEPTED" for item in claims)


def test_service_sentence_does_not_become_production():
    text = "Обслуживаем рабочие места и серверы и заправляем картриджи."
    claims = extraction.extract_roles(text, "improved")
    assert not any(item["label"] == "MANUFACTURER" and item["status"] == "ACCEPTED" for item in claims)


def test_own_production_is_accepted():
    claims = extraction.extract_roles("Мы производим компьютеры на собственном производстве.", "improved")
    assert claims[0]["status"] == "ACCEPTED"
    assert claims[0]["label"] == "MANUFACTURER"
