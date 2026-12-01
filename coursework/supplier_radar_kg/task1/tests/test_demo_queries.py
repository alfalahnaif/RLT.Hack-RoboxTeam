"""Adversarial query semantics plus the committed real graph; no network or DB."""
import csv
import hashlib
import io
import json
from pathlib import Path
import sys

import pandas as pd
import pytest

TASK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK / "demo"))
from data_loader import (GRAPH, MANIFEST_SHA256, GraphData, IntegrityError, decode_cell,
                         display_frame, load_graph, parse_csv)
from query_engine import QueryEngine, csv_bytes, save_results


@pytest.fixture(scope="module")
def real_graph():
    return load_graph()


def frame(rows):
    return pd.DataFrame(rows, dtype=object)


@pytest.fixture
def tiny_engine(tmp_path):
    nodes = {
        "Supplier": frame([dict(node_id="s1", inn="0012345678", entity_type="LEGAL_ENTITY", data_quality_flags=[]),
                           dict(node_id="s2", inn="invalid", entity_type="UNKNOWN", data_quality_flags=["INVALID_INN"])]),
        "Customer": frame([dict(node_id="c1", customer_inn="0000000001")]),
        "ProcurementLot": frame([dict(node_id=f"l{i}", lot_id=f"lot-{i}", publish_date=f"2024-01-0{i}",
            customer_id="c1" if i < 3 else None, platform="EM", source_sha256="a"*64, source_row_no=str(i),
            source_ref={"dataset": "notices", "row_number": i}, data_quality_flags=[]) for i in [1, 2, 3]]),
        "ProcurementItem": frame([dict(node_id=f"i{i}", item_id=f"i{i}", product_name_raw='Product, "A"\nline',
            source_sha256="b"*64, source_row_no=str(i), source_ref={"dataset": "items", "row_number": i}, data_quality_flags=[])
            for i in range(1,6)]),
        "OKPD2Category": frame([dict(node_id="k"+str(i), okpd2_code=code, okpd2_group="26.20")
            for i,code in enumerate(["26.20", "26.20.11.110", "26.20.11.120"])])}
    edges = {
        "CONTAINS": frame([dict(edge_id=f"co{i}", source_id=lot, target_id=f"i{i}")
            for i,lot in enumerate(["l1", "l1", "l1", "l2", "l3"],1)]),
        "CLASSIFIED_AS": frame([dict(edge_id=f"cl{i}", source_id=f"i{i}", target_id=code)
            for i,code in enumerate(["k1", "k1", "k2", "k1", "k2"],1)]),
        "PUBLISHED": frame([dict(source_id="c1", target_id="l1"), dict(source_id="c1", target_id="l2")]),
        "PARTICIPATED_IN": frame([dict(edge_id=f"p{i}", source_id=supplier, target_id=lot, is_winner=winner,
            source_refs=[{"dataset": "history", "row_number": i}], source_row_nos=[i], source_sha256="c"*64,
            data_quality_flags=[], coverage_semantics="MIXED_WINNER_NONWINNER_ROWS_OBSERVED")
            for i,(supplier,lot,winner) in enumerate([("s1","l1","true"),("s1","l2","false"),
                                                    ("s1","l3","true"),("s2","l1","false")],1)])}
    return QueryEngine(GraphData({"selected_prefix": "26.20"}, nodes, edges, {}, tmp_path))


def test_gate1_null_json_backslashes_and_csv_quoting():
    assert decode_cell(r"\N") is None
    assert decode_cell(r"\\N") == r"\N"
    assert decode_cell("") == ""
    encoded = json.dumps({"path": "C:\\data", "quote": 'A, "B"\nC'}).replace("\\", "\\\\")
    assert decode_cell(encoded, "source_ref")["path"] == "C:\\data"
    raw = io.StringIO(newline="")
    writer = csv.writer(raw, lineterminator="\n")
    writer.writerow(["node_id", "source_ref", "product_name_raw"])
    writer.writerow(["00001", encoded, 'Name, "quoted"\nNext'])
    parsed = parse_csv(raw.getvalue().encode(), "fixture.csv")
    assert parsed.iloc[0].node_id == "00001"
    assert parsed.iloc[0].product_name_raw == 'Name, "quoted"\nNext'
    assert isinstance(parsed.iloc[0].source_ref, dict)
    assert isinstance(display_frame(parsed).iloc[0].source_ref, str)


def test_real_counts_and_manifest_verification(real_graph):
    assert hashlib.sha256((GRAPH / "graph_manifest.json").read_bytes()).hexdigest() == MANIFEST_SHA256
    assert sum(map(len, real_graph.nodes.values())) == 79004
    assert sum(map(len, real_graph.edges.values())) == 178431
    assert real_graph.validation["status"] == "passed"
    assert real_graph.manifest["statistics"]["unresolved_customer_lots"] == 226


def test_tampered_manifest_rejected(tmp_path):
    (tmp_path / "graph_manifest.json").write_text("{}")
    with pytest.raises(IntegrityError, match="manifest SHA-256"):
        load_graph(tmp_path)


def test_tampered_payload_rejected(tmp_path):
    # No 108 MB copy needed: the loader rejects the first changed payload before parsing.
    (tmp_path / "graph_manifest.json").write_bytes((GRAPH / "graph_manifest.json").read_bytes())
    (tmp_path / "README.md").write_text("tampered")
    with pytest.raises(IntegrityError, match="SHA-256 mismatch: README"):
        load_graph(tmp_path)


def test_q1_deduplicates_items_and_separates_statuses(tiny_engine):
    result = tiny_engine.suppliers_by_category().set_index("supplier_id")
    assert result.loc["s1", "distinct_lot_count"] == 3
    assert result.loc["s1", "winning_lot_count"] == 2
    assert result.loc["s1", "nonwinning_record_count"] == 1
    assert result.loc["s2", "distinct_lot_count"] == 1
    assert result.loc["s2", "nonwinning_record_count"] == 1
    assert result.loc["s1", "lot_ids"] == ["lot-1", "lot-2", "lot-3"]


def test_q2_multi_hop_and_excludes_unresolved_customers(tiny_engine):
    result = tiny_engine.supplier_customer_category()
    assert len(result) == 1
    row = result.iloc[0]
    assert (row.supplier_id, row.customer_id, row.okpd2_branch) == ("s1", "c1", "26.20")
    assert row.distinct_lot_count == 2
    assert row.winning_lot_count == 1 and row.nonwinning_record_count == 1
    assert row.lot_ids == ["lot-1", "lot-2"]
    assert tiny_engine.supplier_customer_category(min_lots=3).empty


def test_q3_distinct_lots_never_item_rows(tiny_engine):
    assert tiny_engine.repeated_supplier_evidence().supplier_id.tolist() == ["s1"]
    assert tiny_engine.repeated_supplier_evidence(supplier_id="s2").empty
    assert tiny_engine.repeated_supplier_evidence(category="26.20.11.120").iloc[0].distinct_lot_count == 2


def test_category_filter_uses_classification_properties(tiny_engine):
    result = tiny_engine.suppliers_by_category("26.20.11.110").set_index("supplier_id")
    assert result.loc["s1", "lot_ids"] == ["lot-1", "lot-2"]
    assert result.loc["s1", "okpd2_codes"] == ["26.20.11.110"]
    with pytest.raises(ValueError, match="not in the committed graph"):
        tiny_engine.suppliers_by_category("26.2")
    with pytest.raises(ValueError):
        tiny_engine.suppliers_by_category(min_lots=0)


def test_supplier_customer_filters_and_no_history_without_edge(tiny_engine):
    assert tiny_engine.suppliers_by_category(customer_id="c1").iloc[0].distinct_lot_count == 2
    assert tiny_engine.supplier_customer_category(supplier_id="s2").empty
    tiny_engine.history = tiny_engine.history.iloc[0:0]
    assert tiny_engine.suppliers_by_category().empty


def test_exact_provenance_no_supplier_item_inference(tiny_engine):
    evidence = tiny_engine.evidence("s1", "l1")
    assert evidence["participation"][0]["source_row_nos"] == [1]
    assert evidence["items"][0]["source_ref"] == {"dataset": "items", "row_number": 1}
    assert len(evidence["items"]) == 3
    assert set(tiny_engine.graph.edges) == {"PUBLISHED", "CONTAINS", "CLASSIFIED_AS", "PARTICIPATED_IN"}
    assert "delivery of each item is not established" in evidence["interpretation"]
    with pytest.raises(ValueError, match="No matching"):
        tiny_engine.evidence("s2", "l2")


def test_saved_real_answers_and_reproducibility(real_graph, tmp_path):
    summary = save_results(real_graph, tmp_path)
    expected_counts = {"q1": 2887, "q2": 7739, "q3": 1783}
    for name, count in expected_counts.items():
        payload = (tmp_path / f"{name}_results.csv").read_bytes()
        assert payload == (TASK / "results" / f"{name}_results.csv").read_bytes()
        assert summary["queries"][name]["result_rows"] == count
    assert summary["cypher_execution"] == "not executed"
    assert summary["manual_source_verification"] == "not performed"
    assert (tmp_path / "query_summary.json").read_bytes() == (TASK / "results/query_summary.json").read_bytes()


def test_result_order_independent_of_input_row_order(tiny_engine):
    expected = csv_bytes(tiny_engine.suppliers_by_category())
    tiny_engine.history = tiny_engine.history.iloc[::-1]
    tiny_engine.items = tiny_engine.items.iloc[::-1]
    assert csv_bytes(tiny_engine.suppliers_by_category()) == expected


def test_catalogue_links_only_existing_files():
    from presentation_content import catalogue
    for entry in catalogue(TASK):
        assert (TASK / entry["Path"]).is_file()
        assert "/blob/course/kg-task1-marwan/" in entry["GitHub"]


def test_app_every_chapter_and_query_controls():
    from streamlit.testing.v1 import AppTest
    chapters = ["Welcome to Supplier Radar", "Explore the Data", "Understand the Knowledge Graph",
                "Three Questions, Three Answers", "Follow the Evidence", "Data Quality and Reliability",
                "Code Catalogue and Reproducibility"]
    app = AppTest.from_file(str(TASK / "demo/app.py"), default_timeout=120).run()
    assert not app.exception
    assert app.sidebar.radio[0].options == [f"{i + 1:02d}  {title}" for i, title in enumerate(chapters)]
    assert app.sidebar.radio[0].value == 0
    assert app.title[0].value == chapters[0]
    for chapter, title in enumerate(chapters):
        if chapter:
            app.sidebar.radio[0].set_value(chapter).run()
        assert not app.exception, f"Chapter {chapter + 1}: {app.exception}"
        assert app.title[0].value == title
        visible_text = "\n".join(str(element.value) for kind in
            ["title", "header", "subheader", "markdown", "caption", "info", "warning", "code"]
            for element in app.get(kind))
        labels = "\n".join(element.label for kind in ["radio", "selectbox", "expander", "download_button"]
                           for element in app.get(kind))
        for removed_text in ["Defense Mode", "Planned speaking time", "Presentation stop", "Be ready to answer",
                             "All professor questions", "Download the complete defense script", "defense_script.md"]:
            assert removed_text not in visible_text + labels
        assert not {"Show", "Say", "Transition"} & {element.value for element in app.subheader}
        assert not app.get("progress")
    app.sidebar.radio[0].set_value(3).run()
    for query in ["Q1", "Q2", "Q3"]:
        app.radio(key="question").set_value(query).run()
        assert not app.exception
        assert app.dataframe
    app.selectbox(key="query_category").set_value("26.20.11.110").run()
    assert not app.exception
    app.number_input(key="min_Q3").set_value(100000).run()
    assert not app.exception
    assert "0 suppliers" in app.success[0].value
