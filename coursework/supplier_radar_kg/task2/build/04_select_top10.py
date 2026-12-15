#!/usr/bin/env python3
"""Gate 3: freeze ten suppliers from verified Task 1 category 26.20 evidence.

The ranking uses the Task 1 query engine. It does not search the web, read
websites, or call a language model.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
DEMO = ROOT / "coursework" / "supplier_radar_kg" / "task1" / "demo"
sys.path.insert(0, str(DEMO))
sys.path.insert(0, str(ROOT / "backend"))
from app.shared.normalize import NORMALIZATION_VERSION, normalize_inn  # noqa: E402
from data_loader import MANIFEST_SHA256, load_graph, sha256  # noqa: E402
from query_engine import QueryEngine  # noqa: E402

TASK2 = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = TASK2 / "data" / "top10"
CATEGORY = "26.20"
LIMIT = 10
INVALID_INN_FLAGS = frozenset({"INVALID_INN_FORMAT", "INVALID_INN_CHECKSUM"})
# Task 1 head this gate reads. The graph bytes were published in GRAPH_BUILD_COMMIT
# and are verified by hash, not by assuming later catalogue commits rewrote them.
SOURCE_COMMIT = "627660c81c6fb32668eea67515ec72342373d8ad"
GRAPH_BUILD_COMMIT = "653a210be3ffed2127d4c7cfa74fe6a7a2f8f2f3"
EXPECTED_GRAPH_SHA256 = "34421f191566be599d1528769e434f3b583250cbed9265c23462a8862e9fe1e7"
COLUMNS = [
    "rank", "supplier_node_id", "inn", "entity_type", "distinct_relevant_lot_count",
    "latest_relevant_procurement_date", "winning_lot_count", "nonwinning_record_count",
    "supporting_lot_ids", "relevant_okpd2_codes",
]


class SelectionError(ValueError):
    """The Top 10 cannot be frozen from the verified graph."""


def require(condition, message):
    if not condition:
        raise SelectionError(message)


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def require_text(value, label):
    require(isinstance(value, str) and value != "", f"{label} must be a non-empty string")
    return value


def identity_valid(supplier):
    """Gate 0 canonical INN rule plus the organizer-origin rule from its SQL.

    A checksum does not prove that a registry entry exists. KPP is not identity.
    Other quality flags, including a missing KPP, do not remove a valid INN.
    """
    raw = supplier["inn"] if "inn" in supplier else None
    if not isinstance(raw, str):
        return False
    parsed = normalize_inn(raw)
    flags = set(supplier["data_quality_flags"] or [])
    return (parsed.inn == raw and not parsed.flags
            and not INVALID_INN_FLAGS.intersection(flags)
            and supplier.get("origin") == "ORGANIZER_DATA")


def history_supports_identity(history, supplier_id, inn):
    rows = history.loc[history.supplier_node_id.eq(supplier_id)]
    if rows.empty or not rows.supplier_inn.map(lambda value: value == inn).all():
        return False
    return not any(INVALID_INN_FLAGS.intersection(flags or []) for flags in rows.data_quality_flags)


def _date_key(iso_date):
    require(isinstance(iso_date, str) and len(iso_date) == 10 and iso_date[4] == "-" and iso_date[7] == "-",
            f"Lot publication date is not ISO-8601: {iso_date!r}")
    year, month, day = iso_date.split("-")
    require(year.isdigit() and month.isdigit() and day.isdigit(), f"Lot publication date is not numeric: {iso_date}")
    return (-int(year), -int(month), -int(day))


def rank_candidates(records):
    """Distinct relevant lots, then latest lot publication date, then INN.

    Winner counts, product-row counts, and any other fields are ignored.
    INN order is lexicographic on the preserved digit string, not integer order.
    """
    pending = [dict(record) for record in records]
    pending.sort(key=lambda record: (
        -int(record["distinct_relevant_lot_count"]),
        _date_key(record["latest_relevant_procurement_date"]),
        require_text(record["inn"], "INN"),
    ))
    ranked = []
    for rank, record in enumerate(pending, 1):
        ranked.append({**record, "rank": rank})
    return ranked


def select_ranked(engine, limit=LIMIT):
    require(engine.graph.manifest.get("selected_prefix") == CATEGORY, "Graph scope is not the frozen 26.20 subset")
    evidence = engine.suppliers_by_category(CATEGORY)
    excluded = []
    candidates = []
    for record in evidence.to_dict("records"):
        supplier_id = require_text(record["supplier_id"], "Supplier node ID")
        supplier = engine.suppliers.loc[supplier_id]
        inn = require_text(supplier["inn"], "INN")
        require(record["supplier_inn"] == inn, f"Query row INN differs from the supplier node: {supplier_id}")
        if not identity_valid(supplier):
            excluded.append({"supplier_node_id": supplier_id, "inn": inn,
                             "data_quality_flags": list(supplier["data_quality_flags"] or [])})
            continue
        require(history_supports_identity(engine.history, supplier_id, inn),
                f"Relevant history disagrees with the supplier INN: {supplier_id}")
        lot_ids = [require_text(lot_id, "Lot ID") for lot_id in record["lot_ids"]]
        codes = [require_text(code, "OKPD2 code") for code in record["okpd2_codes"]]
        dates = list(record["publication_dates"])
        require(dates, f"Relevant lots have no publication date: {supplier_id}")
        require(int(record["distinct_lot_count"]) == len(lot_ids) == len(set(lot_ids)),
                f"Distinct lot count does not match supporting lot IDs: {supplier_id}")
        candidates.append({
            "supplier_node_id": supplier_id,
            "inn": inn,
            "entity_type": require_text(record["supplier_entity_type"], "Entity type"),
            "distinct_relevant_lot_count": int(record["distinct_lot_count"]),
            "latest_relevant_procurement_date": max(dates),
            "winning_lot_count": int(record["winning_lot_count"]),
            "nonwinning_record_count": int(record["nonwinning_record_count"]),
            "supporting_lot_ids": lot_ids,
            "relevant_okpd2_codes": codes,
        })
    identities = [(row["supplier_node_id"], row["inn"]) for row in candidates]
    require(len({node for node, _ in identities}) == len(candidates), "Duplicate supplier node ID")
    require(len({inn for _, inn in identities}) == len(candidates), "Duplicate supplier INN")
    require(len(candidates) >= limit, f"Fewer than {limit} suppliers have a valid INN")
    excluded.sort(key=lambda row: row["inn"])
    return rank_candidates(candidates)[:limit], {
        "eligible_supplier_count": len(candidates),
        "evidence_supplier_count": len(evidence),
        "excluded_invalid_inns": excluded,
    }


def render_csv(rows):
    require(len(rows) == LIMIT and [row["rank"] for row in rows] == list(range(1, LIMIT + 1)),
            "Official output must contain ranks 1 through 10")
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({
            "rank": row["rank"],
            "supplier_node_id": row["supplier_node_id"],
            "inn": row["inn"],
            "entity_type": row["entity_type"],
            "distinct_relevant_lot_count": row["distinct_relevant_lot_count"],
            "latest_relevant_procurement_date": row["latest_relevant_procurement_date"],
            "winning_lot_count": row["winning_lot_count"],
            "nonwinning_record_count": row["nonwinning_record_count"],
            "supporting_lot_ids": canonical_json(row["supporting_lot_ids"]),
            "relevant_okpd2_codes": canonical_json(row["relevant_okpd2_codes"]),
        })
    payload = buffer.getvalue().encode("utf-8")
    require(not payload.startswith(b"\xef\xbb\xbf") and b"\r" not in payload, "CSV encoding is not UTF-8 LF")
    return payload


def build_manifest(engine, rows, diagnostics, output_sha256):
    manifest = engine.graph.manifest
    validation = engine.graph.validation
    require(validation.get("manifest_sha256") == MANIFEST_SHA256, "Loaded manifest is not the Task 1 trust anchor")
    require(manifest.get("graph_sha256") == EXPECTED_GRAPH_SHA256, "Loaded graph hash is not the frozen Task 1 graph")
    require(validation.get("graph_sha256") == EXPECTED_GRAPH_SHA256, "Graph validation hash mismatch")
    require(manifest.get("input_commit") == "3845787b59d79a45c622726b6b6c39e6c51904b7", "Unexpected Gate 1 source commit")
    return {
        "gate": 3,
        "task": 2,
        "owner": manifest["owner"],
        "category": CATEGORY,
        "sample_size": LIMIT,
        "source_graph_sha256": manifest["graph_sha256"],
        "source_graph_manifest_sha256": validation["manifest_sha256"],
        "source_commit": SOURCE_COMMIT,
        "graph_build_commit": GRAPH_BUILD_COMMIT,
        "gate1_input_commit": manifest["input_commit"],
        "history_window": manifest["history_window"],
        "normalization_version": NORMALIZATION_VERSION,
        "selection_criteria": {
            "population": "Suppliers returned by Task 1 QueryEngine.suppliers_by_category('26.20').",
            "identity": "Keep a supplier only when app.shared.normalize.normalize_inn accepts the preserved INN string, the supplier flags do not contain INVALID_INN_FORMAT or INVALID_INN_CHECKSUM, origin is ORGANIZER_DATA, and every history edge for that supplier repeats the same INN without those flags.",
            "primary_metric": "distinct_relevant_lot_count descending. A lot counts once even when it contains many category items or history rows.",
            "tie_breakers": [
                "latest_relevant_procurement_date descending, using ProcurementLot.publish_date values already aggregated by the query engine",
                "INN ascending as a digit string; this is the final tie-break",
            ],
            "reported_but_not_used_for_rank": [
                "winning_lot_count",
                "nonwinning_record_count",
                "supporting lot IDs",
                "relevant OKPD2 codes",
            ],
            "excluded_from_ranking_inputs": [
                "website availability",
                "product-row count",
                "external evidence",
                "search APIs",
                "language models",
                "vector indexes",
            ],
        },
        "eligible_supplier_count": diagnostics["eligible_supplier_count"],
        "evidence_supplier_count": diagnostics["evidence_supplier_count"],
        "excluded_invalid_inn_count": len(diagnostics["excluded_invalid_inns"]),
        "excluded_invalid_inns": diagnostics["excluded_invalid_inns"],
        "selected_suppliers": [
            {"rank": row["rank"], "supplier_node_id": row["supplier_node_id"], "inn": row["inn"],
             "distinct_relevant_lot_count": row["distinct_relevant_lot_count"],
             "latest_relevant_procurement_date": row["latest_relevant_procurement_date"]}
            for row in rows
        ],
        "output": {
            "filename": "top10_suppliers.csv",
            "row_count": len(rows),
            "sha256": output_sha256,
            "encoding": "UTF-8, no BOM, LF line endings",
        },
        "output_sha256": output_sha256,
        "task1_code_sha256": {
            "data_loader.py": sha256((DEMO / "data_loader.py").read_bytes()),
            "query_engine.py": sha256((DEMO / "query_engine.py").read_bytes()),
        },
        "reproducibility": {
            "command": "python3 coursework/supplier_radar_kg/task2/build/04_select_top10.py",
            "inputs": "Hash-verified Task 1 graph CSVs only. Saved Q1–Q3 result files are not ranking inputs.",
            "deterministic": "Equal verified graph bytes produce byte-identical CSV and manifest. No timestamps, host paths, or random ordering are written.",
            "network": "none",
            "website_evidence": "not used",
            "search_and_language_models": "not used",
            "self_hash": "The manifest records the CSV SHA-256. It does not embed its own file hash.",
        },
        "known_limitations": [
            "Distinct lot participation is not proof that the supplier delivered every item in the lot.",
            "AIS_GZ records observed winners only; EM records observed winners and non-winners. Coverage is incomplete.",
            "A valid INN checksum is not independent legal-identity or registry verification.",
            "Latest date is the lot publication date retained by the Task 1 engine, not a denormalized history or item date.",
            "Winning and non-winning counts are disclosed for audit and are not ranking features. Product-row counts are neither a rank input nor an output column.",
            "This gate stops before any website discovery or external evidence collection.",
        ],
    }


def build_outputs(engine):
    rows, diagnostics = select_ranked(engine, LIMIT)
    payload = render_csv(rows)
    manifest = build_manifest(engine, rows, diagnostics, sha256(payload))
    document = (json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    return rows, payload, document


def write_outputs(engine, output_dir=DEFAULT_OUTPUT):
    rows, payload, document = build_outputs(engine)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "top10_suppliers.csv").write_bytes(payload)
    (output_dir / "top10_manifest.json").write_bytes(document)
    return rows, sha256(payload), sha256(document)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        engine = QueryEngine(load_graph())
        rows, csv_hash, manifest_hash = write_outputs(engine, args.output_dir)
    except (SelectionError, OSError, ValueError) as exc:
        print(f"Top 10 selection failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({
        "category": CATEGORY,
        "source_graph_sha256": EXPECTED_GRAPH_SHA256,
        "source_graph_manifest_sha256": MANIFEST_SHA256,
        "source_commit": SOURCE_COMMIT,
        "output_sha256": csv_hash,
        "manifest_sha256": manifest_hash,
        "selected": [{"rank": row["rank"], "inn": row["inn"],
                      "distinct_relevant_lot_count": row["distinct_relevant_lot_count"],
                      "latest_relevant_procurement_date": row["latest_relevant_procurement_date"]}
                     for row in rows],
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
