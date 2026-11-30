#!/usr/bin/env python3
"""Gate 0 only: read canonical history, rank OKPD2 groups, never freeze a subset."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "backend"))
from app.shared.normalize import NORMALIZATION_VERSION, normalize_inn  # noqa: E402
from app.shared.config import database_url  # noqa: E402

START, END_EXCLUSIVE = "2024-01-01", "2026-01-01"
MIN_SUPPLIERS = MIN_REPEATED = 10  # Gate 0 support policy; matches config/subset.yaml.
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "data"
FIELDS = ["rank", "okpd2_prefix", "distinct_procurement_lots", "procurement_item_rows",
          "distinct_valid_supplier_inns", "suppliers_in_at_least_2_lots", "distinct_customers",
          "earliest_relevant_publish_date", "latest_relevant_publish_date", "meets_support_rule"]
WINDOW = """WITH lots AS MATERIALIZED (
    SELECT lot_id, publish_date, customer_inn, platform, data_quality_flags
    FROM public.procurement_lot
    WHERE publish_date >= %(start)s::date AND publish_date < %(end)s::date
)"""
SUPPLIERS_SQL = WINDOW + """
SELECT DISTINCT s.supplier_id, s.inn, s.data_quality_flags
FROM lots l
JOIN public.supplier_history h USING (lot_id)
JOIN public.supplier s ON s.supplier_id = h.supplier_id
WHERE s.origin = 'ORGANIZER_DATA'
ORDER BY s.supplier_id
"""
RELATION_RULE = """h.supplier_id = ANY(%(valid_ids)s::uuid[])
        AND h.supplier_inn = s.inn AND s.origin = 'ORGANIZER_DATA'
        AND NOT (h.data_quality_flags && ARRAY['INVALID_INN_FORMAT', 'INVALID_INN_CHECKSUM']::text[])"""
CANDIDATES_SQL = WINDOW + """,
items AS MATERIALIZED (
    SELECT i.item_id, i.lot_id, i.okpd2_group AS okpd2_prefix
    FROM public.procurement_item i JOIN lots l USING (lot_id)
    WHERE i.okpd2_code IS NOT NULL AND i.okpd2_group ~ '^[0-9]{2}\\.[0-9]{2}$'
      AND NOT (i.data_quality_flags && ARRAY['MISSING_OKPD2', 'INVALID_OKPD2']::text[])
), relevant_lots AS (
    SELECT DISTINCT okpd2_prefix, lot_id FROM items
), item_counts AS (
    SELECT okpd2_prefix, count(*) AS procurement_item_rows FROM items GROUP BY okpd2_prefix
), lot_counts AS (
    SELECT r.okpd2_prefix, count(*) AS distinct_procurement_lots,
           count(DISTINCT NULLIF(l.customer_inn, '')) AS distinct_customers,
           min(l.publish_date) AS earliest_relevant_publish_date,
           max(l.publish_date) AS latest_relevant_publish_date
    FROM relevant_lots r JOIN lots l USING (lot_id) GROUP BY r.okpd2_prefix
), supplier_lots AS (
    SELECT r.okpd2_prefix, h.supplier_inn, count(DISTINCT r.lot_id) AS lot_count
    FROM relevant_lots r JOIN public.supplier_history h USING (lot_id)
    JOIN public.supplier s ON s.supplier_id = h.supplier_id
    WHERE """ + RELATION_RULE + """
    GROUP BY r.okpd2_prefix, h.supplier_inn
), supplier_counts AS (
    SELECT okpd2_prefix, count(*) AS distinct_valid_supplier_inns,
           count(*) FILTER (WHERE lot_count >= 2) AS suppliers_in_at_least_2_lots
    FROM supplier_lots GROUP BY okpd2_prefix
)
SELECT l.*, i.procurement_item_rows,
       coalesce(s.distinct_valid_supplier_inns, 0) AS distinct_valid_supplier_inns,
       coalesce(s.suppliers_in_at_least_2_lots, 0) AS suppliers_in_at_least_2_lots
FROM lot_counts l JOIN item_counts i USING (okpd2_prefix)
LEFT JOIN supplier_counts s USING (okpd2_prefix)
ORDER BY l.okpd2_prefix COLLATE "C"
"""
QUALITY_SQL = WINDOW + """,
items AS MATERIALIZED (
    SELECT i.* FROM public.procurement_item i JOIN lots l USING (lot_id)
), relations AS MATERIALIZED (
    SELECT h.*, s.inn, s.origin,
           (""" + RELATION_RULE + """) AS accepted
    FROM public.supplier_history h JOIN lots l USING (lot_id)
    JOIN public.supplier s ON s.supplier_id = h.supplier_id
)
SELECT
    (SELECT count(*) FROM public.procurement_lot) AS total_canonical_lots,
    (SELECT count(*) FROM public.procurement_lot
        WHERE publish_date < %(start)s::date OR publish_date >= %(end)s::date) AS excluded_lots_outside_window,
    (SELECT count(*) FROM lots) AS lots_in_window,
    (SELECT count(*) FROM lots WHERE customer_inn IS NULL OR customer_inn = '') AS lots_missing_customer_inn,
    (SELECT count(*) FROM lots WHERE data_quality_flags &&
        ARRAY['INVALID_INN_FORMAT','INVALID_INN_CHECKSUM']::text[]) AS lots_flagged_customer_inn,
    (SELECT count(*) FROM lots l WHERE NOT EXISTS
        (SELECT 1 FROM public.supplier_history h WHERE h.lot_id = l.lot_id)) AS lots_without_supplier_history,
    (SELECT count(*) FROM lots l WHERE NOT EXISTS
        (SELECT 1 FROM items i WHERE i.lot_id = l.lot_id)) AS lots_without_items,
    (SELECT count(*) FROM items) AS item_rows_in_window,
    (SELECT count(*) FROM items WHERE okpd2_code IS NULL) AS items_without_canonical_okpd2,
    (SELECT count(*) FROM items WHERE 'MISSING_OKPD2' = ANY(data_quality_flags)) AS items_flagged_missing_okpd2,
    (SELECT count(*) FROM items WHERE 'INVALID_OKPD2' = ANY(data_quality_flags)) AS items_flagged_invalid_okpd2,
    (SELECT count(*) FROM items WHERE okpd2_code IS NOT NULL AND okpd2_group IS NULL) AS items_too_shallow_for_group,
    (SELECT count(*) FROM items WHERE okpd2_group IS NOT NULL AND
        okpd2_group !~ '^[0-9]{2}\\.[0-9]{2}$') AS items_malformed_group,
    (SELECT count(*) FROM items WHERE 'MISSING_PRODUCT_NAME' = ANY(data_quality_flags)) AS items_missing_product_name,
    (SELECT count(*) FROM relations) AS supplier_history_rows_in_window,
    (SELECT count(*) FROM relations WHERE NOT accepted) AS excluded_supplier_history_rows,
    (SELECT count(*) FROM relations WHERE supplier_inn <> inn) AS supplier_identity_mismatch_rows,
    (SELECT count(*) FROM relations WHERE 'DUPLICATE_SUPPLIER_RELATION' = ANY(data_quality_flags)) AS deduplicated_supplier_relation_rows,
    (SELECT count(*) FROM relations h JOIN lots l USING (lot_id)
        WHERE h.publish_date <> l.publish_date) AS history_date_mismatch_rows,
    (SELECT count(*) FROM relations WHERE platform = 'AIS_GZ') AS ais_gz_history_rows,
    (SELECT count(*) FROM relations WHERE platform = 'EM') AS em_history_rows
"""
PROVENANCE_SQL = """SELECT delivery_id, notices_sha256, suppliers_sha256, items_sha256,
       normalization_version, status
FROM public.ingestion_delivery ORDER BY delivery_id"""
SQL = {"supplier_validation_input": SUPPLIERS_SQL, "candidate_metrics": CANDIDATES_SQL,
       "data_quality": QUALITY_SQL, "ingestion_provenance": PROVENANCE_SQL}
RULES = {
    "window": "2024-01-01 <= procurement_lot.publish_date < 2026-01-01; lot date is authoritative.",
    "branches": "Every observed canonical okpd2_group (XX.XX), including zero-supplier groups; no handpicked category list.",
    "items": "Count canonical item rows, preserving repeated identical lines. Exclude null code, null/malformed group, and MISSING_OKPD2/INVALID_OKPD2 flags. Shallower codes are not inferred into groups.",
    "lots": "Distinct lot_id with at least one included item in the branch; count once regardless of item or supplier multiplicity. Lots may occur in multiple branches; branch totals are not additive.",
    "valid_inn": "Reuse app.shared.normalize.normalize_inn: canonical string must be unchanged, 10 or 12 ASCII digits, and pass FNS control digit(s). No missing/invalid INN flags on supplier/history; history INN must equal supplier.inn; supplier.origin must be ORGANIZER_DATA. KPP is not identity. Checksum validity does not prove registry existence (even zero-only strings pass the canonical checksum rule).",
    "repeated_evidence": "Same valid supplier INN linked through supplier_history to >=2 distinct relevant lot_id values in the branch/window; both observed winner and non-winner relations count. Multiple items or duplicate source relations in one lot do not create repeated evidence.",
    "customers": "Distinct non-null/nonempty procurement_lot.customer_inn, including flagged invalid identifiers; missing customers are excluded from this metric only. No customer name or external identity resolution.",
    "other_flags": "Missing names, KPP, price, subject, customer INN, and absent supplier history do not exclude an otherwise relevant lot/item. Supplier counts can be zero.",
    "support_rule": ">=10 distinct valid supplier INNs AND >=10 suppliers in >=2 lots; recommendation eligibility only, never automatic category selection.",
    "ranking": "Support rule descending, repeated suppliers descending, distinct valid suppliers descending, distinct lots descending, item rows descending, distinct customers descending, OKPD2 prefix ASCII ascending. No recency or website criteria.",
    "recommendations": "First five ranked branches meeting support rule; a review shortlist only. Empty if none qualify. selected_okpd2_prefix always null; subset.yaml is never written.",
}
LIMITATIONS = [
    "Supplier relations are lot-level evidence; a supplier is not proven to have supplied each matching item in a mixed-category lot.",
    "AIS_GZ contains observed winner rows only; EM contains observed winner and non-winner rows. Neither establishes complete participant coverage or fulfilled deliveries.",
    "Canonical history already collapses duplicate (lot_id, supplier_inn) source rows; item rows intentionally retain duplicates.",
    "OKPD2 hierarchy is the existing canonical normalization, not a new taxonomy verification or correction.",
    "Missing/invalid OKPD2 and shallow codes reduce branch coverage; missing/invalid identifiers reduce identity coverage.",
    "Customer count includes flagged identifiers; INN checksums establish syntax/control digits only, not verified legal identity.",
    "Group size varies; ranking favors broad evidence volume and is a shortlist for manual review, not a final suitability decision.",
    "Repeatable-read provides one run snapshot. Reruns require unchanged canonical data and normalization; ingestion manifests identify deliveries but are not a full database backup.",
]


def valid_supplier(row):
    inn = normalize_inn(row["inn"])
    return (inn.inn == row["inn"] and not inn.flags
            and not {"INVALID_INN_FORMAT", "INVALID_INN_CHECKSUM"}.intersection(row["data_quality_flags"]))


def rank_candidates(rows):
    candidates = []
    for row in rows:
        row = dict(row)
        for key in ("earliest_relevant_publish_date", "latest_relevant_publish_date"):
            row[key] = str(row[key])
        row["meets_support_rule"] = (row["distinct_valid_supplier_inns"] >= MIN_SUPPLIERS
                                     and row["suppliers_in_at_least_2_lots"] >= MIN_REPEATED)
        candidates.append(row)
    metrics = ("suppliers_in_at_least_2_lots", "distinct_valid_supplier_inns",
               "distinct_procurement_lots", "procurement_item_rows", "distinct_customers")
    candidates.sort(key=lambda r: (not r["meets_support_rule"],
                                  *(-r[k] for k in metrics), r["okpd2_prefix"]))
    return [dict(rank=i, **r) for i, r in enumerate(candidates, 1)]


def base_report(status, reason=None):
    return {"gate": 0, "owner": "Marwan M. Al-Falah", "status": status, "reason": reason,
            "history_start": START, "history_end_inclusive": "2025-12-31",
            "selected_okpd2_prefix": None, "rules": RULES, "limitations": LIMITATIONS,
            "normalization_version": NORMALIZATION_VERSION, "sql": SQL,
            "sql_parameters": {"start": START, "end": END_EXCLUSIVE,
                               "valid_ids": "UUIDs accepted by canonical Python INN validation"},
            "candidates": [], "recommended_candidates": [], "data_quality": None,
            "ingestion_deliveries": [], "result_sha256": None}


def collect(conn):
    """Caller supplies an autocommit connection; no DDL, DML, temp tables or migrations."""
    params = {"start": START, "end": END_EXCLUSIVE}
    conn.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
    try:
        if conn.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"] != "on":
            raise RuntimeError("Read-only transaction required")
        if conn.execute("SHOW transaction_isolation").fetchone()["transaction_isolation"] != "repeatable read":
            raise RuntimeError("Repeatable-read transaction required")
        suppliers = conn.execute(SUPPLIERS_SQL, params).fetchall()
        params["valid_ids"] = [r["supplier_id"] for r in suppliers if valid_supplier(r)]
        report = base_report("complete")
        report["candidates"] = rank_candidates(conn.execute(CANDIDATES_SQL, params).fetchall())
        report["data_quality"] = dict(conn.execute(QUALITY_SQL, params).fetchone())
        report["data_quality"].update(
            relevant_organizer_supplier_identifiers=len(suppliers),
            rejected_organizer_supplier_identifiers=len(suppliers) - len(params["valid_ids"]))
        report["ingestion_deliveries"] = conn.execute(PROVENANCE_SQL).fetchall()
        report["recommended_candidates"] = [r["okpd2_prefix"] for r in report["candidates"]
                                             if r["meets_support_rule"]][:5]
        payload = {k: report[k] for k in ("candidates", "data_quality", "ingestion_deliveries")}
        report["result_sha256"] = hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()
        return report
    finally:
        conn.execute("ROLLBACK")


def markdown(report):
    lines = ["# Task 1 — Gate 0 subset profile", "", f"Owner: {report['owner']}", "",
             f"Status: **{report['status']}**. Window: 2024-01-01 through 2025-12-31.", "",
             "Selected OKPD2 prefix: **unset**. Gate 0 ends at candidate review.", ""]
    if report["reason"]:
        lines += [report["reason"], "", "No historical statistics or recommendations are available from this run.", ""]
    lines += ["## Inclusion, exclusion, identity and ranking rules", ""]
    lines += [f"- **{k}**: {v}" for k, v in report["rules"].items()]
    lines += ["", "## Ranked candidates", "",
              "All branches are in subset_candidates.csv and subset_profile.json; first 20 shown here.", "",
              "| Rank | OKPD2 | Lots | Item rows | Valid suppliers | Repeated suppliers | Customers | Earliest | Latest | Support |",
              "|---:|---|---:|---:|---:|---:|---:|---|---|---|"]
    for row in report["candidates"][:20]:
        lines.append("| " + " | ".join(str(row[k]) for k in FIELDS) + " |")
    lines += ["", "Review shortlist: " + (", ".join(report["recommended_candidates"]) or "none") + ". No category is chosen.",
              "", "## Data quality observed in this run", ""]
    if report["data_quality"] is None:
        lines += ["Not measured: canonical PostgreSQL source unavailable."]
    else:
        lines += [f"- {k}: {v}" for k, v in report["data_quality"].items()]
    lines += ["", "## Data-quality limitations", ""] + [f"- {v}" for v in report["limitations"]]
    lines += ["", "## Reproduction and source provenance", "",
              "Run from the repository root with DATABASE_URL set (credentials are never written to reports):", "",
              "```sh", "python3 -m pip install -r coursework/supplier_radar_kg/requirements-kg.txt",
              "python3 coursework/supplier_radar_kg/task1/build/01_profile_subset.py", "```", "",
              "Uses a REPEATABLE READ, READ ONLY transaction, checks server settings before reading data, and rolls back. "
              "The connection also sets default_transaction_read_only=on. No database/model changes are performed.", "",
              "No wall-clock timestamp or credentials are included. Identical query results produce byte-identical artifacts. "
              "result_sha256 fingerprints the consumed metrics, quality counts and ingestion manifests, not every source row.", "",
              f"Canonical normalization version: {report['normalization_version']}. Result SHA-256: {report['result_sha256'] or 'unavailable'}.", "",
              "Ingestion manifests:", "", "```json", json.dumps(report["ingestion_deliveries"], indent=2, default=str), "```", "",
              "SQL parameters:", "", "```json", json.dumps(report["sql_parameters"], indent=2), "```", "",
              "## Exact tables and SQL", "",
              "Canonical tables: public.procurement_lot, public.procurement_item, public.supplier_history, public.supplier. "
              "Provenance only: public.ingestion_delivery. No enrichment tables are read.", ""]
    for name, sql in report["sql"].items():
        lines += [f"### {name}", "", "```sql", sql.strip(), "```", ""]
    return "\n".join(lines)


def write_reports(report, output):
    output.mkdir(parents=True, exist_ok=True)
    with (output / "subset_candidates.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(report["candidates"])
    (output / "subset_profile.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    (output / "subset_profile.md").write_text(markdown(report), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        dsn = database_url()
    except RuntimeError:
        dsn = None
    if not dsn:
        report = base_report("source_unavailable", "DATABASE_URL is not set. Supply access to the existing canonical Supplier Radar PostgreSQL database and rerun Gate 0.")
    else:
        try:
            import psycopg
            from psycopg.rows import dict_row
            with psycopg.connect(dsn, autocommit=True, row_factory=dict_row, connect_timeout=10,
                                 options="-c default_transaction_read_only=on -c statement_timeout=300000 -c lock_timeout=5000",
                                 application_name="supplier_radar_kg_gate0") as conn:
                report = collect(conn)
        except ImportError:
            report = base_report("source_unavailable", "Install coursework/supplier_radar_kg/requirements-kg.txt and rerun Gate 0.")
        except psycopg.Error as error:
            # Driver messages can contain connection credentials; expose only exception class.
            report = base_report("source_unavailable", f"Canonical PostgreSQL profiling failed ({type(error).__name__}). Check database access/schema and rerun Gate 0.")
        except RuntimeError:
            report = base_report("source_unavailable", "Read-only repeatable-read snapshot validation failed. Check PostgreSQL transaction settings and rerun Gate 0.")
    if report["status"] != "complete":
        print(f"Gate 0 failed: {report['reason']} Reports were not written.", file=sys.stderr)
        return 2
    write_reports(report, args.output_dir)
    print(f"Gate 0: {report['status']}; {len(report['candidates'])} candidates; selected prefix remains unset.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
