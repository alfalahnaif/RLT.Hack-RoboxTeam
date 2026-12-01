# Three Task 1 questions — execution and semantics

The verified execution path is `../demo/query_engine.py`. It reads only the committed graph CSV files after hash verification. Saved actual answers are in `../results/`. **The Cypher equivalents have not been executed in this environment.** The frozen Gate 2 README describes the state of that gate and is preserved unchanged; the query deliverable is documented here.

| Question | Cypher file | Saved answer | Default distinct lots |
|---|---|---|---:|
| Which suppliers participated in or won procurements containing products from the selected OKPD2 category? | `q1_suppliers_by_category.cypher` | `../results/q1_results.csv` | 1 |
| Which suppliers repeatedly served customers purchasing products from the same OKPD2 branch? | `q2_supplier_customer_category.cypher` | `../results/q2_results.csv` | 2 |
| Which suppliers have repeated historical evidence of supplying products in the selected procurement category? | `q3_repeated_supplier_evidence.cypher` | `../results/q3_results.csv` | 2 |

The original Q2 README wording is: “Which customers purchased products from the same OKPD2 branch, and which suppliers served these customers?” The implementation answers that customer/supplier path and applies the requested repeated-evidence threshold. `q2_customer_supplier_paths.cypher` preserves the original filename as an equivalent compatibility entry.

## Plain English logic

1. Q1: Find items classified under the selected code (including dot-delimited descendants). Follow CONTAINS back to each lot and PARTICIPATED_IN back to suppliers. Remove item fan-out before counting lots or history statuses.
2. Q2: Follow the same path, then require a PUBLISHED relationship from a recorded customer to the same lot. Group by supplier, customer and the category's actual `okpd2_group`. Require two distinct lots by default. Lots with unresolved customers are excluded, without removing them from Q1 or Q3.
3. Q3: Apply Q1's path and require two distinct lots by default. Three item rows in one lot remain one lot.

Winning counts mean distinct relevant lots with an observed `is_winner = 'true'` history edge. Non-winning counts mean canonical history records with `is_winner = 'false'`. All supporting original lot IDs and publication dates are retained as sorted JSON arrays; examples are the first three distinct nonempty product descriptions in lexical order, with all relevant classification codes. Result rows are ordered by supplier INN/stable ID; Q2 also orders by customer INN and group. These are evidence counts, not supplier rankings.

## Execute the verified CSV queries

```sh
python coursework/supplier_radar_kg/task1/demo/query_engine.py
```

Output is UTF-8 CSV with proper quoting and LF endings. Lists are JSON arrays inside quoted CSV cells. Read identifier columns as strings, for example with `pandas.read_csv(..., dtype=str, keep_default_na=False)`. The summary fingerprints each answer and states execution status. Regenerating with the same graph gives byte-identical results. The manual worksheet remains explicitly unverified.

## Cypher parameters and property contract

Neo4j 5.x queries require four parameters: `category` (default `'26.20'`), `supplier_id` (default null), `customer_id` (default null), and `min_lots` (1 for Q1, 2 for Q2/Q3). Supplier/customer filters use stable node IDs. A selected category must exist in the committed graph. App/CSV validation enforces this and positive thresholds. Setting `min_lots=1` in Q2/Q3 is exploratory and no longer means repeated evidence.

The query file headers include Neo4j Browser `:param` examples as comments. Execute those commands separately, then the query. Nodes use their five exact labels and a unique `node_id`; relationships use the four exact types and an `edge_id`. Canonical scalar properties, including booleans, are decoded **strings**. The queries deliberately compare winner values with `'true'` / `'false'`. Null is Neo4j null; JSON provenance is preserved as decoded JSON text because Neo4j properties cannot store nested maps. Empty strings remain empty.

## Optional explicit Neo4j path

No working Neo4j service was available during this implementation. The production Compose file has no Neo4j service, and the previous `neo4j/*.cypher` placeholders are not an importer. An optional Python driver path is supplied without making it an app dependency:

```sh
python -m pip install 'neo4j>=5.26,<6'
# Set NEO4J_USER and NEO4J_PASSWORD securely in the environment.
# Use a dedicated, initially empty local Neo4j 5 database.
python coursework/supplier_radar_kg/task1/demo/neo4j_optional.py \
  --uri bolt://localhost:7687 --database neo4j \
  --output-dir /tmp/task1-neo4j-check
```

It verifies graph files first, uses uniqueness constraints and MERGE on stable node/relationship IDs, and can be rerun against the same snapshot without duplicating it. It does not delete unrelated data or reconcile a different graph version; use a dedicated database. It runs the three Cypher files with default parameters, requires byte-equivalence with the saved CSV outputs, and only then records the executed status in the separate output directory. It refuses output directories inside Task 1. This optional path is provided but **not runtime-tested against Neo4j**; do not change the CSV summary's unexecuted Cypher status based on its existence.

## Academic limitations

Participation is not proof of delivery or fulfilment. A supplier's history connects to a lot, not directly to each product. AIS_GZ records observed winners; EM records observed winners and non-winners. Neither implies complete participant coverage. Flagged identifiers remain, and missing customers produce no fake nodes. Canonical history already collapses duplicate source relationships; identical item rows remain. No Top 10, Task 2 data or enrichment is produced.
