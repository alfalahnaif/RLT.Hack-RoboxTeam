"""Graph-table checks. Synthetic claims are not supplier evidence."""
from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
import enriched_graph_lib as graph

PASSAGE = {"passage_id": "p1", "page_id": "page", "supplier_node_id": "supplier-1", "inn": "7806301091",
           "final_url": "https://example.test/a", "title": "t", "passage_sha256": "a", "page_sha256": "b",
           "text": "Компания поставляет оборудование и обслуживает компьютеры.", "retrieval_timestamp_utc": "2026-12-15T00:00:00Z",
           "verification_method": "EXACT_OPERATOR_INN"}


def _claim(kind, label, span, relation="", relation_state=""):
    start = PASSAGE["text"].index(span)
    return {"fact_id": f"{kind}-{label}", "status": "ACCEPTED", "fact_state": "STATED", "kind": kind, "label": label,
            "span": span, "start": start, "end": start + len(span), "supplier_node_id": "supplier-1", "inn": "7806301091",
            "passage_id": "p1", "source_url": PASSAGE["final_url"], "relation": relation, "relation_state": relation_state,
            "relation_reason": relation, "rule_id": "test"}


def test_shared_role_node_keeps_separate_claims():
    first = _claim("role", "GENERAL_SUPPLIER", "поставляет")
    second = dict(first, fact_id="role-2", supplier_node_id="supplier-2", inn="7811756312", passage_id="p2")
    other = dict(PASSAGE, passage_id="p2", supplier_node_id="supplier-2", inn="7811756312")
    tables = graph.build_tables([PASSAGE, other], [first, second], [], {"26.20.16.123": "cat"})
    assert len(tables["roles"]) == 1
    assert len(tables["has_role"]) == 2
    assert tables["has_role"][0]["fact_id"] != tables["has_role"][1]["fact_id"]


def test_service_and_sale_remain_different_edges():
    service = _claim("product", "компьютер", "компьютеры", "SERVICES_PRODUCT", "STATED")
    sale = _claim("product", "принтер", "оборудование", "SELLS_PRODUCT", "STATED")
    tables = graph.build_tables([PASSAGE], [service, sale], [], {})
    relations = {row["relation"] for row in tables["has_product"]}
    assert relations == {"SERVICES_PRODUCT", "SELLS_PRODUCT"}


def test_ambiguous_link_is_not_an_accepted_category_edge():
    product = _claim("product", "картридж", "оборудование", "REFILLS_PRODUCT", "STATED")
    link = {"product_fact_id": product["fact_id"], "decision": "AMBIGUOUS", "code": "", "supplier_node_id": "supplier-1", "reason": "E5_MARGIN_OR_THRESHOLD"}
    tables = graph.build_tables([PASSAGE], [product], [link], {"26.20.40.120": "cat"})
    assert tables["mapped"] == []
    assert tables["unresolved"]


def test_inferred_link_records_inferred_state():
    product = _claim("product", "принтер", "оборудование", "MENTIONS_PRODUCT", "STATED")
    link = {"product_fact_id": product["fact_id"], "decision": "INFERRED", "code": "26.20.16.123", "supplier_node_id": "supplier-1", "reason": "E5_ATTRIBUTE_CANDIDATE"}
    tables = graph.build_tables([PASSAGE], [product], [link], {"26.20.16.123": "cat"})
    assert tables["mapped"][0]["fact_state"] == "INFERRED"
    assert tables["mapped"][0]["relation"] == "MENTIONS_PRODUCT"


def test_build_is_stable():
    claim = _claim("role", "GENERAL_SUPPLIER", "поставляет")
    first = graph.build_tables([PASSAGE], [claim], [], {})
    second = graph.build_tables([PASSAGE], [claim], [], {})
    assert first["has_role"][0]["edge_id"] == second["has_role"][0]["edge_id"]
