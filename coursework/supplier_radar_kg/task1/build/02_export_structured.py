#!/usr/bin/env python3
"""Gate 1 only: deterministic CSV export of the manually frozen canonical subset."""
from __future__ import annotations

import argparse
import csv
from datetime import date
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from uuid import uuid5

ROOT = Path(__file__).resolve().parents[4]
TASK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.shared.config import database_url  # noqa: E402
from app.shared.ids import NAMESPACE  # noqa: E402
from app.shared.normalize import NORMALIZATION_VERSION, normalize_okpd2  # noqa: E402

PREFIX = "26.20"
START, END, END_EXCLUSIVE = "2024-01-01", "2025-12-31", "2026-01-01"
NULL = "\\N"
BASE_FIELDS = {
    "lots.csv": ["lot_id", "id", "procedure_id", "publish_date", "platform", "subject",
                 "procedure_name_variant", "start_price", "reqnum", "is_smp", "customer_inn", "customer_kpp",
                 "has_supplier_history", "data_quality_flags", "source_sha256", "source_row_no"],
    "items.csv": ["item_id", "lot_id", "line_no", "content_hash", "product_name_raw", "product_name_normalized",
                  "is_generic_type_name", "okpd2_code_raw", "okpd2_code", "okpd2_depth", "okpd2_section",
                  "okpd2_class", "okpd2_subclass", "okpd2_group", "okpd2_subgroup", "okpd2_kind", "publish_date",
                  "data_quality_flags", "source_sha256", "source_row_no"],
    "supplier_history.csv": ["id", "lot_id", "supplier_id", "supplier_inn", "supplier_kpp", "is_winner",
                             "platform", "publish_date", "coverage_semantics", "data_quality_flags",
                             "source_sha256", "source_row_nos"],
    "suppliers.csv": ["supplier_id", "inn", "entity_type", "inn_region_code", "origin",
                      "first_seen_publish_date", "data_quality_flags"],
}
FIELDS = {name: fields.copy() for name, fields in BASE_FIELDS.items()}
FIELDS["lots.csv"] += ["customer_id", "customer_resolution", "source_ref"]
FIELDS["items.csv"] += ["source_ref"]
FIELDS["supplier_history.csv"] += ["source_refs"]
FIELDS["customers.csv"] = ["customer_id", "customer_inn", "customer_kpps", "data_quality_flags", "source_refs"]
FIELDS["okpd2_categories.csv"] = ["category_id", "okpd2_code", "okpd2_group", "is_scope_group"]
ID_FIELDS = {"lots.csv": "id", "items.csv": "item_id", "supplier_history.csv": "id",
             "suppliers.csv": "supplier_id", "customers.csv": "customer_id", "okpd2_categories.csv": "category_id"}
JSON_FIELDS = {"data_quality_flags", "source_row_nos", "source_ref", "source_refs", "customer_kpps"}
PAYLOAD_FILES = set(FIELDS) | {"README.md"}
ALL_FILES = PAYLOAD_FILES | {"manifest.json"}

ITEM_RULE = """i.okpd2_group = %(prefix)s AND i.okpd2_code IS NOT NULL
          AND NOT (i.data_quality_flags && ARRAY['MISSING_OKPD2', 'INVALID_OKPD2']::text[])"""
SCOPE_SQL = """WITH selected_lots AS MATERIALIZED (
    SELECT l.lot_id FROM public.procurement_lot l
    WHERE l.publish_date >= %(start)s::date AND l.publish_date < %(end)s::date
      AND EXISTS (SELECT 1 FROM public.procurement_item i WHERE i.lot_id = l.lot_id
          AND """ + ITEM_RULE + ")\n)\n"


def columns(name, alias):
    return ", ".join(f"{alias}.{column}" for column in BASE_FIELDS[name])


SQL = {
    "lots.csv": SCOPE_SQL + "SELECT " + columns("lots.csv", "l") + """
FROM public.procurement_lot l JOIN selected_lots selected USING (lot_id)
ORDER BY l.lot_id COLLATE "C"
""",
    "items.csv": SCOPE_SQL + "SELECT " + columns("items.csv", "i") + """
FROM public.procurement_item i JOIN selected_lots selected USING (lot_id)
WHERE """ + ITEM_RULE + "\nORDER BY i.item_id\n",
    "supplier_history.csv": SCOPE_SQL + "SELECT " + columns("supplier_history.csv", "h") + """
FROM public.supplier_history h JOIN selected_lots selected USING (lot_id)
ORDER BY h.id
""",
    "suppliers.csv": SCOPE_SQL + "SELECT " + columns("suppliers.csv", "s") + """
FROM public.supplier s
WHERE EXISTS (SELECT 1 FROM public.supplier_history h JOIN selected_lots selected USING (lot_id)
              WHERE h.supplier_id = s.supplier_id)
ORDER BY s.supplier_id
""",
    "ingestion_deliveries": """SELECT delivery_id, notices_sha256, suppliers_sha256, items_sha256,
       normalization_version, status
FROM public.ingestion_delivery ORDER BY delivery_id
""",
}
RULES = {
    "scope": "Manual fixed group 26.20; lot publish_date >= 2024-01-01 and < 2026-01-01. No LIKE/prefix broadening or item-date filtering.",
    "lots": "Exactly one row per canonical lot with at least one matching item. Keep lots without history/customer INN and with other quality flags.",
    "items": "Only non-null canonical OKPD2 codes with okpd2_group = 26.20 and no MISSING_OKPD2/INVALID_OKPD2 flags; validate code/group consistency using the existing normalizer. Preserve separate identical item lines and original UUIDs. No inference from raw codes or unrelated items in mixed-category lots.",
    "supplier_history": "All canonical relations for selected lots, winners and non-winners, including flagged supplier INNs. No item-to-supplier attribution is inferred. No filtering on the denormalized history date.",
    "suppliers": "Exactly the canonical supplier rows referenced by exported history. Preserve IDs, INNs and flags. Require organizer origin; do not read enrichment tables. The existing valid_supplier_inn_only config setting is Gate 0's valid-INN metric policy, not a Gate 1 history-deletion rule.",
    "customers": "Unique non-null/nonempty recorded customer INNs, including flagged values. ID = UUIDv5(existing canonical NAMESPACE, 'customer:inn:' + exact INN). No names. Missing INN -> null customer_id and UNRESOLVED_MISSING_INN on the lot, with no fabricated customer. KPPs/identity flags/source references are distinct sorted aggregates from selected lots only.",
    "categories": "Distinct canonical item codes plus referenced group 26.20, deduplicated by code. category_id = 'okpd2:' + code; no external names/taxonomy data.",
    "ordering": "Rows sorted by stable ID as Unicode/ASCII strings; lots by lot_id. Derived sets sorted. Arrays already in canonical records retain their source order.",
    "serialization": "UTF-8 without BOM, comma CSV, LF record endings, standard CSV quoting. Header excluded from CSV row counts. Null = \\N; every non-null cell doubles literal backslashes (decode before parsing compact JSON arrays/objects). Booleans lowercase, dates ISO, Decimal fixed-point without float conversion. Empty strings remain empty.",
    "publication": "Build in a sibling staging directory; validate files/counts/hashes/references before replacing an earlier complete export. Failure leaves previous exports intact. No run timestamps, DSN, or machine paths in output.",
}
LIMITATIONS = [
    "Lot-level supplier history is not proof that a supplier supplied each matching item or fulfilled a delivery.",
    "AIS_GZ records observed winners only; EM has observed winner/non-winner rows. Complete participant coverage is not established.",
    "Invalid INNs remain flagged; recorded customer identifiers and checksum validity are not independent legal-identity verification. Missing customers remain unresolved.",
    "Canonical history already collapses duplicate source relations; item duplicates remain. First-seen supplier dates can predate this subset.",
    "Lot dates determine selection; denormalized item/history date mismatches are retained and counted, not silently repaired.",
    "Source SHA-256 fingerprints identify ingestion deliveries, not the current content of every canonical database row. Reproduction requires preserving canonical data and normalization.",
    "The manifest hashes every other output file. Its own whole-file hash cannot be embedded in itself; the CLI prints its SHA-256 separately. README row_count is text lines; manifest row_count is one JSON document.",
]


class ExportError(ValueError):
    pass


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def load_config(path):
    import yaml
    raw = path.read_bytes()
    try:
        config = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise ExportError("subset.yaml is not valid YAML") from exc
    if not isinstance(config, dict) or not isinstance(config.get("subset"), dict) or not isinstance(config.get("source"), dict):
        raise ExportError("Expected source and subset mappings in subset.yaml")
    if config["subset"].get("okpd2_prefix") != PREFIX:
        raise ExportError('Gate 1 requires the manually frozen string okpd2_prefix: "26.20"')
    if (str(config["source"].get("history_start")), str(config["source"].get("history_end"))) != (START, END):
        raise ExportError("Gate 1 requires history_start 2024-01-01 and history_end 2025-12-31")
    return hashlib.sha256(raw).hexdigest()


def customer_id(inn):
    return None if inn is None or inn == "" else str(uuid5(NAMESPACE, "customer:inn:" + inn))


def source_ref(dataset, row_number):
    return {"dataset": dataset, "row_number": row_number}


def build_records(data):
    records = {name: [dict(row) for row in data[name]] for name in BASE_FIELDS}
    customers = {}
    for row in records["lots.csv"]:
        row["customer_id"] = customer_id(row["customer_inn"])
        row["customer_resolution"] = "INN_RECORDED" if row["customer_id"] else "UNRESOLVED_MISSING_INN"
        row["source_ref"] = source_ref("notices_24_25", row["source_row_no"])
        if row["customer_id"]:
            customer = customers.setdefault(row["customer_id"], {
                "customer_id": row["customer_id"], "customer_inn": row["customer_inn"],
                "customer_kpps": set(), "data_quality_flags": set(), "source_refs": []})
            if row["customer_kpp"]:
                customer["customer_kpps"].add(row["customer_kpp"])
            customer["data_quality_flags"].update(set(row["data_quality_flags"]) & {
                "MISSING_INN", "INVALID_INN_FORMAT", "INVALID_INN_CHECKSUM", "MISSING_KPP", "INVALID_KPP_FORMAT"})
            customer["source_refs"].append({"lot_id": row["lot_id"], "source_sha256": row["source_sha256"],
                                             "source_ref": row["source_ref"]})
    for customer in customers.values():
        for key in ("customer_kpps", "data_quality_flags"):
            customer[key] = sorted(customer[key])
        customer["source_refs"].sort(key=canonical_json)
    records["customers.csv"] = list(customers.values())
    codes = set()
    for row in records["items.csv"]:
        row["source_ref"] = source_ref("items_24_25", row["source_row_no"])
        codes.update((row["okpd2_code"], row["okpd2_group"]))
    records["okpd2_categories.csv"] = [dict(category_id="okpd2:" + code, okpd2_code=code,
        okpd2_group=PREFIX, is_scope_group=code == PREFIX) for code in codes if code is not None]
    for row in records["supplier_history.csv"]:
        row["source_refs"] = [source_ref("suppliers_24_25", number) for number in row["source_row_nos"]]
    for name, rows in records.items():
        key = "lot_id" if name == "lots.csv" else ID_FIELDS[name]
        rows.sort(key=lambda row: str(row[key]))
    return records


def encode_cell(value):
    if value is None:
        return NULL
    if isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, (list, dict)):
        text = canonical_json(value)
    elif isinstance(value, Decimal):
        text = format(value, "f")
    elif isinstance(value, date):
        text = value.isoformat()
    else:
        text = str(value)
    return text.replace("\\", "\\\\")


def decode_cell(value):
    return None if value == NULL else value.replace("\\\\", "\\")


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != FIELDS[path.name]:
            raise ExportError(f"Unexpected CSV columns: {path.name}")
        rows = []
        for raw in reader:
            if None in raw or any(value is None for value in raw.values()):
                raise ExportError(f"Malformed CSV row: {path.name}")
            row = {key: decode_cell(value) for key, value in raw.items()}
            for key in JSON_FIELDS & row.keys():
                row[key] = json.loads(row[key]) if row[key] is not None else None
            rows.append(row)
        return rows


def require(condition, message):
    if not condition:
        raise ExportError(message)


def validate_records(records):
    """Validate the serialized CSV values, not just their in-memory source rows."""
    global_ids = set()
    for name, rows in records.items():
        ids = [row[ID_FIELDS[name]] for row in rows]
        require(all(ids) and len(ids) == len(set(ids)), f"Missing/duplicate stable IDs: {name}")
        require(not global_ids.intersection(ids), "Stable ID reused across export entities")
        global_ids.update(ids)
        key = "lot_id" if name == "lots.csv" else ID_FIELDS[name]
        require([row[key] for row in rows] == sorted(row[key] for row in rows), f"Unsorted rows: {name}")
    lots = {r["lot_id"]: r for r in records["lots.csv"]}
    require(len(lots) == len(records["lots.csv"]) and bool(lots), "No lots or duplicate lot_id values")
    suppliers = {r["supplier_id"]: r for r in records["suppliers.csv"]}
    require(len({r["inn"] for r in suppliers.values()}) == len(suppliers), "Duplicate supplier INN")
    customers = {r["customer_id"]: r for r in records["customers.csv"]}
    require(len({r["customer_inn"] for r in customers.values()}) == len(customers), "Duplicate customer INN")
    for row in lots.values():
        require(START <= row["publish_date"] < END_EXCLUSIVE, "Lot outside the fixed history window")
        expected = customer_id(row["customer_inn"])
        require(row["customer_id"] == expected, "Incorrect customer ID derivation")
        if expected:
            require(expected in customers and customers[expected]["customer_inn"] == row["customer_inn"], "Unresolved non-null customer reference")
        require(row["customer_resolution"] == ("INN_RECORDED" if expected else "UNRESOLVED_MISSING_INN"), "Incorrect customer resolution status")
    referenced_customers = {r["customer_id"] for r in lots.values() if r["customer_id"]}
    require(set(customers) == referenced_customers, "Unreferenced customer rows")
    item_lots, codes = set(), {PREFIX}
    for row in records["items.csv"]:
        require(row["lot_id"] in lots, "Item references a missing lot")
        norm = normalize_okpd2(row["okpd2_code"])
        require(row["okpd2_group"] == PREFIX and norm.okpd2_group == PREFIX
                and norm.okpd2_code == row["okpd2_code"] and not norm.flags
                and not {"MISSING_OKPD2", "INVALID_OKPD2"}.intersection(row["data_quality_flags"]), "Item outside valid canonical 26.20 scope")
        item_lots.add(row["lot_id"])
        codes.add(row["okpd2_code"])
    require(item_lots == set(lots), "Selected lot lacks a matching exported item")
    pairs, referenced_suppliers = set(), set()
    for row in records["supplier_history.csv"]:
        require(row["lot_id"] in lots, "Supplier history references a missing lot")
        require(row["supplier_id"] in suppliers, "Supplier history references a missing supplier")
        require(suppliers[row["supplier_id"]]["inn"] == row["supplier_inn"], "History/supplier INN mismatch")
        pair = (row["lot_id"], row["supplier_inn"])
        require(pair not in pairs, "Duplicate canonical supplier-history pair")
        pairs.add(pair)
        referenced_suppliers.add(row["supplier_id"])
    require(referenced_suppliers == set(suppliers), "Unreferenced supplier rows")
    require(all(r["origin"] == "ORGANIZER_DATA" for r in suppliers.values()), "Non-organizer supplier referenced by canonical history")
    categories = records["okpd2_categories.csv"]
    require(len(categories) == len(codes) and {r["okpd2_code"] for r in categories} == codes, "Incorrect category coverage")
    require(all(r["okpd2_group"] == PREFIX and r["category_id"] == "okpd2:" + r["okpd2_code"]
                and r["is_scope_group"] == ("true" if r["okpd2_code"] == PREFIX else "false") for r in categories), "Incorrect category index")
    return {
        "unresolved_customer_lots": sum(r["customer_id"] is None for r in lots.values()),
        "flagged_supplier_rows": sum(bool(r["data_quality_flags"]) for r in suppliers.values()),
        "item_date_mismatch_rows": sum(r["publish_date"] != lots[r["lot_id"]]["publish_date"] for r in records["items.csv"]),
        "history_date_mismatch_rows": sum(r["publish_date"] != lots[r["lot_id"]]["publish_date"] for r in records["supplier_history.csv"]),
    }


def collect(conn):
    params = {"prefix": PREFIX, "start": START, "end": END_EXCLUSIVE}
    conn.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
    try:
        require(conn.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"] == "on", "Read-only transaction required")
        require(conn.execute("SHOW transaction_isolation").fetchone()["transaction_isolation"] == "repeatable read", "Repeatable-read transaction required")
        data = {name: conn.execute(SQL[name], params).fetchall() for name in BASE_FIELDS}
        deliveries = conn.execute(SQL["ingestion_deliveries"]).fetchall()
        return data, deliveries
    finally:
        conn.execute("ROLLBACK")


def provenance(data, deliveries):
    referenced = {str(row["source_sha256"]) for name in ("lots.csv", "items.csv", "supplier_history.csv") for row in data[name]}
    used = [dict(row) for row in deliveries if referenced.intersection(
        str(row[key]) for key in ("notices_sha256", "suppliers_sha256", "items_sha256"))]
    require(bool(referenced), "No matching source data; run against the populated canonical database")
    require(all(row["status"] == "complete" and row["normalization_version"] == NORMALIZATION_VERSION for row in used), "Ingestion normalization/status does not match the canonical exporter")
    covered = {str(row[key]) for row in used for key in ("notices_sha256", "suppliers_sha256", "items_sha256")}
    require(referenced <= covered, "Exported source hashes lack ingestion-delivery provenance")
    for name, column in (("lots.csv", "notices_sha256"), ("items.csv", "items_sha256"), ("supplier_history.csv", "suppliers_sha256")):
        require({str(row["source_sha256"]) for row in data[name]} <= {str(row[column]) for row in used},
                f"Source hash belongs to the wrong ingestion dataset: {name}")
    return sorted(used, key=lambda row: str(row["delivery_id"]))


def file_info(path):
    if path.suffix == ".csv":
        count = len(read_csv(path))
        unit = "data_rows"
    else:
        count, unit = len(path.read_text(encoding="utf-8").splitlines()), "text_lines"
    return {"row_count": count, "row_count_unit": unit, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def readme():
    lines = ["# Gate 1 — fixed structured export", "", "Owner: Marwan M. Al-Falah.", "",
             "Scope: canonical OKPD2 group 26.20; lot publish dates 2024-01-01 through 2025-12-31.",
             "CSV files are a projection of existing Supplier Radar contracts, not a second procurement model or a graph.", "",
             "## Rules", ""]
    lines += [f"- **{key}**: {value}" for key, value in RULES.items()]
    lines += ["", "## File columns", ""]
    lines += [f"- `{name}`: " + ", ".join(fields) for name, fields in FIELDS.items()]
    lines += ["", "Source references use the existing contract's dataset and 1-based data-row number. "
              "The separate source_sha256 column identifies the source file; history retains every source_row_nos entry. "
              "Customer source_refs identify the contributing lot and its source SHA/reference.", "",
              "Null decoding: test for the exact cell \\N first, otherwise replace each doubled backslash with one. "
              "Then JSON-decode data_quality_flags, source_row_nos, source_ref(s), and customer_kpps. "
              "An empty cell is an empty string, not null. Use a CSV parser for multiline names/subjects.", "",
              "## Integrity and reproducibility", "",
              "manifest.json contains file counts/hashes, exact SQL/parameters, config fingerprint, canonical "
              "normalization version, ingestion-delivery fingerprints, validations and limitations. It includes "
              "a one-document row count for itself; its own SHA is excluded to avoid self-reference and printed by the CLI. "
              "CSV counts exclude headers; README count is text lines. No timestamp, host path or credential is stored.", "",
              "Rerun with the same canonical snapshot, code and config. From repository root:", "", "```sh",
              "python3 -m pip install -r coursework/supplier_radar_kg/requirements-kg.txt",
              "# Set the existing Supplier Radar DATABASE_URL securely in the environment.",
              "python3 coursework/supplier_radar_kg/task1/build/02_export_structured.py", "```", "",
              "A read-only role is recommended. The connection sets default_transaction_read_only=on and uses "
              "a verified REPEATABLE READ READ ONLY transaction followed by ROLLBACK. No DDL/DML/temp tables/migrations.", "",
              "## Known limitations", ""]
    return "\n".join(lines + ["- " + value for value in LIMITATIONS]) + "\n"


def validate_export(directory):
    require({path.name for path in directory.iterdir()} == ALL_FILES, "Unexpected/incomplete export file set")
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    require(manifest["selected_prefix"] == PREFIX and manifest["history_window"] == {"start": START, "end_inclusive": END, "end_exclusive": END_EXCLUSIVE}, "Manifest scope mismatch")
    require(set(manifest["files"]) == ALL_FILES, "Manifest file list mismatch")
    for name in PAYLOAD_FILES:
        require(manifest["files"][name] == file_info(directory / name), f"Manifest count/hash mismatch: {name}")
    require(manifest["files"]["manifest.json"] == {"row_count": 1, "row_count_unit": "json_documents", "sha256": None,
        "checksum_exclusion": "Self-reference; whole-file SHA-256 printed by CLI"}, "Manifest self-reference convention mismatch")
    quality = validate_records({name: read_csv(directory / name) for name in FIELDS})
    require(manifest["validation"]["passed"] is True, "Manifest does not report successful validation")
    require(manifest["validation"]["data_quality"] == quality, "Manifest quality counts mismatch")
    return manifest


def write_export(data, deliveries, output, config_sha256):
    records = build_records(data)
    sources = provenance(data, deliveries)
    require(not output.is_symlink() and (not output.exists() or output.is_dir()), "Output must be a directory, not a file/symlink")
    if output.exists():
        require({p.name for p in output.iterdir()} <= ALL_FILES, "Output contains unrelated files; refusing replacement")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".gate1-", dir=output.parent) as temporary:
        stage, backup = Path(temporary) / "payload", Path(temporary) / "previous"
        stage.mkdir()
        for name, fields in FIELDS.items():
            with (stage / name).open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                for row in records[name]:
                    writer.writerow({key: encode_cell(row[key]) for key in fields})
        (stage / "README.md").write_text(readme(), encoding="utf-8")
        quality = validate_records({name: read_csv(stage / name) for name in FIELDS})
        manifest = {
            "gate": 1, "export_version": "1.0.0", "owner": "Marwan M. Al-Falah", "selected_prefix": PREFIX,
            "history_window": {"start": START, "end_inclusive": END, "end_exclusive": END_EXCLUSIVE},
            "canonical_source_tables": ["public.procurement_lot", "public.procurement_item", "public.supplier_history", "public.supplier"],
            "provenance_table": "public.ingestion_delivery", "normalization_version": NORMALIZATION_VERSION,
            "database_access": {"isolation_level": "REPEATABLE READ", "read_only": True, "termination": "ROLLBACK"},
            "config_sha256": config_sha256, "ingestion_deliveries": sources,
            "rules": RULES, "known_data_quality_limitations": LIMITATIONS, "sql": SQL,
            "sql_parameters": {"prefix": PREFIX, "start": START, "end": END_EXCLUSIVE},
            "validation": {"passed": True, "checks": ["foreign_keys", "stable_id_uniqueness", "lot_date_window",
                "item_scope", "customer_resolution", "no_unreferenced_entities", "deterministic_order", "file_counts_and_sha256"], "data_quality": quality},
            "files": {name: file_info(stage / name) for name in sorted(PAYLOAD_FILES)},
        }
        manifest["files"]["manifest.json"] = {"row_count": 1, "row_count_unit": "json_documents", "sha256": None,
            "checksum_exclusion": "Self-reference; whole-file SHA-256 printed by CLI"}
        (stage / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2, default=str) + "\n", encoding="utf-8")
        manifest = validate_export(stage)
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
    parser.add_argument("--config", type=Path, default=TASK / "config" / "subset.yaml")
    parser.add_argument("--output-dir", type=Path, default=TASK / "data" / "subset")
    args = parser.parse_args(argv)
    try:
        config_sha = load_config(args.config)
        try:
            dsn = database_url()
        except RuntimeError as exc:
            raise ExportError("DATABASE_URL is not set; run Gate 1 on the populated canonical PostgreSQL machine") from exc
        import psycopg
        from psycopg.rows import dict_row
        try:
            with psycopg.connect(dsn, autocommit=True, row_factory=dict_row, connect_timeout=10,
                    options="-c default_transaction_read_only=on -c statement_timeout=300000 -c lock_timeout=5000",
                    application_name="supplier_radar_kg_gate1") as conn:
                data, deliveries = collect(conn)
        except psycopg.Error as exc:
            raise ExportError(f"Canonical PostgreSQL unavailable/query failed ({type(exc).__name__}); check access and schema on the populated database machine") from exc
        manifest = write_export(data, deliveries, args.output_dir, config_sha)
    except ExportError as exc:
        print(f"Gate 1 failed: {exc}. Export was not replaced.", file=sys.stderr)
        return 2
    except (ImportError, OSError, ValueError, KeyError, TypeError) as exc:
        # Do not print driver/config contents, which might contain credentials.
        print(f"Gate 1 failed ({type(exc).__name__}); check coursework dependencies, config, canonical schema and output access. Export was not replaced.", file=sys.stderr)
        return 2
    digest = hashlib.sha256((args.output_dir / "manifest.json").read_bytes()).hexdigest()
    print(f"Gate 1 complete: {manifest['files']['lots.csv']['row_count']} lots; "
          f"{manifest['files']['items.csv']['row_count']} items. manifest.json SHA-256: {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
