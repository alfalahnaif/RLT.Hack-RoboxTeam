# Task 1 — Gate 2 graph artifacts

Owner: Marwan M. Al-Falah.

Input is exclusively the committed real Gate 1 subset from `3845787b59d79a45c622726b6b6c39e6c51904b7`. Its manifest is pinned by SHA-256 `46439e6d2c6a6b0cce55eefac63a1329c0309f7469b3bdf0b03b5e84128ab70b`; every payload hash and count is checked before construction. No database, websites, enrichment, LLMs or Task 2 data are used.

## Import-ready file contract

These are portable node/relationship CSV projections. No Neo4j connection/import or query is implemented. Load nodes keyed by node_id with node_type; load relationships by edge_id using source_id/target_id and their types. All files have headers, UTF-8 without BOM, standard comma CSV quoting and LF record endings.

Every original node CSV property column is retained. ProcurementLot node_id is the existing canonical lot UUID (id); the original lot_id remains a property and is used to resolve input references. Supplier/Customer/ProcurementItem IDs are their committed stable IDs. Category IDs are the unchanged committed okpd2:<code> values, including the group index entry.

Input property cells are copied without reinterpreting prices, identifiers, flags or source JSON. Gate 1's cell encoding is preserved: the exact cell \N is null; otherwise decode doubled backslashes before parsing JSON arrays/objects. Empty strings stay empty; JSON, dates, booleans and Decimal text retain their Gate 1 representation. Use a CSV parser for embedded newlines.

## Nodes

- `nodes_suppliers.csv`: Supplier; node_id from `supplier_id` in `suppliers.csv`.
- `nodes_customers.csv`: Customer; node_id from `customer_id` in `customers.csv`.
- `nodes_procurement_lots.csv`: ProcurementLot; node_id from `id` in `lots.csv`.
- `nodes_procurement_items.csv`: ProcurementItem; node_id from `item_id` in `items.csv`.
- `nodes_okpd2_categories.csv`: OKPD2Category; node_id from `category_id` in `okpd2_categories.csv`.

## Relationships

- `edges_published.csv`: (Customer)-[:PUBLISHED]->(ProcurementLot).
- `edges_contains.csv`: (ProcurementLot)-[:CONTAINS]->(ProcurementItem).
- `edges_classified_as.csv`: (ProcurementItem)-[:CLASSIFIED_AS]->(OKPD2Category).
- `edges_participated_in.csv`: (Supplier)-[:PARTICIPATED_IN]->(ProcurementLot).

PUBLISHED exists once per resolved lot; missing customer_id creates neither a node nor an edge. CONTAINS and CLASSIFIED_AS each exist once per item, linked to its recorded lot and exact code. PARTICIPATED_IN exists once per canonical history row, using its existing id as edge_id and retaining every history property: is_winner, publish_date, platform, coverage_semantics, supplier INN/KPP, source_refs, source_sha256, source_row_nos and quality flags. Winners and non-winners remain distinct observations.

Other edge IDs are edge: + SHA-256 of compact, sorted-key UTF-8 JSON [relationship_type, source_id, target_id]. Their provenance comes from the corresponding lot or item. No supplier-to-item, customer-to-supplier, or category hierarchy relationship is inferred. Nodes and edges are sorted by decoded stable ID.

## Validation and hashes

graph_manifest.json records the frozen commit, all verified input hashes (including the manifest's pinned hash), output schemas/counts/hashes, allowed endpoint types, data limitations, statistics and validation results. graph_statistics.md is the human-readable count/hash report. The graph hash is SHA-256 of compact sorted-key UTF-8 JSON containing graph_format_version, input_manifest_sha256 and csv_files; csv_files maps each of the nine sorted CSV filenames to its sha256 and row_count. Documentation and the graph manifest are excluded from that content hash to avoid self-reference. The manifest hashes every output payload except itself.

Checks enforce canonical node identity/property preservation, unique node/edge IDs, exact cardinalities, valid endpoint IDs/types, no orphan references, canonical relationship provenance, unresolved-customer behavior, and deterministic sorting. Isolated group index nodes are retained; they do not constitute orphan references.

Build files in a sibling staging directory and verify the serialized graph before replacing a prior complete build. Refuse input/output overlap and unrelated output files. Failures do not modify the frozen subset. No timestamps, machine paths or credentials are stored.

## Rebuild

```sh
python3 coursework/supplier_radar_kg/task1/build/03_build_graph.py
```

The builder uses only the Python standard library. --input-dir permits a byte-identical mirror of the frozen subset; it cannot change the trust anchor. --output-dir changes the graph destination. Gate 2 ends at these files; Neo4j import, 04_checks.py, 05_run_queries.py and Task 2 remain outside this gate.
