# Supplier Radar — Task 1 interactive catalogue

A local, English-language Streamlit defence experience over the committed Gate 2 graph. Eight chapters cover the project story, data catalogue, schema, three answered questions, evidence, reliability, code and a six-minute presentation route.

## Run

From the repository root, with Python 3.11 or newer:

```sh
python -m venv .venv
# Activate the environment for your shell.
python -m pip install -r coursework/supplier_radar_kg/task1/demo/requirements.txt
streamlit run coursework/supplier_radar_kg/task1/demo/app.py
```

Paths are resolved from the application files, so an absolute app path also works from another directory. No PostgreSQL, Neo4j, API key, network data fetch, external fonts or Task 2 input is needed. GitHub links are optional navigation; downloads use local files. The native Graphviz view uses Streamlit's bundled renderer; a system `dot` executable is not required.

## Recalculate and test

```sh
python coursework/supplier_radar_kg/task1/demo/query_engine.py
# Optional: place regenerated results elsewhere for byte comparison.
python coursework/supplier_radar_kg/task1/demo/query_engine.py --output-dir /tmp/task1-query-check
python -m pip install -r coursework/supplier_radar_kg/requirements-kg.txt
python -m pytest -q coursework/supplier_radar_kg/task1/tests
```

Tests include adversarial fixtures, real graph integrity, byte-equivalent saved outputs, every application chapter, all three query controls and an empty-result state. PostgreSQL tests skip unless their documented opt-in database variables are set. Gate 2 tests rebuild into temporary directories; the demo and query engine never rebuild a gate.

## Architecture

- `data_loader.py`: pins the graph manifest, verifies every payload hash, checks schemas/counts/typed endpoints/IDs/coverage and parses the verified bytes. Gate 1 null `\N`, doubled literal backslashes and JSON cells are decoded in that order. IDs, dates and prices stay strings.
- `query_engine.py`: follows actual CONTAINS, CLASSIFIED_AS, PARTICIPATED_IN and PUBLISHED endpoints; aggregates distinct lots before supplier/customer matching; writes deterministic CSV answers and a summary. No inferred supply edges.
- `visualizations.py`: schema and bounded evidence paths, with at most three displayed item nodes. Full matching evidence is available below each diagram.
- `presentation_content.py`: simple English narrative, repository links and the six-minute defence route.
- `app.py`: cached verified graph/engine, navigation, filters, results and evidence inspection.
- `neo4j_optional.py`: separately invoked Neo4j 5 import/equivalence runner. Never required or invoked by the application.

The resource cache changes when graph file names, modification times or sizes change. A new load verifies all hashes before use. Interactive query outputs are derived from the verified in-memory snapshot. Default saved results cover the selected manifest branch with thresholds 1 / 2 / 2. Tables use stable alphabetical identity order, **not rankings**.

## Interpretation

Q1 returns suppliers with relevant lot history, separating winning lots and non-winning canonical history records. Q2 returns supplier–customer–OKPD2-group combinations with at least two distinct lots by default. Q3 returns suppliers with at least two distinct relevant lots. Thresholds and category, supplier and customer filters are adjustable.

Q2 keeps the README's original customer/supplier question and the defence's repeated-relationship phrasing. “Served” and “supplying” are question wording, not a finding of fulfilled delivery. Supplier history belongs to lots, not individual products. Category selection includes the selected code and its dot-delimited descendants, using actual category properties.

The real CSV results contain 2,887 Q1 suppliers, 7,739 repeated Q2 combinations involving 868 suppliers, and 1,783 Q3 suppliers. These counts include the graph's retained flagged supplier; Gate 0's valid-INN-only counts are intentionally different. The interface reads counts from the current verified manifest and engine rather than hardcoding reference values.

No human source verification is claimed. `results/manual_verification_template.md` supplies source fingerprints, row numbers and paths for a later reviewer. Raw source records are not exposed through invented links.

## Execution status

CSV queries and tests are verified locally. Cypher files are supplied as equivalents; Neo4j/Cypher execution was **not performed**. No Neo4j executable or running Docker daemon was available. See `../queries/README.md` for the optional import/execution path and parameter contract.
