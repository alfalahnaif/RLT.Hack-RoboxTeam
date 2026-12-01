#!/usr/bin/env python3
"""Gate 2 only: construct CSV graph artifacts from the frozen, verified Gate 1 files."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile

TASK = Path(__file__).resolve().parents[1]
FROZEN_COMMIT = "3845787b59d79a45c622726b6b6c39e6c51904b7"
FROZEN_MANIFEST_SHA256 = "46439e6d2c6a6b0cce55eefac63a1329c0309f7469b3bdf0b03b5e84128ab70b"
FORMAT_VERSION = "1.0.0"
NULL = "\\N"
NODES = {
    "Supplier": ("suppliers.csv", "supplier_id", "nodes_suppliers.csv"),
    "Customer": ("customers.csv", "customer_id", "nodes_customers.csv"),
    "ProcurementLot": ("lots.csv", "id", "nodes_procurement_lots.csv"),
    "ProcurementItem": ("items.csv", "item_id", "nodes_procurement_items.csv"),
    "OKPD2Category": ("okpd2_categories.csv", "category_id", "nodes_okpd2_categories.csv"),
}
EDGES = {
    "PUBLISHED": ("Customer", "ProcurementLot", "edges_published.csv"),
    "CONTAINS": ("ProcurementLot", "ProcurementItem", "edges_contains.csv"),
    "CLASSIFIED_AS": ("ProcurementItem", "OKPD2Category", "edges_classified_as.csv"),
    "PARTICIPATED_IN": ("Supplier", "ProcurementLot", "edges_participated_in.csv"),
}
PROVENANCE = ["publish_date", "source_sha256", "source_row_no", "source_ref", "data_quality_flags"]
EDGE_PROPERTIES = {
    "PUBLISHED": ["lot_id", "customer_inn", "customer_kpp", "customer_resolution", "platform", *PROVENANCE],
    "CONTAINS": ["lot_id", "item_id", "line_no", *PROVENANCE],
    "CLASSIFIED_AS": ["lot_id", "item_id", "okpd2_code", "okpd2_group", *PROVENANCE],
}
HISTORY_REQUIRED = {"id", "lot_id", "supplier_id", "supplier_inn", "supplier_kpp", "is_winner",
                    "publish_date", "platform", "coverage_semantics", "source_refs", "source_sha256",
                    "source_row_nos", "data_quality_flags"}
REQUIRED = {
    "suppliers.csv": {"supplier_id", "inn", "data_quality_flags"},
    "customers.csv": {"customer_id", "customer_inn"},
    "lots.csv": {"id", "lot_id", "customer_id", *EDGE_PROPERTIES["PUBLISHED"]},
    "items.csv": {"item_id", "lot_id", *EDGE_PROPERTIES["CLASSIFIED_AS"], *EDGE_PROPERTIES["CONTAINS"]},
    "okpd2_categories.csv": {"category_id", "okpd2_code", "okpd2_group", "is_scope_group"},
    "supplier_history.csv": HISTORY_REQUIRED,
}
INPUT_FILES = set(REQUIRED) | {"README.md", "manifest.json"}
NODE_META = ["node_id", "node_type"]
EDGE_META = ["edge_id", "relationship_type", "source_id", "source_type", "target_id", "target_type"]
CSV_FILES = {spec[2] for spec in NODES.values()} | {spec[2] for spec in EDGES.values()}
PAYLOAD_FILES = CSV_FILES | {"README.md", "graph_statistics.md"}
OUTPUT_FILES = PAYLOAD_FILES | {"graph_manifest.json"}


class GraphError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise GraphError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def decode(value):
    return None if value == NULL else value.replace("\\\\", "\\")


def value(row, key):
    return decode(row[key])


def parse_csv(raw, name):
    text = raw.decode("utf-8")
    require(not text.startswith("\ufeff"), f"Unexpected BOM: {name}")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    fields = reader.fieldnames
    require(fields and len(fields) == len(set(fields)), f"Missing/duplicate CSV columns: {name}")
    rows = list(reader)
    require(all(None not in row and all(v is not None for v in row.values()) for row in rows), f"Malformed CSV row: {name}")
    return {"fields": fields, "rows": rows}


def load_verified_subset(directory, *, trusted_manifest_sha256=FROZEN_MANIFEST_SHA256):
    """Pin the manifest, then verify every payload before parsing any graph records.

    Verified bytes are retained for parsing, so a later file change cannot alter
    this build. The CLI never provides a way to replace the frozen trust anchor.
    """
    require(directory.is_dir(), "Frozen subset directory is unavailable")
    require({p.name for p in directory.iterdir()} == INPUT_FILES, "Frozen subset file set differs from Gate 1")
    require(all((directory / name).is_file() and not (directory / name).is_symlink() for name in INPUT_FILES), "Subset must contain regular committed files")
    manifest_raw = (directory / "manifest.json").read_bytes()
    require(digest(manifest_raw) == trusted_manifest_sha256, "Gate 1 manifest differs from its frozen commit hash")
    manifest = json.loads(manifest_raw)
    require(manifest["gate"] == 1 and manifest["selected_prefix"] == "26.20", "Unexpected Gate 1 scope")
    require(manifest["history_window"] == {"start": "2024-01-01", "end_inclusive": "2025-12-31", "end_exclusive": "2026-01-01"}, "Unexpected history window")
    require(set(manifest["files"]) == INPUT_FILES, "Input manifest file set mismatch")
    blobs, verified = {}, {}
    for name in sorted(INPUT_FILES - {"manifest.json"}):
        raw = (directory / name).read_bytes()
        checksum = digest(raw)
        require(checksum == manifest["files"][name]["sha256"], f"Input SHA-256 mismatch: {name}")
        blobs[name] = raw
        verified[name] = {"sha256": checksum, "row_count": manifest["files"][name]["row_count"]}
    tables = {}
    for name in sorted(REQUIRED):
        table = parse_csv(blobs[name], name)
        require(REQUIRED[name] <= set(table["fields"]), f"Missing canonical fields: {name}")
        require(not (set(NODE_META + EDGE_META) & set(table["fields"])), f"Reserved graph column in input: {name}")
        require(len(table["rows"]) == verified[name]["row_count"], f"Input row-count mismatch: {name}")
        tables[name] = table
    require(len(blobs["README.md"].decode("utf-8").splitlines()) == verified["README.md"]["row_count"], "Input README row-count mismatch")
    require(manifest["files"]["manifest.json"]["row_count"] == 1, "Input manifest document count mismatch")
    verified["manifest.json"] = {"sha256": digest(manifest_raw), "row_count": 1}
    return {"tables": tables, "manifest": manifest, "verified_inputs": verified}


def index_rows(rows, field, description):
    result = {}
    for row in rows:
        key = value(row, field)
        require(key is not None and key != "" and key not in result, f"Missing/duplicate {description}")
        result[key] = row
    return result


def derived_edge_id(relationship, source_id, target_id):
    return "edge:" + digest(canonical_json([relationship, source_id, target_id]).encode("utf-8"))


def graph_schemas(source):
    fields = {spec[2]: NODE_META + source["tables"][spec[0]]["fields"] for spec in NODES.values()}
    fields.update({spec[2]: EDGE_META + (source["tables"]["supplier_history.csv"]["fields"]
        if kind == "PARTICIPATED_IN" else EDGE_PROPERTIES[kind]) for kind, spec in EDGES.items()})
    return fields


def build_graph(source):
    tables = source["tables"]
    graph = {"nodes": {}, "edges": {kind: [] for kind in EDGES}, "fields": graph_schemas(source)}
    for kind, (filename, stable_id, _) in NODES.items():
        graph["nodes"][kind] = [{"node_id": row[stable_id], "node_type": kind, **row} for row in tables[filename]["rows"]]
    lots = index_rows(tables["lots.csv"]["rows"], "lot_id", "lot_id")
    categories = index_rows(tables["okpd2_categories.csv"]["rows"], "okpd2_code", "category code")

    def add(kind, start, end, row):
        start_type, end_type, _ = EDGES[kind]
        properties = dict(row) if kind == "PARTICIPATED_IN" else {key: row[key] for key in EDGE_PROPERTIES[kind]}
        graph["edges"][kind].append({"edge_id": row["id"] if kind == "PARTICIPATED_IN" else derived_edge_id(kind, decode(start), decode(end)),
            "relationship_type": kind, "source_id": start, "source_type": start_type,
            "target_id": end, "target_type": end_type, **properties})

    for row in tables["lots.csv"]["rows"]:
        if value(row, "customer_id") is not None:
            add("PUBLISHED", row["customer_id"], row["id"], row)
    for row in tables["items.csv"]["rows"]:
        require(value(row, "lot_id") in lots, "Item references an absent lot")
        require(value(row, "okpd2_code") in categories, "Item references an absent category")
        add("CONTAINS", lots[value(row, "lot_id")]["id"], row["item_id"], row)
        add("CLASSIFIED_AS", row["item_id"], categories[value(row, "okpd2_code")]["category_id"], row)
    for row in tables["supplier_history.csv"]["rows"]:
        require(value(row, "lot_id") in lots, "History references an absent lot")
        add("PARTICIPATED_IN", row["supplier_id"], lots[value(row, "lot_id")]["id"], row)
    for collection, key in ((graph["nodes"], "node_id"), (graph["edges"], "edge_id")):
        for rows in collection.values():
            rows.sort(key=lambda row: value(row, key))
    validate_graph(graph, source)
    return graph


def validate_graph(graph, source):
    require(set(graph["nodes"]) == set(NODES) and set(graph["edges"]) == set(EDGES), "Unexpected node/relationship types")
    tables = source["tables"]
    node_index, typed = {}, {}
    require(graph["fields"] == graph_schemas(source), "Graph column schema mismatch")
    for kind, (filename, stable_id, _) in NODES.items():
        expected = index_rows(tables[filename]["rows"], stable_id, kind + " stable ID")
        rows = graph["nodes"][kind]
        actual = index_rows(rows, "node_id", kind + " node ID")
        require(set(actual) == set(expected), f"Node coverage mismatch: {kind}")
        require(list(actual) == sorted(actual), f"Unsorted nodes: {kind}")
        for key, row in actual.items():
            require(key not in node_index, "Stable node ID reused across types")
            require(row == {"node_id": expected[key][stable_id], "node_type": kind, **expected[key]}, f"Canonical node properties changed: {kind}")
            node_index[key] = kind
        typed[kind] = expected
    lots = index_rows(tables["lots.csv"]["rows"], "lot_id", "lot_id")
    items = typed["ProcurementItem"]
    history = index_rows(tables["supplier_history.csv"]["rows"], "id", "history ID")
    categories = index_rows(tables["okpd2_categories.csv"]["rows"], "okpd2_code", "category code")
    for code, row in categories.items():
        require(value(row, "category_id") == "okpd2:" + code and value(row, "okpd2_group") == "26.20", "Committed category ID/group mismatch")
    referenced_customers = set()
    for row in lots.values():
        customer = value(row, "customer_id")
        if customer is None:
            require(value(row, "customer_inn") in (None, "") and value(row, "customer_resolution") == "UNRESOLVED_MISSING_INN", "Unresolved customer state is inconsistent")
        else:
            require(customer in typed["Customer"] and value(typed["Customer"][customer], "customer_inn") == value(row, "customer_inn"), "Orphan/mismatched customer reference")
            require(value(row, "customer_resolution") == "INN_RECORDED", "Recorded customer state is inconsistent")
            referenced_customers.add(customer)
    require(referenced_customers == set(typed["Customer"]), "Customer node lacks a committed lot reference")
    require({value(row, "lot_id") for row in items.values()} == set(lots), "Lot/item reference coverage mismatch")
    require(all(value(row, "okpd2_group") == "26.20" for row in items.values()), "Item outside frozen group")
    require(set(categories) == {value(row, key) for row in items.values() for key in ("okpd2_code", "okpd2_group")}, "Category reference coverage mismatch")
    require({value(row, "supplier_id") for row in history.values()} == set(typed["Supplier"]), "Supplier reference coverage mismatch")
    expected_counts = {"PUBLISHED": sum(value(row, "customer_id") is not None for row in lots.values()),
        "CONTAINS": len(items), "CLASSIFIED_AS": len(items), "PARTICIPATED_IN": len(history)}
    edge_ids, semantic_edges = set(), set()
    for kind, rows in graph["edges"].items():
        require(len(rows) == expected_counts[kind], f"Relationship count mismatch: {kind}")
        require([value(row, "edge_id") for row in rows] == sorted(value(row, "edge_id") for row in rows), f"Unsorted relationships: {kind}")
        for row in rows:
            start, end, edge_id = (value(row, key) for key in ("source_id", "target_id", "edge_id"))
            require(edge_id and edge_id not in edge_ids, "Missing/duplicate relationship ID")
            edge_ids.add(edge_id)
            require(start in node_index and end in node_index, "Orphan relationship endpoint")
            require((node_index[start], node_index[end]) == EDGES[kind][:2], "Relationship endpoint types are not allowed")
            require((row["source_type"], row["target_type"]) == EDGES[kind][:2] and row["relationship_type"] == kind, "Relationship type metadata mismatch")
            semantic = (kind, start, end)
            require(semantic not in semantic_edges, "Duplicate semantic relationship")
            semantic_edges.add(semantic)
            if kind == "PARTICIPATED_IN":
                require(edge_id in history, "Relationship lacks its canonical history ID")
                original = history[edge_id]
                require(value(original, "is_winner") in ("true", "false"), "Invalid canonical winner value")
                require(value(original, "supplier_inn") == value(typed["Supplier"][start], "inn"), "History/supplier identity mismatch")
                expected_start, expected_end = original["supplier_id"], lots[value(original, "lot_id")]["id"]
                properties = dict(original)
            elif kind == "PUBLISHED":
                require(value(row, "lot_id") in lots, "PUBLISHED lacks its canonical lot")
                original = lots[value(row, "lot_id")]
                expected_start, expected_end = original["customer_id"], original["id"]
                properties = {key: original[key] for key in EDGE_PROPERTIES[kind]}
            else:
                require(value(row, "item_id") in items, "Relationship lacks its canonical item")
                original = items[value(row, "item_id")]
                if kind == "CONTAINS":
                    expected_start, expected_end = lots[value(original, "lot_id")]["id"], original["item_id"]
                else:
                    expected_start, expected_end = original["item_id"], categories[value(original, "okpd2_code")]["category_id"]
                properties = {key: original[key] for key in EDGE_PROPERTIES[kind]}
            require(row == {"edge_id": original["id"] if kind == "PARTICIPATED_IN" else derived_edge_id(kind, decode(expected_start), decode(expected_end)),
                "relationship_type": kind, "source_id": expected_start, "source_type": EDGES[kind][0],
                "target_id": expected_end, "target_type": EDGES[kind][1], **properties}, "Relationship mapping/provenance changed")
    return expected_counts


def statistics(graph, source):
    incidence = {value(row, "node_id"): 0 for rows in graph["nodes"].values() for row in rows}
    for rows in graph["edges"].values():
        for row in rows:
            incidence[value(row, "source_id")] += 1
            incidence[value(row, "target_id")] += 1
    history = source["tables"]["supplier_history.csv"]["rows"]
    return {
        "node_counts": {kind: len(rows) for kind, rows in graph["nodes"].items()},
        "relationship_counts": {kind: len(rows) for kind, rows in graph["edges"].items()},
        "total_nodes": len(incidence), "total_relationships": sum(len(rows) for rows in graph["edges"].values()),
        "unresolved_customer_lots": sum(value(row, "customer_id") is None for row in source["tables"]["lots.csv"]["rows"]),
        "observed_winner_relations": sum(value(row, "is_winner") == "true" for row in history),
        "observed_nonwinner_relations": sum(value(row, "is_winner") == "false" for row in history),
        "flagged_supplier_nodes": sum(bool(json.loads(value(row, "data_quality_flags"))) for row in source["tables"]["suppliers.csv"]["rows"]),
        "isolated_nodes_by_type": {kind: sum(incidence[value(row, "node_id")] == 0 for row in rows) for kind, rows in graph["nodes"].items()},
    }


def graph_hash(csv_info, input_manifest_sha256):
    payload = {"graph_format_version": FORMAT_VERSION, "input_manifest_sha256": input_manifest_sha256,
               "csv_files": {name: {"sha256": info["sha256"], "row_count": info["row_count"]} for name, info in sorted(csv_info.items())}}
    return digest(canonical_json(payload).encode("utf-8"))


def csv_tables(graph):
    return {**{spec[2]: graph["nodes"][kind] for kind, spec in NODES.items()},
            **{spec[2]: graph["edges"][kind] for kind, spec in EDGES.items()}}


def report(stats, checksum):
    lines = ["# Gate 2 graph statistics", "", f"Frozen Gate 1 commit: `{FROZEN_COMMIT}`.", "",
             f"Graph SHA-256: `{checksum}`.", "", "## Nodes", "", "| Type | Count |", "|---|---:|"]
    lines += [f"| {kind} | {count} |" for kind, count in stats["node_counts"].items()]
    lines += ["", "## Relationships", "", "| Type | Count |", "|---|---:|"]
    lines += [f"| {kind} | {count} |" for kind, count in stats["relationship_counts"].items()]
    lines += ["", f"Total: {stats['total_nodes']} nodes; {stats['total_relationships']} relationships.", "",
              f"Unresolved customer lots: {stats['unresolved_customer_lots']}; these have no PUBLISHED edge.",
              f"Observed winner/non-winner relations: {stats['observed_winner_relations']}/{stats['observed_nonwinner_relations']}.",
              f"Flagged supplier nodes retained: {stats['flagged_supplier_nodes']}.", "",
              "Isolated nodes by type: " + canonical_json(stats["isolated_nodes_by_type"]), "",
              "A referenced group category may be an index-only node when no item is classified directly at group depth. "
              "No unrequested category hierarchy edges are added.", "",
              "All canonical node IDs/properties and history IDs/provenance are retained. "
              "Supplier-to-item relationships and fulfilled-delivery claims are not inferred. "
              "Platform coverage limitations and invalid identifiers remain as documented in the frozen input.", ""]
    return "\n".join(lines)


def readme():
    lines = ["# Task 1 — Gate 2 graph artifacts", "", "Owner: Marwan M. Al-Falah.", "",
        f"Input is exclusively the committed real Gate 1 subset from `{FROZEN_COMMIT}`. "
        f"Its manifest is pinned by SHA-256 `{FROZEN_MANIFEST_SHA256}`; every payload hash and count "
        "is checked before construction. No database, websites, enrichment, LLMs or Task 2 data are used.", "",
        "## Import-ready file contract", "",
        "These are portable node/relationship CSV projections. No Neo4j connection/import or query is implemented. "
        "Load nodes keyed by node_id with node_type; load relationships by edge_id using source_id/target_id "
        "and their types. All files have headers, UTF-8 without BOM, standard comma CSV quoting and LF record endings.", "",
        "Every original node CSV property column is retained. ProcurementLot node_id is the existing canonical "
        "lot UUID (id); the original lot_id remains a property and is used to resolve input references. "
        "Supplier/Customer/ProcurementItem IDs are their committed stable IDs. Category IDs are the unchanged "
        "committed okpd2:<code> values, including the group index entry.", "",
        "Input property cells are copied without reinterpreting prices, identifiers, flags or source JSON. "
        "Gate 1's cell encoding is preserved: the exact cell \\N is null; otherwise decode doubled backslashes "
        "before parsing JSON arrays/objects. Empty strings stay empty; JSON, dates, booleans and Decimal text "
        "retain their Gate 1 representation. Use a CSV parser for embedded newlines.", "",
        "## Nodes", ""]
    lines += [f"- `{spec[2]}`: {kind}; node_id from `{spec[1]}` in `{spec[0]}`." for kind, spec in NODES.items()]
    lines += ["", "## Relationships", ""]
    lines += [f"- `{spec[2]}`: ({spec[0]})-[:{kind}]->({spec[1]})." for kind, spec in EDGES.items()]
    lines += ["", "PUBLISHED exists once per resolved lot; missing customer_id creates neither a node nor an edge. "
        "CONTAINS and CLASSIFIED_AS each exist once per item, linked to its recorded lot and exact code. "
        "PARTICIPATED_IN exists once per canonical history row, using its existing id as edge_id and retaining "
        "every history property: is_winner, publish_date, platform, coverage_semantics, supplier INN/KPP, "
        "source_refs, source_sha256, source_row_nos and quality flags. Winners and non-winners remain distinct observations.", "",
        "Other edge IDs are edge: + SHA-256 of compact, sorted-key UTF-8 JSON [relationship_type, source_id, target_id]. "
        "Their provenance comes from the corresponding lot or item. No supplier-to-item, customer-to-supplier, "
        "or category hierarchy relationship is inferred. Nodes and edges are sorted by decoded stable ID.", "",
        "## Validation and hashes", "",
        "graph_manifest.json records the frozen commit, all verified input hashes (including the manifest's pinned hash), "
        "output schemas/counts/hashes, allowed endpoint types, data limitations, statistics and validation results. "
        "graph_statistics.md is the human-readable count/hash report. The graph hash is SHA-256 of compact sorted-key "
        "UTF-8 JSON containing graph_format_version, input_manifest_sha256 and csv_files; csv_files maps each of "
        "the nine sorted CSV filenames to its sha256 and row_count. Documentation and the graph manifest are excluded "
        "from that content hash to avoid self-reference. The manifest hashes every output payload except itself.", "",
        "Checks enforce canonical node identity/property preservation, unique node/edge IDs, exact cardinalities, "
        "valid endpoint IDs/types, no orphan references, canonical relationship provenance, unresolved-customer behavior, "
        "and deterministic sorting. Isolated group index nodes are retained; they do not constitute orphan references.", "",
        "Build files in a sibling staging directory and verify the serialized graph before replacing a prior complete "
        "build. Refuse input/output overlap and unrelated output files. Failures do not modify the frozen subset. "
        "No timestamps, machine paths or credentials are stored.", "", "## Rebuild", "", "```sh",
        "python3 coursework/supplier_radar_kg/task1/build/03_build_graph.py", "```", "",
        "The builder uses only the Python standard library. --input-dir permits a byte-identical mirror of the frozen "
        "subset; it cannot change the trust anchor. --output-dir changes the graph destination. "
        "Gate 2 ends at these files; Neo4j import, 04_checks.py, 05_run_queries.py and Task 2 remain outside this gate.", ""]
    return "\n".join(lines)


def file_info(path):
    raw = path.read_bytes()
    return {"sha256": digest(raw), "row_count": len(parse_csv(raw, path.name)["rows"]) if path.suffix == ".csv" else len(raw.decode("utf-8").splitlines())}


def validate_graph_files(directory, source):
    require({p.name for p in directory.iterdir()} == OUTPUT_FILES, "Incomplete/unexpected graph files")
    manifest = json.loads((directory / "graph_manifest.json").read_text(encoding="utf-8"))
    require(manifest["gate"] == 2 and manifest["graph_format_version"] == FORMAT_VERSION, "Graph format/version mismatch")
    require(manifest["selected_prefix"] == source["manifest"]["selected_prefix"]
            and manifest["history_window"] == source["manifest"]["history_window"], "Graph scope mismatch")
    require(manifest["verified_inputs"] == source["verified_inputs"] and manifest["input_commit"] == FROZEN_COMMIT, "Graph input provenance mismatch")
    require(manifest["allowed_relationship_endpoints"] == {kind: list(spec[:2]) for kind, spec in EDGES.items()}, "Graph endpoint schema mismatch")
    require(manifest["ingestion_deliveries"] == source["manifest"].get("ingestion_deliveries", [])
            and manifest["normalization_version"] == source["manifest"].get("normalization_version"), "Graph canonical provenance mismatch")
    require(set(manifest["files"]) == PAYLOAD_FILES, "Graph manifest file list mismatch")
    for name in sorted(PAYLOAD_FILES):
        require(file_info(directory / name) == manifest["files"][name], f"Graph file count/hash mismatch: {name}")
    parsed = {name: parse_csv((directory / name).read_bytes(), name) for name in CSV_FILES}
    graph = {"nodes": {kind: parsed[spec[2]]["rows"] for kind, spec in NODES.items()},
             "edges": {kind: parsed[spec[2]]["rows"] for kind, spec in EDGES.items()},
             "fields": {name: table["fields"] for name, table in parsed.items()}}
    validate_graph(graph, source)
    require(manifest["columns"] == graph["fields"], "Graph manifest columns mismatch")
    stats = statistics(graph, source)
    require(manifest["statistics"] == stats and manifest["validation"]["passed"] is True, "Graph statistics/validation mismatch")
    checksum = graph_hash({name: manifest["files"][name] for name in CSV_FILES}, source["verified_inputs"]["manifest.json"]["sha256"])
    require(manifest["graph_sha256"] == checksum, "Graph content hash mismatch")
    require((directory / "graph_statistics.md").read_text(encoding="utf-8") == report(stats, checksum), "Graph statistics report mismatch")
    return manifest


def write_graph(source, graph, output):
    validate_graph(graph, source)
    require(not output.is_symlink() and (not output.exists() or output.is_dir()), "Graph output must be a directory, not a file/symlink")
    if output.exists():
        require({p.name for p in output.iterdir()} <= OUTPUT_FILES, "Refusing to replace unrelated output files")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".gate2-", dir=output.parent) as temporary:
        stage, backup = Path(temporary) / "payload", Path(temporary) / "previous"
        stage.mkdir()
        for name, rows in csv_tables(graph).items():
            with (stage / name).open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=graph["fields"][name], lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
        csv_info = {name: file_info(stage / name) for name in sorted(CSV_FILES)}
        checksum = graph_hash(csv_info, source["verified_inputs"]["manifest.json"]["sha256"])
        stats = statistics(graph, source)
        (stage / "README.md").write_text(readme(), encoding="utf-8", newline="\n")
        (stage / "graph_statistics.md").write_text(report(stats, checksum), encoding="utf-8", newline="\n")
        manifest = {"gate": 2, "graph_format_version": FORMAT_VERSION, "owner": "Marwan M. Al-Falah",
            "input_commit": FROZEN_COMMIT, "selected_prefix": source["manifest"]["selected_prefix"],
            "history_window": source["manifest"]["history_window"], "verified_inputs": source["verified_inputs"],
            "graph_sha256": checksum, "statistics": stats, "columns": graph["fields"],
            "allowed_relationship_endpoints": {kind: list(spec[:2]) for kind, spec in EDGES.items()},
            "ingestion_deliveries": source["manifest"].get("ingestion_deliveries", []),
            "normalization_version": source["manifest"].get("normalization_version"),
            "known_data_quality_limitations": source["manifest"].get("known_data_quality_limitations", []),
            "validation": {"passed": True, "checks": ["pinned_input_manifest", "all_input_hashes_and_counts",
                "node_identity_and_uniqueness", "allowed_endpoint_types", "no_orphan_references", "exact_cardinalities",
                "history_and_other_provenance", "unresolved_customers", "serialized_counts_hashes_and_sorting"]},
            "files": {name: file_info(stage / name) for name in sorted(PAYLOAD_FILES)},
            "manifest_self_hash": "Excluded; graph_sha256 covers the nine CSV payloads and input-manifest hash"}
        (stage / "graph_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")
        manifest = validate_graph_files(stage, source)
        if output.exists():
            output.rename(backup)
        try:
            stage.rename(output)
        except OSError:
            if backup.exists():
                backup.rename(output)
            raise
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=TASK / "data" / "subset")
    parser.add_argument("--output-dir", type=Path, default=TASK / "graph")
    args = parser.parse_args(argv)
    try:
        input_path, output_path = args.input_dir.resolve(), args.output_dir.resolve()
        require(not output_path.is_relative_to(input_path) and not input_path.is_relative_to(output_path), "Input and output directories must not overlap")
        source = load_verified_subset(args.input_dir, trusted_manifest_sha256=FROZEN_MANIFEST_SHA256)
        graph = build_graph(source)
        manifest = write_graph(source, graph, args.output_dir)
    except (GraphError, OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Gate 2 failed: {exc}. No graph build published.", file=sys.stderr)
        return 2
    print(f"Gate 2 complete: {manifest['statistics']['total_nodes']} nodes; "
          f"{manifest['statistics']['total_relationships']} relationships; graph SHA-256 {manifest['graph_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
