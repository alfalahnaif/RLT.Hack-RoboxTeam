# Task 1 — Structured Procurement Knowledge Graph

Task 1 builds the initial Knowledge Graph from structured Supplier Radar procurement history.

No website text, Brave Search, LLM extraction, or Task 2 evidence is used in this stage.

## Gate 0 — implemented; selection approved after real-data profiling

The owner has manually fixed **26.20** for Task 1 after the real canonical
2024–2025 Gate 0 run: **19,938 lots**, **53,517 item rows**, **2,886 valid supplier
INNs**, **1,782 repeated suppliers**, and **2,544 recorded customers**. These are
user-confirmed Gate 0 reference figures, not measurements made by this checkout
or hard-coded Gate 1 expectations. `config/subset.yaml` now records `"26.20"`.
The Gate 0 profiler itself still only ranks candidates and never writes that file.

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
unchanged. PostgreSQL execution checks are optional: set
`GATE0_TEST_DATABASE_URL` and rerun the same command. They exercise the real
candidate/quality SQL over statement-local `VALUES` fixtures, including date
boundaries, multiple items/suppliers, mixed-category lots, invalid identities and
zero-supplier groups. They use read-only transactions and execute **no DDL/DML**.
Synthetic test fixtures never become historical profiling artifacts.

The Gate 0 profiler stops at candidate reporting. Gate 1 is documented below;
graph/Neo4j/Task 2 work remains outside the implemented gates.

## Gate 1 — fixed structured export only

`build/02_export_structured.py` exports the approved **26.20** subset into
`data/subset/`. It creates no graph, Neo4j artifacts, supplier Top 10, enrichment,
or Task 2 evidence. Production modules and database tables are unchanged.

From the repository root on the machine with the existing populated database:

```sh
python3 -m pip install -r coursework/supplier_radar_kg/requirements-kg.txt
# Set the same DATABASE_URL used by Supplier Radar securely in the environment.
python3 coursework/supplier_radar_kg/task1/build/02_export_structured.py
```

The exporter uses the existing `app.shared.config.database_url`, does not load
`.env` automatically, and does not print the DSN. Optional arguments are
`--config PATH` and `--output-dir PATH`; changing the fixed prefix or 2024–2025
window is rejected. Missing PostgreSQL/schema/provenance or invalid exports exit
2 without publishing fabricated, partial or header-only outputs. An empty scope
is rejected; successful files must come from a populated canonical snapshot.

### Exact selection and identity rules

- Read `public.procurement_lot`, `public.procurement_item`,
  `public.supplier_history`, and `public.supplier`; read
  `public.ingestion_delivery` only for source fingerprints/normalization. No raw
  tables, catalogs, enrichment tables, websites or external sources are read.
- Select lots using the **lot date** in `[2024-01-01, 2026-01-01)` and an `EXISTS`
  matching item with exact `okpd2_group = '26.20'`, a non-null canonical code, and
  neither `MISSING_OKPD2` nor `INVALID_OKPD2`. Export only those matching item rows;
  an unrelated item in a mixed-category lot never enters `items.csv`. Validate
  code/group consistency using the existing canonical OKPD2 normalizer. Preserve
  separate identical item lines, canonical UUIDs and source provenance.
- Export every selected lot once, preserving missing customer, subject, price,
  supplier coverage and other canonical quality values. Preserve original numeric
  precision, product names, raw codes and full flag arrays.
- Export **all canonical history relations for those lots**, including winners,
  non-winners and flagged supplier identifiers. Export exactly their referenced
  canonical suppliers, with organizer origin; fail if canonical history points at
  a non-organizer supplier or a different supplier INN. The existing config's
  `valid_supplier_inn_only` remains Gate 0's valid-supplier support/counting policy;
  it does not delete rows from this explicitly requested Gate 1 canonical-history
  export. Future consumers must inspect retained flags rather than assume every
  exported INN passed checksum validation.
- Derive one customer row per recorded non-null/nonempty exact INN, including
  flagged INNs. Use `uuid5(app.shared.ids.NAMESPACE, 'customer:inn:' + inn)`;
  KPP never defines identity. Aggregate distinct sorted KPPs and customer-related
  flags plus contributing lot/source references. Customer names are absent.
  A lot with missing INN has null `customer_id` and
  `UNRESOLVED_MISSING_INN`; no dummy customer is created.
- Categories are the distinct canonical codes and group referenced by the
  exported items, with stable `okpd2:<code>` keys and no invented taxonomy names.
- Item/history publish dates and supplier first-seen dates remain canonical even
  when different from the lot date or outside the selection window. Date drift
  is counted in the manifest; it does not silently change the selection.

The four canonical SELECTs and provenance SELECT are exact `SQL` constants in the
exporter, copied into the manifest with parameters. They use no DDL, DML,
migrations, database functions with side effects, or temporary tables. Connections
set `default_transaction_read_only=on`, then begin **REPEATABLE READ READ ONLY**,
verify server settings before data reads, and always `ROLLBACK`. Timeouts match
Gate 0: connection 10 seconds, lock 5 seconds, statement 5 minutes. All four
source projections and ingestion deliveries come from the same transaction.

### Output and integrity

| File | Contents |
|---|---|
| `lots.csv` | Canonical lots, derived customer reference/resolution, canonical source reference |
| `items.csv` | In-scope canonical items and source reference |
| `supplier_history.csv` | Canonical relations, all source row numbers and contract-shaped source references |
| `suppliers.csv` | Referenced canonical supplier identities only |
| `customers.csv` | Unique recorded customer INNs, deterministic IDs, KPP/flag aggregates and lot provenance |
| `okpd2_categories.csv` | Referenced codes and group 26.20, without external labels |
| `README.md` | Exact serialization, columns, rules, command and limitations |
| `manifest.json` | Scope, counts, hashes, config fingerprint, exact SQL, table names, normalization, source delivery fingerprints, validation and limitations |

CSV is UTF-8 without BOM, comma separated with LF record endings and standard
quoting. Data-row counts exclude headers and use a CSV parser, so embedded
newlines do not inflate counts. A null cell is `\N`; every non-null cell doubles
literal backslashes, making null distinct from an actual `\N` string and from
an empty string. Decode that layer first, then parse JSON array/object cells.
Dates use ISO, booleans `true`/`false`, and prices use exact Decimal text, not
floats. Rows use stable string ordering; derived sets are sorted.

The manifest records counts for all eight outputs. README count is logical text
lines; manifest count is one JSON document. SHA-256 covers all seven payload
files. A file cannot embed its own whole-file hash, so the manifest explicitly
excludes its own SHA and the CLI prints that digest separately. There are no
volatile timestamps, host paths or credentials in the output. Same input
snapshot, code and config yield byte-identical files.

Before publication, reread the CSVs and check stable-ID uniqueness, lot/item scope,
all foreign references, customer resolution, exact supplier/category/customer
coverage, and actual counts/hashes against the manifest. Build all files in a
sibling staging directory. Only after validation replace an earlier export;
restore it if publication fails. Refuse directories containing unrelated files.

Known limits remain: lot evidence is not item-level supply or fulfilled delivery;
platform history coverage is incomplete; invalid identifiers and missing names
are not repaired; delivery fingerprints do not replace a backup of canonical
rows. No real Gate 1 export has been executed in this environment.

### Gate 1 focused checks

```sh
python3 -m pytest -q coursework/supplier_radar_kg/task1/tests
```

Synthetic canonical fixtures test reference closure, null/empty/Unicode/Decimal
round-trips, duplicate item retention, invalid INN preservation, deterministic
reruns, manifest tampering, failure-safe publication, read-only snapshot guards,
configuration errors and credential redaction. Optional real PostgreSQL execution
tests use `GATE1_TEST_DATABASE_URL` and statement-local `VALUES` fixtures: no full
history, DDL, DML or persistent test tables are needed. Synthetic outputs stay in
test temporary directories and never become `data/subset/` artifacts.

The Gate 1 exporter stops after structured export. The frozen real subset was
published in commit `3845787b59d79a45c622726b6b6c39e6c51904b7`; Gate 2 reads those
committed files without PostgreSQL or re-exporting them.

## Gate 2 — deterministic local graph construction only

Run from the repository root:

```sh
python3 coursework/supplier_radar_kg/task1/build/03_build_graph.py
python3 -m pytest -q coursework/supplier_radar_kg/task1/tests/test_build_graph.py
```

The builder uses only the Python standard library. No database configuration or
network access is needed. The default input is the frozen `data/subset/`, and
output is `graph/`. `--input-dir` accepts a byte-identical mirror only;
`--output-dir` can select another graph destination. Input/output overlap is
rejected, and input files are never written.

The manifest is pinned to SHA-256
`46439e6d2c6a6b0cce55eefac63a1329c0309f7469b3bdf0b03b5e84128ab70b`
from the frozen Gate 1 commit. This supplies the trust anchor for the manifest's
own self-checksum exception. Verify all seven payload hashes and all eight file
counts before graph construction; parse the retained verified bytes. A mismatch
fails with exit code 2, before publishing a graph. There is no integrity-bypass
CLI option. No query, enrichment, website, LLM, Brave or Task 2 input is used.

### Mapping and provenance

| Node type | Preserved ID | Source |
|---|---|---|
| Supplier | `supplier_id` | `suppliers.csv` |
| Customer | `customer_id` | `customers.csv` |
| ProcurementLot | canonical UUID `id`; retain source `lot_id` property | `lots.csv` |
| ProcurementItem | `item_id` | `items.csv` |
| OKPD2Category | committed `category_id`, exactly `okpd2:<code>` | `okpd2_categories.csv` |

Each node retains every property column from its source CSV. Build only the four
requested relationships: Customer PUBLISHED ProcurementLot, ProcurementLot
CONTAINS ProcurementItem, ProcurementItem CLASSIFIED_AS OKPD2Category, and Supplier
PARTICIPATED_IN ProcurementLot. Resolve source `lot_id` references through the
committed canonical lot UUID; do not generate replacement node IDs.

Use the existing history `id` as each PARTICIPATED_IN edge ID. Preserve every
history column, including `is_winner`, `publish_date`, `platform`,
`coverage_semantics`, supplier INN/KPP, `source_refs`, `source_sha256`,
`source_row_nos` and quality flags. Other edge IDs are `edge:` plus the SHA-256 of
compact UTF-8 JSON `[relationship_type, source_id, target_id]`. Their provenance
comes directly from the corresponding item or lot. No supplier-to-item edges,
category hierarchy edges, or fulfilled-delivery claims are inferred.

Missing `customer_id` creates no PUBLISHED edge and no placeholder Customer.
Flagged supplier nodes remain, as frozen in Gate 1. An exported group-category
index node is retained even if no item references that code directly.

### Artifacts and reproducibility

Five node CSVs and four edge CSVs use explicit `node_id`/`node_type` or
`edge_id`/`relationship_type`/typed endpoint columns. All original property cells
retain Gate 1's null, backslash, JSON, date, boolean and Decimal representations.
The generated graph README specifies the full portable import contract. This is
an import-ready file representation; no Neo4j import is implemented.

`graph_manifest.json` records verified input hashes, frozen source commit,
schemas, counts, output hashes, validation results, source provenance and known
limitations. `graph_statistics.md` provides counts and the graph hash. The graph
hash is SHA-256 of compact sorted-key UTF-8 JSON containing the graph format
version, input-manifest SHA, and each of the nine sorted CSV filenames with its
SHA-256 and data-row count. Documentation and the manifest are outside that
content hash, avoiding self-reference.

Validate unique stable node/edge IDs, exact source coverage/cardinalities, allowed
endpoint types, no orphan references, original properties/provenance, and
unresolved-customer behavior. Reread staged CSVs and validate serialized counts,
hashes and schemas before replacing a prior build. Sort by stable IDs and write
UTF-8 with LF endings and no timestamps or host paths. Repeated builds from the
same frozen input produce byte-identical files.

Focused tests cover synthetic adversarial cases and the actual committed subset,
including its exact node/edge counts and graph hash. They need no PostgreSQL,
external APIs or graph database.

Gate 2 itself stops at graph construction. The offline query and presentation
deliverable below now answers Q1–Q3. Neo4j execution, `04_checks.py`,
`05_run_queries.py` and Task 2 remain unimplemented.

## Task 1 graph entities

- Supplier
- Customer
- ProcurementLot
- ProcurementItem
- OKPD2Category

## Task 1 graph relationships

- Customer -> PUBLISHED -> ProcurementLot
- ProcurementLot -> CONTAINS -> ProcurementItem
- ProcurementItem -> CLASSIFIED_AS -> OKPD2Category
- Supplier -> PARTICIPATED_IN -> ProcurementLot

`PARTICIPATED_IN` stores the structured `is_winner` value.

## Task 1 questions (answered by the offline query deliverable)

Q1. Which suppliers participated in or won procurements containing products from the selected OKPD2 category?

Q2. Which customers purchased products from the same OKPD2 branch, and which suppliers served these customers?

Q3. Which suppliers have repeated historical evidence of supplying products in the selected procurement category?

The Top 10 suppliers produced from structured history will be frozen for Task 2.

## Offline query deliverable and interactive defence catalogue

The eight-chapter [Streamlit catalogue](demo/README.md) presents the committed graph,
actual answers, source provenance, data-quality limits, code links and a six-minute
English defence route. It never modifies the frozen Gate 1 or Gate 2 artifacts.

```sh
python -m pip install -r coursework/supplier_radar_kg/task1/demo/requirements.txt
python coursework/supplier_radar_kg/task1/demo/query_engine.py
streamlit run coursework/supplier_radar_kg/task1/demo/app.py
python -m pytest -q coursework/supplier_radar_kg/task1/tests
```

The [query guide](queries/README.md) defines the original questions, counting rules,
parameters and optional Neo4j import path. The verified execution uses graph CSVs,
not Neo4j. Cypher equivalents are supplied but have **not been executed here**.
[Saved actual results](results/query_summary.json) contain 2,887 Q1 suppliers,
7,739 repeated Q2 supplier–customer–branch combinations involving 868 suppliers,
and 1,783 Q3 suppliers with at least two distinct lots. These include the one
retained flagged supplier; Gate 0's valid-INN-only figures differ by design.

“Served” and “supplying” in the questions refer to observed lot-level history;
the data does not prove fulfilment or supply of every item. The
[manual verification worksheet](results/manual_verification_template.md) remains
**not performed**. No Top 10 is frozen and no Task 2 work is started.
