# Gate 1 — fixed structured export

Owner: Marwan M. Al-Falah.

Scope: canonical OKPD2 group 26.20; lot publish dates 2024-01-01 through 2025-12-31.
CSV files are a projection of existing Supplier Radar contracts, not a second procurement model or a graph.

## Rules

- **scope**: Manual fixed group 26.20; lot publish_date >= 2024-01-01 and < 2026-01-01. No LIKE/prefix broadening or item-date filtering.
- **lots**: Exactly one row per canonical lot with at least one matching item. Keep lots without history/customer INN and with other quality flags.
- **items**: Only non-null canonical OKPD2 codes with okpd2_group = 26.20 and no MISSING_OKPD2/INVALID_OKPD2 flags; validate code/group consistency using the existing normalizer. Preserve separate identical item lines and original UUIDs. No inference from raw codes or unrelated items in mixed-category lots.
- **supplier_history**: All canonical relations for selected lots, winners and non-winners, including flagged supplier INNs. No item-to-supplier attribution is inferred. No filtering on the denormalized history date.
- **suppliers**: Exactly the canonical supplier rows referenced by exported history. Preserve IDs, INNs and flags. Require organizer origin; do not read enrichment tables. The existing valid_supplier_inn_only config setting is Gate 0's valid-INN metric policy, not a Gate 1 history-deletion rule.
- **customers**: Unique non-null/nonempty recorded customer INNs, including flagged values. ID = UUIDv5(existing canonical NAMESPACE, 'customer:inn:' + exact INN). No names. Missing INN -> null customer_id and UNRESOLVED_MISSING_INN on the lot, with no fabricated customer. KPPs/identity flags/source references are distinct sorted aggregates from selected lots only.
- **categories**: Distinct canonical item codes plus referenced group 26.20, deduplicated by code. category_id = 'okpd2:' + code; no external names/taxonomy data.
- **ordering**: Rows sorted by stable ID as Unicode/ASCII strings; lots by lot_id. Derived sets sorted. Arrays already in canonical records retain their source order.
- **serialization**: UTF-8 without BOM, comma CSV, LF record endings, standard CSV quoting. Header excluded from CSV row counts. Null = \N; every non-null cell doubles literal backslashes (decode before parsing compact JSON arrays/objects). Booleans lowercase, dates ISO, Decimal fixed-point without float conversion. Empty strings remain empty.
- **publication**: Build in a sibling staging directory; validate files/counts/hashes/references before replacing an earlier complete export. Failure leaves previous exports intact. No run timestamps, DSN, or machine paths in output.

## File columns

- `lots.csv`: lot_id, id, procedure_id, publish_date, platform, subject, procedure_name_variant, start_price, reqnum, is_smp, customer_inn, customer_kpp, has_supplier_history, data_quality_flags, source_sha256, source_row_no, customer_id, customer_resolution, source_ref
- `items.csv`: item_id, lot_id, line_no, content_hash, product_name_raw, product_name_normalized, is_generic_type_name, okpd2_code_raw, okpd2_code, okpd2_depth, okpd2_section, okpd2_class, okpd2_subclass, okpd2_group, okpd2_subgroup, okpd2_kind, publish_date, data_quality_flags, source_sha256, source_row_no, source_ref
- `supplier_history.csv`: id, lot_id, supplier_id, supplier_inn, supplier_kpp, is_winner, platform, publish_date, coverage_semantics, data_quality_flags, source_sha256, source_row_nos, source_refs
- `suppliers.csv`: supplier_id, inn, entity_type, inn_region_code, origin, first_seen_publish_date, data_quality_flags
- `customers.csv`: customer_id, customer_inn, customer_kpps, data_quality_flags, source_refs
- `okpd2_categories.csv`: category_id, okpd2_code, okpd2_group, is_scope_group

Source references use the existing contract's dataset and 1-based data-row number. The separate source_sha256 column identifies the source file; history retains every source_row_nos entry. Customer source_refs identify the contributing lot and its source SHA/reference.

Null decoding: test for the exact cell \N first, otherwise replace each doubled backslash with one. Then JSON-decode data_quality_flags, source_row_nos, source_ref(s), and customer_kpps. An empty cell is an empty string, not null. Use a CSV parser for multiline names/subjects.

## Integrity and reproducibility

manifest.json contains file counts/hashes, exact SQL/parameters, config fingerprint, canonical normalization version, ingestion-delivery fingerprints, validations and limitations. It includes a one-document row count for itself; its own SHA is excluded to avoid self-reference and printed by the CLI. CSV counts exclude headers; README count is text lines. No timestamp, host path or credential is stored.

Rerun with the same canonical snapshot, code and config. From repository root:

```sh
python3 -m pip install -r coursework/supplier_radar_kg/requirements-kg.txt
# Set the existing Supplier Radar DATABASE_URL securely in the environment.
python3 coursework/supplier_radar_kg/task1/build/02_export_structured.py
```

A read-only role is recommended. The connection sets default_transaction_read_only=on and uses a verified REPEATABLE READ READ ONLY transaction followed by ROLLBACK. No DDL/DML/temp tables/migrations.

## Known limitations

- Lot-level supplier history is not proof that a supplier supplied each matching item or fulfilled a delivery.
- AIS_GZ records observed winners only; EM has observed winner/non-winner rows. Complete participant coverage is not established.
- Invalid INNs remain flagged; recorded customer identifiers and checksum validity are not independent legal-identity verification. Missing customers remain unresolved.
- Canonical history already collapses duplicate source relations; item duplicates remain. First-seen supplier dates can predate this subset.
- Lot dates determine selection; denormalized item/history date mismatches are retained and counted, not silently repaired.
- Source SHA-256 fingerprints identify ingestion deliveries, not the current content of every canonical database row. Reproduction requires preserving canonical data and normalization.
- The manifest hashes every other output file. Its own whole-file hash cannot be embedded in itself; the CLI prints its SHA-256 separately. README row_count is text lines; manifest row_count is one JSON document.
