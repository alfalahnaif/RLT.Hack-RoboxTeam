"""Gate 3 Top 10 selection. No network, database, search API, or website evidence."""
import csv
import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = Path(__file__).resolve().parents[1] / "build" / "04_select_top10.py"
OUTPUT = Path(__file__).resolve().parents[1] / "data" / "top10"
spec = importlib.util.spec_from_file_location("gate3", SCRIPT)
gate3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate3)


def candidate(inn, lots, date, node=None, winners=0, nonwinners=0, products=1, website=None):
    return {"supplier_node_id": node or f"node-{inn}", "inn": inn, "entity_type": "legal_entity",
            "distinct_relevant_lot_count": lots, "latest_relevant_procurement_date": date,
            "winning_lot_count": winners, "nonwinning_record_count": nonwinners,
            "supporting_lot_ids": [f"{inn}-{i}" for i in range(lots)],
            "relevant_okpd2_codes": ["26.20"], "product_row_count": products,
            "website_available": website}


@pytest.mark.parametrize("inn,flags,origin,expected", [
    ("7707083893", [], "ORGANIZER_DATA", True),
    ("500100732259", [], "ORGANIZER_DATA", True),
    ("0000000000", [], "ORGANIZER_DATA", True),
    ("7707083894", [], "ORGANIZER_DATA", False),
    ("500100732258", [], "ORGANIZER_DATA", False),
    ("770708389", [], "ORGANIZER_DATA", False),
    ("７７０７０８３８９３", [], "ORGANIZER_DATA", False),
    (" 7707083893", [], "ORGANIZER_DATA", False),
    ("", [], "ORGANIZER_DATA", False),
    ("7707083893", ["INVALID_INN_CHECKSUM"], "ORGANIZER_DATA", False),
    ("7707083893", ["INVALID_INN_FORMAT"], "ORGANIZER_DATA", False),
    ("7707083893", ["MISSING_KPP"], "ORGANIZER_DATA", True),
    ("7707083893", [], "OTHER", False),
])
def test_reuses_canonical_inn_validation(inn, flags, origin, expected):
    assert gate3.identity_valid({"inn": inn, "data_quality_flags": flags, "origin": origin}) is expected


def test_non_string_inn_is_invalid():
    assert gate3.identity_valid({"inn": 7707083893, "data_quality_flags": [], "origin": "ORGANIZER_DATA"}) is False


def test_date_tie_break_then_string_inn_not_winner_or_website():
    rows = [
        candidate("7707083893", 3, "2024-01-03", winners=99, products=500, website=True),
        candidate("500100732259", 3, "2024-01-03", winners=0, products=1, website=False),
        candidate("7728168971", 3, "2024-01-02", node="earlier-date", winners=1, website=True),
        candidate("9999999999", 2, "2025-12-31", node="fewer-lots", winners=100, products=9000, website=True),
    ]
    ranked = gate3.rank_candidates(reversed(rows))
    assert [row["supplier_node_id"] for row in ranked] == [row["supplier_node_id"] for row in gate3.rank_candidates(rows)]
    assert [row["inn"] for row in ranked[:3]] == ["500100732259", "7707083893", "7728168971"]
    assert ranked[0]["winning_lot_count"] == 0
    assert ranked[0]["website_available"] is False
    assert ranked[-1]["distinct_relevant_lot_count"] == 2
    assert [row["rank"] for row in ranked] == [1, 2, 3, 4]
    assert "rank" not in rows[0]


def test_equal_length_inns_use_ascending_digit_strings():
    low, high = candidate("1000000000", 4, "2024-06-01"), candidate("2000000000", 4, "2024-06-01")
    # Checksums are irrelevant to the pure ordering function; string order must win over int order
    # for unequal widths, and must follow the digit string for equal widths.
    wide = candidate("500100732259", 4, "2024-06-01")
    narrow = candidate("7707083893", 4, "2024-06-01")
    assert [row["inn"] for row in gate3.rank_candidates([high, low])] == ["1000000000", "2000000000"]
    assert [row["inn"] for row in gate3.rank_candidates([narrow, wide])] == ["500100732259", "7707083893"]


def frame(rows):
    return pd.DataFrame(rows, dtype=object)


def tiny_engine():
    from data_loader import GraphData
    nodes = {
        "Supplier": frame([
            dict(node_id="valid-two", inn="7707083893", entity_type="legal_entity", data_quality_flags=[], origin="ORGANIZER_DATA"),
            dict(node_id="valid-one", inn="500100732259", entity_type="individual_entrepreneur", data_quality_flags=["MISSING_KPP"], origin="ORGANIZER_DATA"),
            dict(node_id="invalid-many", inn="7817120232", entity_type="legal_entity", data_quality_flags=["INVALID_INN_CHECKSUM"], origin="ORGANIZER_DATA"),
        ]),
        "Customer": frame([dict(node_id="c1", customer_inn="7707083893")]),
        "ProcurementLot": frame([dict(node_id=f"l{i}", lot_id=f"lot-{i}", publish_date=date)
            for i, date in enumerate(["2024-01-01", "2024-05-01", "2024-12-31", "2025-01-01", "2025-06-01"], 1)]),
        "ProcurementItem": frame([dict(node_id=f"i{i}", product_name_raw=f"item-{i}") for i in range(1, 9)]),
        "OKPD2Category": frame([
            dict(node_id="k0", okpd2_code="26.20", okpd2_group="26.20"),
            dict(node_id="k1", okpd2_code="26.20.11.110", okpd2_group="26.20"),
        ]),
    }
    contains = [("l1", "i1"), ("l1", "i2"), ("l1", "i3"), ("l1", "i4"), ("l2", "i5"), ("l3", "i6"), ("l4", "i7"), ("l5", "i8")]
    history = [
        ("valid-two", "l1", "false", "7707083893"),
        ("valid-two", "l1", "false", "7707083893"),
        ("valid-two", "l2", "true", "7707083893"),
        ("valid-one", "l3", "true", "500100732259"),
        ("invalid-many", "l1", "true", "7817120232"),
        ("invalid-many", "l2", "true", "7817120232"),
        ("invalid-many", "l3", "true", "7817120232"),
        ("invalid-many", "l4", "true", "7817120232"),
        ("invalid-many", "l5", "true", "7817120232"),
    ]
    edges = {
        "CONTAINS": frame([dict(edge_id=f"co{i}", source_id=lot, target_id=item) for i, (lot, item) in enumerate(contains, 1)]),
        "CLASSIFIED_AS": frame([dict(edge_id=f"cl{i}", source_id=item, target_id="k1") for i, (_, item) in enumerate(contains, 1)]),
        "PUBLISHED": frame([dict(source_id="c1", target_id=f"l{i}") for i in range(1, 6)]),
        "PARTICIPATED_IN": frame([dict(edge_id=f"p{i}", source_id=supplier, target_id=lot, is_winner=winner,
            supplier_inn=inn, data_quality_flags=[]) for i, (supplier, lot, winner, inn) in enumerate(history, 1)]),
    }
    return gate3.QueryEngine(GraphData({"selected_prefix": "26.20"}, nodes, edges, {}, Path(".")))


def test_distinct_lots_ignore_item_rows_duplicate_edges_and_invalid_inns():
    ranked, diagnostics = gate3.select_ranked(tiny_engine(), limit=2)
    assert [row["supplier_node_id"] for row in ranked] == ["valid-two", "valid-one"]
    assert ranked[0]["distinct_relevant_lot_count"] == 2
    assert ranked[0]["supporting_lot_ids"] == ["lot-1", "lot-2"]
    assert ranked[0]["nonwinning_record_count"] == 2
    assert ranked[0]["winning_lot_count"] == 1
    assert ranked[1]["distinct_relevant_lot_count"] == 1
    assert diagnostics["excluded_invalid_inns"][0]["supplier_node_id"] == "invalid-many"
    assert "website" not in ranked[0]


def test_insufficient_valid_suppliers_are_not_padded():
    with pytest.raises(gate3.SelectionError, match="Fewer than"):
        gate3.select_ranked(tiny_engine(), limit=3)


def test_history_inn_mismatch_rejects_the_freeze():
    engine = tiny_engine()
    engine.history.loc[engine.history.supplier_node_id.eq("valid-two"), "supplier_inn"] = "500100732259"
    with pytest.raises(gate3.SelectionError, match="disagrees"):
        gate3.select_ranked(engine, limit=1)


@pytest.fixture(scope="module")
def real_outputs():
    graph = gate3.load_graph()
    rows, payload, document = gate3.build_outputs(gate3.QueryEngine(graph))
    return graph, rows, payload, document


def test_frozen_graph_hash_and_committed_top10(real_outputs):
    graph, rows, payload, document = real_outputs
    assert graph.validation["manifest_sha256"] == gate3.MANIFEST_SHA256
    assert graph.manifest["graph_sha256"] == gate3.EXPECTED_GRAPH_SHA256
    assert (OUTPUT / "top10_suppliers.csv").read_bytes() == payload
    assert (OUTPUT / "top10_manifest.json").read_bytes() == document
    manifest = json.loads(document)
    assert manifest["source_graph_sha256"] == gate3.EXPECTED_GRAPH_SHA256
    assert manifest["source_graph_manifest_sha256"] == gate3.MANIFEST_SHA256
    assert manifest["source_commit"] == gate3.SOURCE_COMMIT
    assert manifest["category"] == "26.20"
    assert manifest["output_sha256"] == gate3.sha256(payload)
    assert manifest["reproducibility"]["website_evidence"] == "not used"
    assert manifest["excluded_invalid_inn_count"] == 1
    assert manifest["eligible_supplier_count"] == 2886


def test_real_top10_identity_order_and_engine_counts(real_outputs):
    graph, rows, payload, _ = real_outputs
    engine = gate3.QueryEngine(graph)
    evidence = engine.suppliers_by_category("26.20").set_index("supplier_id")
    assert len(rows) == 10
    assert len({row["supplier_node_id"] for row in rows}) == 10
    assert len({row["inn"] for row in rows}) == 10
    previous = None
    for row in rows:
        supplier = graph.nodes["Supplier"].set_index("node_id").loc[row["supplier_node_id"]]
        assert type(row["supplier_node_id"]) is str and type(row["inn"]) is str
        assert row["inn"] == supplier["inn"] == evidence.loc[row["supplier_node_id"], "supplier_inn"]
        assert row["entity_type"] == supplier["entity_type"]
        assert gate3.identity_valid(supplier)
        source = evidence.loc[row["supplier_node_id"]]
        assert row["distinct_relevant_lot_count"] == int(source["distinct_lot_count"]) == len(row["supporting_lot_ids"])
        assert row["supporting_lot_ids"] == list(source["lot_ids"])
        assert row["relevant_okpd2_codes"] == list(source["okpd2_codes"])
        assert row["latest_relevant_procurement_date"] == max(source["publication_dates"])
        assert row["winning_lot_count"] == int(source["winning_lot_count"])
        assert row["nonwinning_record_count"] == int(source["nonwinning_record_count"])
        assert all(code == "26.20" or code.startswith("26.20.") for code in row["relevant_okpd2_codes"])
        current = (row["distinct_relevant_lot_count"], row["latest_relevant_procurement_date"])
        if previous:
            assert current[0] < previous[0] or (current[0] == previous[0] and current[1] <= previous[1])
            if current == previous:
                assert row["inn"] >= previous[2]
        previous = (*current, row["inn"])
    parsed = list(csv.DictReader(payload.decode().splitlines()))
    assert [row["inn"] for row in parsed] == [row["inn"] for row in rows]
    assert all(isinstance(row["supplier_node_id"], str) and row["inn"].isdigit() for row in parsed)


def test_selector_does_not_read_saved_results_or_external_evidence():
    source = SCRIPT.read_text()
    assert "q1_results" not in source
    for banned in ("brave", "openai", "embedding", "requests.", "httpx"):
        assert banned not in source.lower()
