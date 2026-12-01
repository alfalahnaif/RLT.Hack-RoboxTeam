"""Gate 2 tests use local CSV fixtures and the committed frozen subset only."""
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import ast

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "build" / "03_build_graph.py"
spec = importlib.util.spec_from_file_location("gate2", SCRIPT)
gate2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate2)


def encode(value):
    if value is None: return "\\N"
    if isinstance(value, bool): text = "true" if value else "false"
    elif isinstance(value, (list, dict)): text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    else: text = str(value)
    return text.replace("\\", "\\\\")


def provenance(dataset, number):
    return dict(publish_date="2024-01-01", source_sha256="a" * 64, source_row_no=number,
        source_ref={"dataset": dataset, "row_number": number}, data_quality_flags=[])


@pytest.fixture
def subset(tmp_path):
    directory = tmp_path / "input"
    directory.mkdir()
    lots = [dict(id="lot-uuid-a", lot_id="lot-a", customer_id="customer-a", customer_inn="0770708389",
        customer_kpp="001001001", customer_resolution="INN_RECORDED", platform="EM",
        start_price="123456789012345.6700", subject='Компьютеры, "серия"\nC:\\N', **provenance("notices_24_25", 1)),
        dict(id="lot-uuid-b", lot_id="lot-b", customer_id=None, customer_inn=None, customer_kpp=None,
        customer_resolution="UNRESOLVED_MISSING_INN", platform="AIS_GZ", start_price=None,
        subject="", **provenance("notices_24_25", 2))]
    lots[1]["data_quality_flags"] = ["MISSING_INN"]
    items = [dict(item_id=key, lot_id=lot_id, line_no=line, okpd2_code=code, okpd2_group="26.20",
        product_name_raw='Модель, "А"\nC:\\N', product_name_normalized=None, **provenance("items_24_25", line))
        for key, lot_id, line, code in [("item-a", "lot-a", 1, "26.20.11.110"),
            ("item-b", "lot-a", 2, "26.20.11.120"), ("item-c", "lot-b", 1, "26.20.11.110")]]
    history = [dict(id=key, lot_id=lot_id, supplier_id=supplier, supplier_inn=inn, supplier_kpp=None,
        is_winner=winner, publish_date="2024-01-01", platform="EM",
        coverage_semantics="MIXED_WINNER_NONWINNER_ROWS_OBSERVED", source_sha256="b" * 64,
        source_row_nos=[3, 7], source_refs=[{"dataset": "suppliers_24_25", "row_number": n} for n in [3, 7]],
        data_quality_flags=flags) for key, lot_id, supplier, inn, winner, flags in [
            ("history-a", "lot-a", "supplier-a", "7707083893", True, ["DUPLICATE_SUPPLIER_RELATION"]),
            ("history-b", "lot-b", "supplier-a", "7707083893", False, []),
            ("history-c", "lot-a", "supplier-b", "invalid", False, ["INVALID_INN_FORMAT"])]]
    tables = {
        "lots.csv": lots, "items.csv": items, "supplier_history.csv": history,
        "suppliers.csv": [dict(supplier_id="supplier-a", inn="7707083893", origin="ORGANIZER_DATA", data_quality_flags=[]),
            dict(supplier_id="supplier-b", inn="invalid", origin="ORGANIZER_DATA", data_quality_flags=["INVALID_INN_FORMAT"])],
        "customers.csv": [dict(customer_id="customer-a", customer_inn="0770708389", customer_kpps=["001001001"],
            source_refs=[{"lot_id": "lot-a", "source_sha256": "a" * 64, "source_ref": {"dataset": "notices_24_25", "row_number": 1}}])],
        "okpd2_categories.csv": [dict(category_id="okpd2:" + code, okpd2_code=code, okpd2_group="26.20", is_scope_group=code == "26.20")
            for code in ["26.20", "26.20.11.110", "26.20.11.120"]],
    }
    files = {}
    for name, rows in tables.items():
        with (directory / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows({key: encode(value) for key, value in row.items()} for row in rows)
        files[name] = {"sha256": gate2.digest((directory / name).read_bytes()), "row_count": len(rows)}
    (directory / "README.md").write_text("Synthetic Gate 1 fixture\n", encoding="utf-8")
    files["README.md"] = {"sha256": gate2.digest((directory / "README.md").read_bytes()), "row_count": 1}
    files["manifest.json"] = {"sha256": None, "row_count": 1}
    manifest = {"gate": 1, "selected_prefix": "26.20", "files": files,
        "history_window": {"start": "2024-01-01", "end_inclusive": "2025-12-31", "end_exclusive": "2026-01-01"},
        "normalization_version": "1.0.0", "ingestion_deliveries": [], "known_data_quality_limitations": []}
    (directory / "manifest.json").write_text(json.dumps(manifest, sort_keys=True) + "\n")
    checksum = gate2.digest((directory / "manifest.json").read_bytes())
    return directory, checksum


@pytest.fixture
def source(subset):
    directory, checksum = subset
    return gate2.load_verified_subset(directory, trusted_manifest_sha256=checksum)


def test_exact_fixture_counts_and_original_ids(source):
    graph = gate2.build_graph(source)
    stats = gate2.statistics(graph, source)
    assert stats["node_counts"] == {"Supplier": 2, "Customer": 1, "ProcurementLot": 2, "ProcurementItem": 3, "OKPD2Category": 3}
    assert stats["relationship_counts"] == {"PUBLISHED": 1, "CONTAINS": 3, "CLASSIFIED_AS": 3, "PARTICIPATED_IN": 3}
    assert stats["total_nodes"] == 11 and stats["total_relationships"] == 10
    assert {r["node_id"] for r in graph["nodes"]["ProcurementLot"]} == {"lot-uuid-a", "lot-uuid-b"}
    assert {r["lot_id"] for r in graph["nodes"]["ProcurementLot"]} == {"lot-a", "lot-b"}
    assert {r["node_id"] for r in graph["nodes"]["OKPD2Category"]} == {"okpd2:26.20", "okpd2:26.20.11.110", "okpd2:26.20.11.120"}
    assert stats["isolated_nodes_by_type"]["OKPD2Category"] == 1  # group index, not an orphan reference


def test_provenance_and_all_canonical_properties_are_preserved(source):
    graph = gate2.build_graph(source)
    original = {row["id"]: row for row in source["tables"]["supplier_history.csv"]["rows"]}
    for edge in graph["edges"]["PARTICIPATED_IN"]:
        assert {key: edge[key] for key in original[edge["edge_id"]]} == original[edge["edge_id"]]
        assert edge["edge_id"] == edge["id"]
    assert {r["is_winner"] for r in graph["edges"]["PARTICIPATED_IN"]} == {"true", "false"}
    assert json.loads(gate2.decode(graph["edges"]["PARTICIPATED_IN"][0]["source_refs"])) == [
        {"dataset": "suppliers_24_25", "row_number": 3}, {"dataset": "suppliers_24_25", "row_number": 7}]
    assert graph["nodes"]["ProcurementLot"][0]["start_price"] == "123456789012345.6700"
    assert gate2.decode(graph["nodes"]["ProcurementItem"][0]["product_name_raw"]) == 'Модель, "А"\nC:\\N'
    assert gate2.statistics(graph, source)["flagged_supplier_nodes"] == 1


def test_unresolved_customers_do_not_create_nodes_or_edges(source):
    graph = gate2.build_graph(source)
    assert [row["node_id"] for row in graph["nodes"]["Customer"]] == ["customer-a"]
    assert {row["target_id"] for row in graph["edges"]["PUBLISHED"]} == {"lot-uuid-a"}
    assert gate2.statistics(graph, source)["unresolved_customer_lots"] == 1
    assert set(graph["edges"]) == {"PUBLISHED", "CONTAINS", "CLASSIFIED_AS", "PARTICIPATED_IN"}


@pytest.mark.parametrize("mode", ["duplicate_node", "cross_type_id", "missing_endpoint", "wrong_endpoint_type",
    "wrong_type_metadata", "unrequested_relationship", "duplicate_edge", "altered_provenance", "altered_property", "missing_edge"])
def test_invalid_graphs_are_rejected(source, mode):
    graph = gate2.build_graph(source)
    if mode == "duplicate_node": graph["nodes"]["Supplier"].append(dict(graph["nodes"]["Supplier"][0]))
    elif mode == "cross_type_id": graph["nodes"]["Supplier"][0]["node_id"] = "item-a"
    elif mode == "missing_endpoint": graph["edges"]["CONTAINS"][0]["target_id"] = "absent"
    elif mode == "wrong_endpoint_type": graph["edges"]["CONTAINS"][0]["target_id"] = "supplier-a"
    elif mode == "wrong_type_metadata": graph["edges"]["CONTAINS"][0]["target_type"] = "Supplier"
    elif mode == "unrequested_relationship": graph["edges"]["SUPPLIES_ITEM"] = []
    elif mode == "duplicate_edge": graph["edges"]["CONTAINS"][1]["edge_id"] = graph["edges"]["CONTAINS"][0]["edge_id"]
    elif mode == "altered_provenance": graph["edges"]["PARTICIPATED_IN"][0]["source_refs"] = "[]"
    elif mode == "altered_property": graph["nodes"]["ProcurementItem"][0]["product_name_raw"] = "invented"
    elif mode == "missing_edge": graph["edges"]["PARTICIPATED_IN"].pop()
    with pytest.raises(gate2.GraphError): gate2.validate_graph(graph, source)


@pytest.mark.parametrize("mode", ["duplicate_source_id", "item_lot", "history_lot", "history_supplier", "customer",
    "category", "category_id", "supplier_inn", "fake_customer", "unreferenced_customer"])
def test_source_orphan_and_identity_errors_are_rejected(source, mode):
    tables = source["tables"]
    if mode == "duplicate_source_id": tables["suppliers.csv"]["rows"].append(dict(tables["suppliers.csv"]["rows"][0]))
    elif mode == "item_lot": tables["items.csv"]["rows"][0]["lot_id"] = "missing"
    elif mode == "history_lot": tables["supplier_history.csv"]["rows"][0]["lot_id"] = "missing"
    elif mode == "history_supplier": tables["supplier_history.csv"]["rows"][0]["supplier_id"] = "missing"
    elif mode == "customer": tables["customers.csv"]["rows"] = []
    elif mode == "category": tables["items.csv"]["rows"][0]["okpd2_code"] = "26.20.99.999"
    elif mode == "category_id": tables["okpd2_categories.csv"]["rows"][0]["category_id"] = "new-id"
    elif mode == "supplier_inn": tables["supplier_history.csv"]["rows"][0]["supplier_inn"] = "different"
    elif mode == "fake_customer": tables["lots.csv"]["rows"][1]["customer_id"] = "fabricated"
    elif mode == "unreferenced_customer": tables["customers.csv"]["rows"].append({"customer_id": "extra", "customer_inn": "unused"})
    with pytest.raises(gate2.GraphError): gate2.build_graph(source)


@pytest.mark.parametrize("filename", sorted(gate2.INPUT_FILES))
def test_every_input_including_manifest_is_hashed_before_construction(subset, monkeypatch, tmp_path, capsys, filename):
    directory, checksum = subset
    monkeypatch.setattr(gate2, "FROZEN_MANIFEST_SHA256", checksum)
    with (directory / filename).open("ab") as handle: handle.write(b"\n")
    def forbidden(*args): raise AssertionError("graph construction started before all hashes were verified")
    monkeypatch.setattr(gate2, "build_graph", forbidden)
    output = tmp_path / "graph"
    assert gate2.main(["--input-dir", str(directory), "--output-dir", str(output)]) == 2
    expected = "frozen commit hash" if filename == "manifest.json" else f"Input SHA-256 mismatch: {filename}"
    assert expected in capsys.readouterr().err
    assert not output.exists()


def test_unfrozen_manifest_cannot_be_used_by_default(subset):
    directory, _ = subset
    with pytest.raises(gate2.GraphError, match="frozen commit hash"):
        gate2.load_verified_subset(directory)


def test_manifest_counts_are_checked_after_hashes(subset):
    directory, _ = subset
    manifest = json.loads((directory / "manifest.json").read_text())
    manifest["files"]["items.csv"]["row_count"] += 1
    (directory / "manifest.json").write_text(json.dumps(manifest))
    checksum = gate2.digest((directory / "manifest.json").read_bytes())
    with pytest.raises(gate2.GraphError, match="row-count"):
        gate2.load_verified_subset(directory, trusted_manifest_sha256=checksum)


def test_reordered_in_memory_records_and_reruns_produce_identical_files(source, tmp_path):
    output = tmp_path / "graph"
    graph = gate2.build_graph(source)
    first = gate2.write_graph(source, graph, output)
    before = {p.name: p.read_bytes() for p in output.iterdir()}
    for table in source["tables"].values(): table["rows"].reverse()
    second = gate2.write_graph(source, gate2.build_graph(source), output)
    assert first == second
    assert before == {p.name: p.read_bytes() for p in output.iterdir()}
    assert not list(output.parent.glob(".gate2-*"))
    assert gate2.validate_graph_files(output, source)["graph_sha256"] == first["graph_sha256"]


def test_failed_rebuild_preserves_previous_output(subset, source, monkeypatch, tmp_path):
    directory, checksum = subset
    output = tmp_path / "graph"
    gate2.write_graph(source, gate2.build_graph(source), output)
    before = {p.name: p.read_bytes() for p in output.iterdir()}
    monkeypatch.setattr(gate2, "FROZEN_MANIFEST_SHA256", checksum)
    with (directory / "suppliers.csv").open("ab") as handle: handle.write(b"changed")
    assert gate2.main(["--input-dir", str(directory), "--output-dir", str(output)]) == 2
    assert before == {p.name: p.read_bytes() for p in output.iterdir()}


@pytest.mark.parametrize("output_relative", ["input/graph", "input", "."])
def test_output_cannot_overlap_or_replace_input(subset, monkeypatch, tmp_path, output_relative):
    directory, checksum = subset
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    monkeypatch.setattr(gate2, "FROZEN_MANIFEST_SHA256", checksum)
    assert gate2.main(["--input-dir", str(directory), "--output-dir", str(tmp_path / output_relative)]) == 2
    assert before == {p.name: p.read_bytes() for p in directory.iterdir()}


@pytest.mark.parametrize("mode", ["payload", "count", "hash", "columns", "endpoint_schema"])
def test_output_count_or_hash_tampering_is_detected(source, tmp_path, mode):
    output = tmp_path / "graph"
    gate2.write_graph(source, gate2.build_graph(source), output)
    if mode == "payload":
        with (output / "edges_contains.csv").open("ab") as handle: handle.write(b"changed")
    else:
        path = output / "graph_manifest.json"
        manifest = json.loads(path.read_text())
        if mode == "count": manifest["files"]["edges_contains.csv"]["row_count"] += 1
        elif mode == "hash": manifest["graph_sha256"] = "0" * 64
        elif mode == "columns": manifest["columns"]["edges_contains.csv"] = ["wrong"]
        elif mode == "endpoint_schema": manifest["allowed_relationship_endpoints"]["CONTAINS"] = ["Supplier", "ProcurementItem"]
        path.write_text(json.dumps(manifest))
    with pytest.raises(gate2.GraphError): gate2.validate_graph_files(output, source)


def test_only_standard_library_is_imported_and_no_database_or_http_code_exists():
    tree = ast.parse(SCRIPT.read_text())
    imports = {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    imports |= {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    assert imports <= {"__future__", "argparse", "csv", "hashlib", "io", "json", "pathlib", "sys", "tempfile"}


def test_cli_success_and_no_input_changes(subset, monkeypatch, tmp_path, capsys):
    directory, checksum = subset
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    monkeypatch.setattr(gate2, "FROZEN_MANIFEST_SHA256", checksum)
    output = tmp_path / "graph"
    assert gate2.main(["--input-dir", str(directory), "--output-dir", str(output)]) == 0
    assert "11 nodes; 10 relationships" in capsys.readouterr().out
    assert before == {p.name: p.read_bytes() for p in directory.iterdir()}
    assert {p.name for p in output.iterdir()} == gate2.OUTPUT_FILES


def test_real_frozen_subset_exact_counts_and_hash(tmp_path):
    directory = gate2.TASK / "data" / "subset"
    source = gate2.load_verified_subset(directory)
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()}
    graph = gate2.build_graph(source)
    stats = gate2.statistics(graph, source)
    assert stats["node_counts"] == {"Supplier": 2887, "Customer": 2544, "ProcurementLot": 19938,
        "ProcurementItem": 53517, "OKPD2Category": 118}
    assert stats["relationship_counts"] == {"PUBLISHED": 19712, "CONTAINS": 53517,
        "CLASSIFIED_AS": 53517, "PARTICIPATED_IN": 51685}
    assert stats["total_nodes"] == 79004 and stats["total_relationships"] == 178431
    assert stats["unresolved_customer_lots"] == 226 and stats["flagged_supplier_nodes"] == 1
    manifest = gate2.write_graph(source, graph, tmp_path / "real-graph")
    assert manifest["graph_sha256"] == "34421f191566be599d1528769e434f3b583250cbed9265c23462a8862e9fe1e7"
    assert before == {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.iterdir()}
