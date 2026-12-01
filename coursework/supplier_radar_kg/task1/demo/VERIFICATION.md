# Task 1 catalogue and query verification

Verified on 2026-12-01. Source branch: `course/kg-task1-marwan`.

## Focused test suite

Command: `python -m pytest -q coursework/supplier_radar_kg/task1/tests`.

Final outcome: **128 passed, 5 skipped in 27.03 seconds** using Python 3.11, the dedicated demo requirements and the existing KG test requirements. The five skipped tests are explicitly optional PostgreSQL execution checks; no PostgreSQL was accessed.

Coverage includes graph integrity and counts, null/backslash/JSON parsing, distinct-lot counting, winner/non-winner separation, supplier/customer multi-hop matching, unresolved-customer exclusion, category filtering, exact provenance, repeatable saved outputs, every Streamlit chapter, all three questions, filters and empty results.

## Streamlit startup and browser check

`streamlit run coursework/supplier_radar_kg/task1/demo/app.py --server.headless true --server.address 127.0.0.1 --server.port 8501 --browser.gatherUsageStats false` started successfully.

`/_stcore/health` returned HTTP 200 with `ok`; `/` returned HTTP 200. Browser inspection confirmed the opening story, schema, actual Q1 answer, lot-level evidence and the Q2 answer of 7,739 combinations. No browser console errors were observed. Visual QA corrected text contrast for an inherited dark theme; typography, labels and bounded diagrams remain readable. Streamlit AppTest exercises all seven chapters, all questions and the empty-result state.

## Frozen artifacts and scope

Compared all 20 files in `graph/` and `data/subset/` with SHA-256 values captured before implementation: **zero changed files**. Git diff also shows no changes to either directory or the production backend/frontend. Gates 0–2 were not rebuilt in place; existing Gate 2 tests rebuild only into temporary test directories. No Task 2 work, Top 10, enrichment or external API input was added.

Graph fingerprint: `34421f191566be599d1528769e434f3b583250cbed9265c23462a8862e9fe1e7`.

## Actual query results

Default scope is the manifest-selected group 26.20. Q1: **2,887 suppliers**. Q2: **7,739 supplier–customer–branch combinations involving 868 suppliers** with at least two lots. Q3: **1,783 suppliers** with at least two lots. These include the graph’s retained flagged supplier; valid-INN-only Gate 0 figures are different by design. Ordering is alphabetical identity order, not a ranking.

### Q1 — first two actual rows

| Supplier INN | Customer INN | Distinct lots | Winning lots | Non-winning records | Example supporting lot IDs |
|---|---|---:|---:|---:|---|
| 010514641619 | — | 15 | 4 | 11 | 5045719, 5150717, 5167050 |
| 020701291463 | — | 2 | 2 | 0 | 5179291, 5197511 |

[Complete Q1 CSV](../results/q1_results.csv). Full rows contain all supporting lot IDs and dates, entity types, example products and OKPD2 codes.

### Q2 — first two actual rows

| Supplier INN | Customer INN | Distinct lots | Winning lots | Non-winning records | Example supporting lot IDs |
|---|---|---:|---:|---:|---|
| 023602776504 | 7826095584 | 2 | 2 | 0 | 5239108, 5803308 |
| 026611190550 | 7810248531 | 2 | 0 | 2 | 5696020, 5696045 |

[Complete Q2 CSV](../results/q2_results.csv). Full rows contain all supporting lot IDs and dates, entity types, example products and OKPD2 codes.

### Q3 — first two actual rows

| Supplier INN | Customer INN | Distinct lots | Winning lots | Non-winning records | Example supporting lot IDs |
|---|---|---:|---:|---:|---|
| 010514641619 | — | 15 | 4 | 11 | 5045719, 5150717, 5167050 |
| 020701291463 | — | 2 | 2 | 0 | 5179291, 5197511 |

[Complete Q3 CSV](../results/q3_results.csv). Full rows contain all supporting lot IDs and dates, entity types, example products and OKPD2 codes.

## Remaining limitations

- Cypher/Neo4j execution was **not performed**. No Neo4j executable or working Docker daemon was available. The optional importer/runner is provided and syntax-compiled, but is not runtime-tested against Neo4j.
- Manual organizer-source verification was **not performed**. The worksheet contains real source references and blank reviewer/outcome fields.
- Lot participation and observed winning do not prove completed delivery or item-level supply. No direct supplier-to-item edge is inferred.
- AIS_GZ and EM have different observed history coverage. Missing customers and flagged identifiers remain visible.
- CSV execution is local and verified. Runtime needs installed Python dependencies; original raw organizer records are not distributed by the app.

## New and modified files

All paths below are relative to Task 1. Existing empty Cypher placeholders were completed; the original Q2 filename is retained as a compatibility query. Frozen graph documentation is intentionally preserved.

- [README.md](../README.md)
- [queries/q1_suppliers_by_category.cypher](../queries/q1_suppliers_by_category.cypher)
- [queries/q2_customer_supplier_paths.cypher](../queries/q2_customer_supplier_paths.cypher)
- [queries/q3_repeated_supplier_evidence.cypher](../queries/q3_repeated_supplier_evidence.cypher)
- [demo/README.md](../demo/README.md)
- [demo/VERIFICATION.md](../demo/VERIFICATION.md)
- [demo/__init__.py](../demo/__init__.py)
- [demo/app.py](../demo/app.py)
- [demo/data_loader.py](../demo/data_loader.py)
- [demo/neo4j_optional.py](../demo/neo4j_optional.py)
- [demo/presentation_content.py](../demo/presentation_content.py)
- [demo/query_engine.py](../demo/query_engine.py)
- [demo/requirements.txt](../demo/requirements.txt)
- [demo/visualizations.py](../demo/visualizations.py)
- [queries/README.md](../queries/README.md)
- [queries/q2_supplier_customer_category.cypher](../queries/q2_supplier_customer_category.cypher)
- [results/manual_verification_template.md](../results/manual_verification_template.md)
- [results/q1_results.csv](../results/q1_results.csv)
- [results/q2_results.csv](../results/q2_results.csv)
- [results/q3_results.csv](../results/q3_results.csv)
- [results/query_summary.json](../results/query_summary.json)
- [results/validation_report.json](../results/validation_report.json)
- [tests/test_demo_queries.py](../tests/test_demo_queries.py)

## Catalogue cleanup verification

The catalogue now has seven sections, numbered 01–07, and opens on Welcome to Supplier Radar. The application contains only the project catalogue, data, schema, questions, evidence, reliability and reproducibility sections.

### Focused tests

`python -m pytest -q coursework/supplier_radar_kg/task1/tests`: **128 passed, 5 skipped in 27.04 seconds**. The skips remain the optional PostgreSQL checks. The application smoke test asserts the seven exact navigation labels, the default Welcome page and the absence of rehearsal controls on every page.

### Streamlit sections

Streamlit was restarted successfully. Both `/` and `/_stcore/health` returned HTTP 200. Browser inspection exercised all seven sections and confirmed that the existing typography, colours, schema and evidence diagrams remain intact. No browser console errors were observed.

### Interface content

The sidebar ends at 07. Timing, speaking instructions, preparation accordions and script downloads are absent. The unused content structure, import and quote-only style were removed. A source scan found no rehearsal references in application code or catalogue documentation.

### Evidence and query preservation

All 36 protected graph, frozen export, result, query and build files retain their pre-cleanup SHA-256 values. The three question definitions and all 44 code-catalogue entries and GitHub links are unchanged. The evidence-explorer and artifact-download functions are unchanged. Browser checks confirmed Q1 = 2,887 suppliers, Q2 = 7,739 combinations and Q3 = 1,783 suppliers, with supporting-lot selectors and source links available.

### Files changed by this cleanup

- [demo/app.py](../demo/app.py)
- [demo/presentation_content.py](../demo/presentation_content.py)
- [tests/test_demo_queries.py](../tests/test_demo_queries.py)
- [demo/README.md](../demo/README.md)
- [demo/requirements.txt](../demo/requirements.txt) — descriptive comment only; dependency versions are unchanged.
- [demo/VERIFICATION.md](../demo/VERIFICATION.md)
- [README.md](../README.md)
