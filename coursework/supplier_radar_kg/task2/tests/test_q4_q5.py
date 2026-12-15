"""Q4 keeps ten rows. Q5 uses role OR stated product evidence."""
from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
import enriched_query_engine as queries


def _supplier(rank, inn, node):
    return {"rank": str(rank), "inn": inn, "supplier_node_id": node, "distinct_relevant_lot_count": "10"}


def _top10():
    return [_supplier(index, f"{index:012d}", f"node-{index}") for index in range(1, 11)]


def test_q5_or_accepts_a_role_without_a_category_link():
    assert queries.q5_outcome(True, {"GENERAL_SUPPLIER"}, set()) == "HISTORICAL_AND_ROLE_EVIDENCE"


def test_q5_service_is_product_evidence_but_not_supply():
    outcome = queries.q5_outcome(True, set(), {"REFILLS_PRODUCT"})
    assert outcome == "HISTORICAL_AND_PRODUCT_EVIDENCE"
    assert "REFILLS_PRODUCT" not in queries.SUPPLY_RELATIONS


def test_q5_unresolved_without_a_website():
    assert queries.q5_outcome(False, {"GENERAL_SUPPLIER"}, {"SELLS_PRODUCT"}) == "UNRESOLVED_WEB_EVIDENCE"


def test_q4_returns_every_frozen_supplier():
    top10 = _top10()
    identity = {"000000000001": {"outcome": "VERIFIED_WEBSITE", "verified_website": "https://example.test",
                                 "legal_or_business_name": "A", "verification_method": "EXACT_OPERATOR_INN", "unresolved_reason": ""}}
    claim = {"status": "ACCEPTED", "fact_state": "STATED", "kind": "role", "label": "GENERAL_SUPPLIER",
             "supplier_node_id": "node-1", "inn": "000000000001", "span": "поставляет", "source_url": "https://example.test",
             "passage_id": "p", "fact_id": "f", "relation": "", "relation_state": ""}
    result = queries.answer(top10, identity, [claim], [])
    assert len(result["q4"]) == 10
    assert len(result["q5"]) == 10
    assert result["q4"][0]["role_labels"] == "GENERAL_SUPPLIER"
    assert result["q4"][1]["fact_states"] == "UNRESOLVED"
    assert len(result["qualifying"]) == 1
