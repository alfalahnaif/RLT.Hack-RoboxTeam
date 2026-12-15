"""Synthetic checks for the deterministic baseline. These sentences are not supplier evidence."""
from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
import extraction_lib as extraction


def test_refill_is_not_manufacturing():
    claims = extraction.extract_roles("Заправка и восстановление лазерных картриджей.", "baseline")
    assert not any(item["label"] == "MANUFACTURER" and item["status"] == "ACCEPTED" for item in claims)


def test_explicit_supplier_statement_is_stated():
    claims = extraction.extract_roles("Компания — оптовый поставщик оборудования.", "baseline")
    accepted = [item for item in claims if item["status"] == "ACCEPTED"]
    assert accepted[0]["label"] == "GENERAL_SUPPLIER"
    assert accepted[0]["fact_state"] == "STATED"


def test_negation_rejects_the_role():
    claims = extraction.extract_roles("Мы не являемся производителем оборудования.", "baseline")
    assert claims[0]["status"] == "REJECTED"
    assert claims[0]["fact_state"] == "NEGATED"


def test_authorized_distributor_needs_the_extra_word():
    plain = extraction.extract_roles("Компания работает как дистрибьютор.", "baseline")
    authorized = extraction.extract_roles("Мы официальный дистрибьютор оборудования.", "baseline")
    assert plain[0]["note"] == "NOT_AUTHORIZED"
    assert authorized[0]["note"] == "AUTHORIZED"


def test_exact_product_span_is_preserved():
    claims = extraction.extract_products("В каталоге есть принтеры.", "baseline")
    assert claims[0]["span"] == "принтеры"
    assert claims[0]["fact_state"] == "STATED"
