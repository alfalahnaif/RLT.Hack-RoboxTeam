# Task 1 — Gate 0 subset profile

Owner: Marwan M. Al-Falah

Status: **complete**. Window: 2024-01-01 through 2025-12-31.

Selected OKPD2 prefix: **unset**. Gate 0 ends at candidate review.

## Inclusion, exclusion, identity and ranking rules

- **window**: 2024-01-01 <= procurement_lot.publish_date < 2026-01-01; lot date is authoritative.
- **branches**: Every observed canonical okpd2_group (XX.XX), including zero-supplier groups; no handpicked category list.
- **items**: Count canonical item rows, preserving repeated identical lines. Exclude null code, null/malformed group, and MISSING_OKPD2/INVALID_OKPD2 flags. Shallower codes are not inferred into groups.
- **lots**: Distinct lot_id with at least one included item in the branch; count once regardless of item or supplier multiplicity. Lots may occur in multiple branches; branch totals are not additive.
- **valid_inn**: Reuse app.shared.normalize.normalize_inn: canonical string must be unchanged, 10 or 12 ASCII digits, and pass FNS control digit(s). No missing/invalid INN flags on supplier/history; history INN must equal supplier.inn; supplier.origin must be ORGANIZER_DATA. KPP is not identity. Checksum validity does not prove registry existence (even zero-only strings pass the canonical checksum rule).
- **repeated_evidence**: Same valid supplier INN linked through supplier_history to >=2 distinct relevant lot_id values in the branch/window; both observed winner and non-winner relations count. Multiple items or duplicate source relations in one lot do not create repeated evidence.
- **customers**: Distinct non-null/nonempty procurement_lot.customer_inn, including flagged invalid identifiers; missing customers are excluded from this metric only. No customer name or external identity resolution.
- **other_flags**: Missing names, KPP, price, subject, customer INN, and absent supplier history do not exclude an otherwise relevant lot/item. Supplier counts can be zero.
- **support_rule**: >=10 distinct valid supplier INNs AND >=10 suppliers in >=2 lots; recommendation eligibility only, never automatic category selection.
- **ranking**: Support rule descending, repeated suppliers descending, distinct valid suppliers descending, distinct lots descending, item rows descending, distinct customers descending, OKPD2 prefix ASCII ascending. No recency or website criteria.
- **recommendations**: First five ranked branches meeting support rule; a review shortlist only. Empty if none qualify. selected_okpd2_prefix always null; subset.yaml is never written.

## Ranked candidates

All branches are in subset_candidates.csv and subset_profile.json; first 20 shown here.

| Rank | OKPD2 | Lots | Item rows | Valid suppliers | Repeated suppliers | Customers | Earliest | Latest | Support |
|---:|---|---:|---:|---:|---:|---:|---|---|---|
| 1 | 32.50 | 32502 | 186282 | 3230 | 2072 | 1448 | 2024-01-09 | 2025-12-31 | True |
| 2 | 32.99 | 22242 | 96317 | 3583 | 1961 | 2572 | 2024-01-09 | 2025-12-31 | True |
| 3 | 26.20 | 19938 | 53517 | 2886 | 1782 | 2544 | 2024-01-09 | 2025-12-30 | True |
| 4 | 85.14 | 5356 | 5384 | 3102 | 1711 | 76 | 2024-01-18 | 2025-12-16 | True |
| 5 | 33.12 | 17129 | 77311 | 2219 | 1321 | 2398 | 2024-01-08 | 2025-12-31 | True |
| 6 | 21.20 | 48195 | 246663 | 1930 | 1315 | 1656 | 2024-01-09 | 2025-12-31 | True |
| 7 | 71.12 | 10755 | 33869 | 2135 | 1264 | 1992 | 2024-01-09 | 2025-12-30 | True |
| 8 | 22.29 | 15968 | 60942 | 2153 | 1167 | 2521 | 2024-01-10 | 2025-12-30 | True |
| 9 | 31.09 | 10166 | 33335 | 1880 | 1063 | 2034 | 2024-01-10 | 2025-12-30 | True |
| 10 | 25.99 | 12657 | 38000 | 2001 | 1037 | 2455 | 2024-01-09 | 2025-12-30 | True |
| 11 | 85.31 | 5881 | 11003 | 2065 | 980 | 612 | 2024-01-11 | 2025-12-29 | True |
| 12 | 27.51 | 8657 | 13080 | 1686 | 962 | 2080 | 2024-01-09 | 2025-12-30 | True |
| 13 | 85.42 | 19349 | 32936 | 1924 | 960 | 2417 | 2024-01-09 | 2025-12-30 | True |
| 14 | 20.59 | 9955 | 34088 | 1670 | 956 | 2274 | 2024-01-09 | 2025-12-31 | True |
| 15 | 26.51 | 6285 | 10935 | 1903 | 931 | 1823 | 2024-01-09 | 2025-12-30 | True |
| 16 | 43.39 | 6140 | 8292 | 1463 | 925 | 1504 | 2024-01-11 | 2025-12-30 | True |
| 17 | 13.92 | 11831 | 38796 | 1681 | 905 | 2378 | 2024-01-10 | 2025-12-30 | True |
| 18 | 31.01 | 11090 | 39897 | 1581 | 900 | 2122 | 2024-01-09 | 2025-12-30 | True |
| 19 | 71.20 | 11433 | 47720 | 1573 | 871 | 2322 | 2024-01-09 | 2025-12-30 | True |
| 20 | 22.19 | 10194 | 21680 | 1505 | 826 | 2254 | 2024-01-10 | 2025-12-30 | True |

Review shortlist: 32.50, 32.99, 26.20, 85.14, 33.12. No category is chosen.

## Data quality observed in this run

- total_canonical_lots: 604452
- excluded_lots_outside_window: 0
- lots_in_window: 604452
- lots_missing_customer_inn: 8449
- lots_flagged_customer_inn: 0
- lots_without_supplier_history: 54279
- lots_without_items: 16
- item_rows_in_window: 2971651
- items_without_canonical_okpd2: 239
- items_flagged_missing_okpd2: 238
- items_flagged_invalid_okpd2: 1
- items_too_shallow_for_group: 553
- items_malformed_group: 0
- items_missing_product_name: 114
- supplier_history_rows_in_window: 1010107
- excluded_supplier_history_rows: 131
- supplier_identity_mismatch_rows: 0
- deduplicated_supplier_relation_rows: 31
- history_date_mismatch_rows: 0
- ais_gz_history_rows: 279031
- em_history_rows: 731076
- relevant_organizer_supplier_identifiers: 44196
- rejected_organizer_supplier_identifiers: 22

## Data-quality limitations

- Supplier relations are lot-level evidence; a supplier is not proven to have supplied each matching item in a mixed-category lot.
- AIS_GZ contains observed winner rows only; EM contains observed winner and non-winner rows. Neither establishes complete participant coverage or fulfilled deliveries.
- Canonical history already collapses duplicate (lot_id, supplier_inn) source rows; item rows intentionally retain duplicates.
- OKPD2 hierarchy is the existing canonical normalization, not a new taxonomy verification or correction.
- Missing/invalid OKPD2 and shallow codes reduce branch coverage; missing/invalid identifiers reduce identity coverage.
- Customer count includes flagged identifiers; INN checksums establish syntax/control digits only, not verified legal identity.
- Group size varies; ranking favors broad evidence volume and is a shortlist for manual review, not a final suitability decision.
- Repeatable-read provides one run snapshot. Reruns require unchanged canonical data and normalization; ingestion manifests identify deliveries but are not a full database backup.

## Reproduction and source provenance

Run from the repository root with DATABASE_URL set (credentials are never written to reports):

```sh
python3 -m pip install -r coursework/supplier_radar_kg/requirements-kg.txt
python3 coursework/supplier_radar_kg/task1/build/01_profile_subset.py
```

Uses a REPEATABLE READ, READ ONLY transaction, checks server settings before reading data, and rolls back. The connection also sets default_transaction_read_only=on. No database/model changes are performed.

No wall-clock timestamp or credentials are included. Identical query results produce byte-identical artifacts. result_sha256 fingerprints the consumed metrics, quality counts and ingestion manifests, not every source row.

Canonical normalization version: 1.0.0. Result SHA-256: 3d2897aa5213405cf405c4bf5e925f9c88b56c58d95b5f51bbfcab86d340c2e7.

Ingestion manifests:

```json
[
  {
    "delivery_id": "2afa7461-1008-53a2-ad9a-65d7e0cec227",
    "notices_sha256": "093516677eb01120c1a034f37428589dbfd85a22cb91af6dd03866042128aba4",
    "suppliers_sha256": "e24ff84e63444a83bb36506382773f11dac076e08c72e9163c0bfa9e687bd51b",
    "items_sha256": "faca00b80a48c9cb5f81dccb32016f8dc4c236567b36dcc29823d82bf53aafda",
    "normalization_version": "1.0.0",
    "status": "complete"
  }
]
```

SQL parameters:

```json
{
  "start": "2024-01-01",
  "end": "2026-01-01",
  "valid_ids": "UUIDs accepted by canonical Python INN validation"
}
```

## Exact tables and SQL

Canonical tables: public.procurement_lot, public.procurement_item, public.supplier_history, public.supplier. Provenance only: public.ingestion_delivery. No enrichment tables are read.

### supplier_validation_input

```sql
WITH lots AS MATERIALIZED (
    SELECT lot_id, publish_date, customer_inn, platform, data_quality_flags
    FROM public.procurement_lot
    WHERE publish_date >= %(start)s::date AND publish_date < %(end)s::date
)
SELECT DISTINCT s.supplier_id, s.inn, s.data_quality_flags
FROM lots l
JOIN public.supplier_history h USING (lot_id)
JOIN public.supplier s ON s.supplier_id = h.supplier_id
WHERE s.origin = 'ORGANIZER_DATA'
ORDER BY s.supplier_id
```

### candidate_metrics

```sql
WITH lots AS MATERIALIZED (
    SELECT lot_id, publish_date, customer_inn, platform, data_quality_flags
    FROM public.procurement_lot
    WHERE publish_date >= %(start)s::date AND publish_date < %(end)s::date
),
items AS MATERIALIZED (
    SELECT i.item_id, i.lot_id, i.okpd2_group AS okpd2_prefix
    FROM public.procurement_item i JOIN lots l USING (lot_id)
    WHERE i.okpd2_code IS NOT NULL AND i.okpd2_group ~ '^[0-9]{2}\.[0-9]{2}$'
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
    WHERE h.supplier_id = ANY(%(valid_ids)s::uuid[])
        AND h.supplier_inn = s.inn AND s.origin = 'ORGANIZER_DATA'
        AND NOT (h.data_quality_flags && ARRAY['INVALID_INN_FORMAT', 'INVALID_INN_CHECKSUM']::text[])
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
```

### data_quality

```sql
WITH lots AS MATERIALIZED (
    SELECT lot_id, publish_date, customer_inn, platform, data_quality_flags
    FROM public.procurement_lot
    WHERE publish_date >= %(start)s::date AND publish_date < %(end)s::date
),
items AS MATERIALIZED (
    SELECT i.* FROM public.procurement_item i JOIN lots l USING (lot_id)
), relations AS MATERIALIZED (
    SELECT h.*, s.inn, s.origin,
           (h.supplier_id = ANY(%(valid_ids)s::uuid[])
        AND h.supplier_inn = s.inn AND s.origin = 'ORGANIZER_DATA'
        AND NOT (h.data_quality_flags && ARRAY['INVALID_INN_FORMAT', 'INVALID_INN_CHECKSUM']::text[])) AS accepted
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
        okpd2_group !~ '^[0-9]{2}\.[0-9]{2}$') AS items_malformed_group,
    (SELECT count(*) FROM items WHERE 'MISSING_PRODUCT_NAME' = ANY(data_quality_flags)) AS items_missing_product_name,
    (SELECT count(*) FROM relations) AS supplier_history_rows_in_window,
    (SELECT count(*) FROM relations WHERE NOT accepted) AS excluded_supplier_history_rows,
    (SELECT count(*) FROM relations WHERE supplier_inn <> inn) AS supplier_identity_mismatch_rows,
    (SELECT count(*) FROM relations WHERE 'DUPLICATE_SUPPLIER_RELATION' = ANY(data_quality_flags)) AS deduplicated_supplier_relation_rows,
    (SELECT count(*) FROM relations h JOIN lots l USING (lot_id)
        WHERE h.publish_date <> l.publish_date) AS history_date_mismatch_rows,
    (SELECT count(*) FROM relations WHERE platform = 'AIS_GZ') AS ais_gz_history_rows,
    (SELECT count(*) FROM relations WHERE platform = 'EM') AS em_history_rows
```

### ingestion_provenance

```sql
SELECT delivery_id, notices_sha256, suppliers_sha256, items_sha256,
       normalization_version, status
FROM public.ingestion_delivery ORDER BY delivery_id
```
