"""Read verified Gate 2 bytes, preserving Gate 1's reversible cell encoding."""
from __future__ import annotations

import csv
from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path

import pandas as pd

TASK = Path(__file__).resolve().parents[1]
GRAPH = TASK / "graph"
# Trust anchor for the committed Gate 2 manifest, never an interface statistic.
MANIFEST_SHA256 = "8aa3b1ea87499ccd9ab014f0569269d0890cd6f54cc09aea66f2416f01737c83"
NODE_FILES = {
    "Supplier": "nodes_suppliers.csv", "Customer": "nodes_customers.csv",
    "ProcurementLot": "nodes_procurement_lots.csv", "ProcurementItem": "nodes_procurement_items.csv",
    "OKPD2Category": "nodes_okpd2_categories.csv",
}
EDGE_FILES = {
    "PUBLISHED": "edges_published.csv", "PARTICIPATED_IN": "edges_participated_in.csv",
    "CONTAINS": "edges_contains.csv", "CLASSIFIED_AS": "edges_classified_as.csv",
}
ENDPOINTS = {
    "PUBLISHED": ("Customer", "ProcurementLot"), "PARTICIPATED_IN": ("Supplier", "ProcurementLot"),
    "CONTAINS": ("ProcurementLot", "ProcurementItem"), "CLASSIFIED_AS": ("ProcurementItem", "OKPD2Category"),
}
JSON_COLUMNS = {"data_quality_flags", "source_ref", "source_refs", "source_row_nos", "customer_kpps"}


class IntegrityError(ValueError):
    """The committed graph is missing, changed, or structurally inconsistent."""


def require(condition, message):
    if not condition:
        raise IntegrityError(message)


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def decode_cell(cell, column=""):
    if cell == r"\N":
        return None
    value = cell.replace("\\\\", "\\")
    return json.loads(value) if column in JSON_COLUMNS else value


def parse_csv(raw, name):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))
    fields = reader.fieldnames
    require(fields and len(fields) == len(set(fields)), f"Missing or duplicate columns: {name}")
    rows = []
    for row in reader:
        require(None not in row and all(v is not None for v in row.values()), f"Malformed CSV row: {name}")
        rows.append({key: decode_cell(value, key) for key, value in row.items()})
    return pd.DataFrame(rows, columns=fields, dtype=object)


@dataclass
class GraphData:
    manifest: dict
    nodes: dict[str, pd.DataFrame]
    edges: dict[str, pd.DataFrame]
    validation: dict
    directory: Path


def snapshot_key(directory=GRAPH):
    """Invalidate the UI resource cache when any verified input changes."""
    directory = Path(directory)
    return tuple((p.name, p.stat().st_size, p.stat().st_mtime_ns)
                 for p in sorted(directory.iterdir()) if p.is_file())


def load_graph(directory=GRAPH, *, trusted_manifest_sha256=MANIFEST_SHA256):
    directory = Path(directory)
    raw_manifest = (directory / "graph_manifest.json").read_bytes()
    require(sha256(raw_manifest) == trusted_manifest_sha256, "Graph manifest SHA-256 differs from the committed trust anchor")
    manifest = json.loads(raw_manifest)
    expected = set(NODE_FILES.values()) | set(EDGE_FILES.values())
    require(set(manifest["columns"]) == expected, "Unexpected graph CSV file set")
    blobs = {}
    # Verify every payload before parsing; retain these exact bytes to avoid a read/check race.
    for name, record in manifest["files"].items():
        require(Path(name).name == name, "Unsafe manifest path")
        raw = (directory / name).read_bytes()
        require(sha256(raw) == record["sha256"], f"SHA-256 mismatch: {name}")
        blobs[name] = raw
        if not name.endswith(".csv"):
            require(len(raw.decode("utf-8").splitlines()) == record["row_count"], f"Line-count mismatch: {name}")
    fingerprint = {"graph_format_version": manifest["graph_format_version"],
        "input_manifest_sha256": manifest["verified_inputs"]["manifest.json"]["sha256"],
        "csv_files": {name: manifest["files"][name] for name in sorted(expected)}}
    require(sha256(canonical_json(fingerprint).encode()) == manifest["graph_sha256"], "Graph content hash mismatch")
    tables = {name: parse_csv(blobs[name], name) for name in sorted(expected)}
    for name, frame in tables.items():
        require(list(frame.columns) == manifest["columns"][name], f"Column mismatch: {name}")
        require(len(frame) == manifest["files"][name]["row_count"], f"Row-count mismatch: {name}")
    nodes = {kind: tables[name] for kind, name in NODE_FILES.items()}
    edges = {kind: tables[name] for kind, name in EDGE_FILES.items()}
    all_ids, edge_ids = set(), set()
    for kind, frame in nodes.items():
        ids = frame.node_id
        require(ids.notna().all() and ids.ne("").all() and ids.is_unique, f"Invalid/duplicate node IDs: {kind}")
        require(not (all_ids & set(ids)), "Node ID appears in multiple types")
        all_ids.update(ids)
        require(frame.node_type.eq(kind).all(), f"Invalid node type: {kind}")
    for kind, frame in edges.items():
        start, end = ENDPOINTS[kind]
        ids = frame.edge_id
        require(ids.notna().all() and ids.ne("").all() and ids.is_unique, f"Invalid/duplicate edge IDs: {kind}")
        require(not (edge_ids & set(ids)), "Edge ID appears in multiple types")
        edge_ids.update(ids)
        require(frame.relationship_type.eq(kind).all(), f"Invalid relationship type: {kind}")
        require(frame.source_type.eq(start).all() and frame.target_type.eq(end).all(), f"Invalid endpoint types: {kind}")
        require(frame.source_id.isin(nodes[start].node_id).all() and frame.target_id.isin(nodes[end].node_id).all(),
                f"Orphan endpoint: {kind}")
    stats = manifest["statistics"]
    require({k: len(v) for k, v in nodes.items()} == stats["node_counts"], "Node counts differ from manifest")
    require({k: len(v) for k, v in edges.items()} == stats["relationship_counts"], "Relationship counts differ from manifest")
    require(len(all_ids) == stats["total_nodes"] and len(edge_ids) == stats["total_relationships"], "Total count mismatch")
    lots, published = nodes["ProcurementLot"], edges["PUBLISHED"]
    unresolved = lots.customer_id.isna()
    require(published.target_id.is_unique and set(published.target_id) == set(lots.loc[~unresolved, "node_id"]),
            "Customer publication coverage mismatch")
    require(int(unresolved.sum()) == stats["unresolved_customer_lots"], "Unresolved customer count mismatch")
    winners = edges["PARTICIPATED_IN"].is_winner
    require(winners.isin(["true", "false"]).all(), "Unexpected winner status")
    require(int(winners.eq("true").sum()) == stats["observed_winner_relations"] and
            int(winners.eq("false").sum()) == stats["observed_nonwinner_relations"], "Winner coverage mismatch")
    report = {"status": "passed", "manifest_sha256": sha256(raw_manifest), "graph_sha256": manifest["graph_sha256"],
        "verified_payload_files": len(blobs), "unique_node_ids": True, "unique_edge_ids": True,
        "valid_typed_endpoints": True, "no_orphan_references": True, "counts_match_manifest": True,
        "unresolved_customers_excluded_from_published": True, "manual_source_verification": "not performed",
        "generation_determinism": "Gate 2 tests rebuild into temporary directories; see test_build_graph.py"}
    return GraphData(manifest, nodes, edges, report, directory)


def display_frame(frame):
    """Arrow-safe display without destroying the internal JSON types or string IDs."""
    result = frame.copy()
    for column in result:
        result[column] = result[column].map(lambda value: canonical_json(value) if isinstance(value, (list, dict)) else value)
    return result
