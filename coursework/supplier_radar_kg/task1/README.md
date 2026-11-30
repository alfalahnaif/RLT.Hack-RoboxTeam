# Task 1 — Structured Procurement Knowledge Graph

Task 1 builds the initial Knowledge Graph from structured Supplier Radar procurement history.

No website text, Brave Search, LLM extraction, or Task 2 evidence is used in this stage.

## Gate 0 — implemented; category remains unfrozen

`build/01_profile_subset.py` profiles the **existing canonical PostgreSQL tables**;
it does not ingest organizer files, create a procurement model, or construct a graph.
It ranks observed OKPD2 groups (`XX.XX`) for manual review over
`2024-01-01 <= procurement_lot.publish_date < 2026-01-01`.

Use the same `DATABASE_URL` environment variable as Supplier Radar. The script
does not load `.env` automatically, matching `app.shared.config.database_url`.
Run from the repository root:

```sh
python3 -m pip install -r coursework/supplier_radar_kg/requirements-kg.txt
# Set DATABASE_URL securely in the environment, using the existing canonical DB.
python3 coursework/supplier_radar_kg/task1/build/01_profile_subset.py
```

An optional `--output-dir PATH` changes the report directory. A successful run
writes `data/subset_candidates.csv`, `data/subset_profile.json`, and
`data/subset_profile.md`. All candidates are retained in CSV/JSON; Markdown shows
the first 20. Unavailable configuration, connection, schema, or query failures
exit **2**, explain the failure without exposing the DSN, and leave existing
reports untouched. No statistics or recommendations are committed before a
successful real-data run. An accessible empty database produces an empty profile
with measured zero counts, rather than invented candidates.

### Metrics and selection policy

- Include every observed canonical `okpd2_group` matching `XX.XX` with a non-null
  canonical code and without `MISSING_OKPD2`/`INVALID_OKPD2` flags. Shallower codes
  cannot identify a group and are excluded; their count is reported.
- Count distinct `lot_id` and all relevant canonical item rows separately from
  supplier joins. Identical item lines remain separate rows. A mixed-category
  lot can belong to multiple branches; branch totals cannot be summed.
- Supplier identity is a distinct valid INN joined through `supplier_history`
  and `supplier`, with `supplier.origin = 'ORGANIZER_DATA'` and equal history and
  supplier INNs. Reuse `app.shared.normalize.normalize_inn` (no alternative INN
  model): unchanged canonical string, 10/12 ASCII digits and valid FNS checksum(s).
  Exclude invalid format/checksum flags on either supplier or history. KPP does
  not define identity. A valid checksum does not prove registry existence;
  the canonical rule even accepts zero-only strings.
- Repeated supplier evidence means the same valid INN in **at least two distinct
  relevant lots** in that branch and window. Winner and non-winner observations
  both count. Repeated item lines and duplicate source relations in one lot do
  not satisfy this rule.
- Customers are distinct non-null/nonempty `procurement_lot.customer_inn`, including
  flagged invalid identifiers. Missing customers affect only customer counts.
  Earliest/latest dates use relevant lot dates, not denormalized item/history dates.
- Missing supplier history, product name, KPP, price, subject, or customer INN does
  not remove an otherwise relevant item/lot. Groups with no valid suppliers remain
  visible with zero supplier counts.
- Rank by: meeting the support rule first; then repeated suppliers, distinct valid
  suppliers, distinct lots, item rows, customers (all descending); finally ASCII
  OKPD2 prefix ascending. Support means at least **10 valid suppliers and 10 repeated
  suppliers**, matching the existing unfrozen subset configuration. The first five
  supported groups are recommendations for review. There is no website or Task 2
  criterion, recency score, handpicked category, or automatic choice. These Gate 0
  ranking rules are separate from the future supplier Top 10 rules in `subset.yaml`.

### SQL, read-only access and reproducibility

The exact parameterized SQL lives in `SUPPLIERS_SQL`, `CANDIDATES_SQL`,
`QUALITY_SQL`, and `PROVENANCE_SQL` in the profiler and is copied verbatim into
each successful JSON/Markdown report. The query parameters are recorded too;
`valid_ids` is the UUID list obtained from canonical INN validation, not a
manually chosen supplier list.

| Table | Use |
|---|---|
| `public.procurement_lot` | Authoritative publish dates, lot IDs, customer INNs, platform, quality flags |
| `public.procurement_item` | Item row counts and canonical OKPD2 group membership |
| `public.supplier_history` | Existing deduplicated supplier-to-lot evidence and quality flags |
| `public.supplier` | Canonical INN identity, organizer origin, validation flags |
| `public.ingestion_delivery` | Delivery IDs, source SHA-256 values, normalization version and status only |

No enrichment table is accessed. Connections set
`default_transaction_read_only=on` before starting an explicit
`REPEATABLE READ READ ONLY` transaction. The profiler verifies the server's
read-only/isolation settings before data queries, then always rolls back.
It creates no tables, indexes, functions, temporary tables, or migrations.
Connection timeout is 10 seconds, lock timeout 5 seconds, and statement timeout
5 minutes. Use a SELECT-only PostgreSQL role where one is available.

Results, quality diagnostics, and manifests use the same database snapshot.
Reports omit volatile timestamps and credentials. Same input results and code
produce byte-identical reports; `result_sha256` covers consumed metrics, quality
counts and ingestion manifests. This is a result fingerprint, not a checksum of
every source row. Reproduction requires preserving the canonical dataset as well
as the code; a later ingestion can change the results.

### Data-quality diagnostics and limitations

Measured diagnostics include out-of-window lots, missing/flagged customer INNs,
lots without items/history, missing/invalid/shallow OKPD2, missing product names,
excluded supplier identities/relations, history INN/date mismatches, collapsed
source duplicates, and platform relation counts. Counts describe the entire
date-filtered canonical population, not just recommended branches; the total lot
count and out-of-window count are explicitly global. Some diagnostics overlap.

AIS_GZ history contains observed winner rows only; EM contains observed winner
and non-winner rows. Neither proves complete participant coverage or fulfilled
deliveries. A supplier-to-lot link does not establish that the supplier supplied
every item in a mixed-category lot. Canonical item duplicates remain, while
canonical history already collapses duplicate `(lot_id, supplier_inn)` pairs.
Missing/shallow classifications and invalid identifiers reduce coverage; customer
counts include flagged identifiers. Existing canonical normalization validates
classification shape/hierarchy, not the current official taxonomy. Ranking favors
evidence volume across groups of varying breadth and requires manual review.

### Focused checks

```sh
python3 -m pytest -q coursework/supplier_radar_kg/task1/tests
```

The default tests cover canonical INN validation, support boundaries, ranking and
ties, repeatable output, server read-only/isolation enforcement, rollback, CLI
errors and credential redaction, output generation, and leaving configuration
unfrozen. PostgreSQL execution checks are optional: set
`GATE0_TEST_DATABASE_URL` and rerun the same command. They exercise the real
candidate/quality SQL over statement-local `VALUES` fixtures, including date
boundaries, multiple items/suppliers, mixed-category lots, invalid identities and
zero-supplier groups. They use read-only transactions and execute **no DDL/DML**.
Synthetic test fixtures never become historical profiling artifacts.

Gate 0 stops here. The remaining build scripts and graph/Neo4j/Task 2 work are
outside this implementation.

## Planned graph entities

- Supplier
- Customer
- ProcurementLot
- ProcurementItem
- OKPD2Category

## Planned relationships

- Customer -> PUBLISHED -> ProcurementLot
- ProcurementLot -> CONTAINS -> ProcurementItem
- ProcurementItem -> CLASSIFIED_AS -> OKPD2Category
- Supplier -> PARTICIPATED_IN -> ProcurementLot

`PARTICIPATED_IN` stores the structured `is_winner` value.

## Task 1 questions

Q1. Which suppliers participated in or won procurements containing products from the selected OKPD2 category?

Q2. Which customers purchased products from the same OKPD2 branch, and which suppliers served these customers?

Q3. Which suppliers have repeated historical evidence of supplying products in the selected procurement category?

The Top 10 suppliers produced from structured history will be frozen for Task 2.
