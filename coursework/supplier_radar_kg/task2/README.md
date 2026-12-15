# Task 2 — Gate 3: frozen Top 10 suppliers

Gate 3 freezes the ten suppliers that later website questions will use. It ranks only verified Task 1 procurement evidence for OKPD2 category **26.20**. It does not discover websites or collect external text.

Task 1 graph files, query results, production code, and the Streamlit catalogue are inputs. This gate does not rewrite them.

## Selection rules

The population is `QueryEngine.suppliers_by_category("26.20")` over the hash-verified Gate 2 graph.

A supplier stays in the population only when all of the following hold:

- `app.shared.normalize.normalize_inn` accepts the preserved INN string (10 or 12 ASCII digits and a valid FNS checksum);
- the supplier node has no `INVALID_INN_FORMAT` or `INVALID_INN_CHECKSUM` flag;
- `origin` is `ORGANIZER_DATA`;
- every history edge for that supplier repeats the same INN and has neither invalid-INN flag.

KPP, missing optional fields, and other non-INN flags do not define identity. A valid checksum is not a registry lookup.

Ranking order:

1. distinct relevant procurement lots, descending;
2. latest relevant lot publication date, descending;
3. INN ascending as a digit string.

A lot counts once. Extra product rows, repeated history rows, winner counts, and non-winner counts do not move a supplier up or down. Website availability is not an input. The latest date is `ProcurementLot.publish_date` as already aggregated by the Task 1 engine.

The reported winner count, non-winner record count, supporting lot IDs, and OKPD2 codes are audit fields. Supplier node IDs and INNs stay strings.

## Reproduce

From the repository root:

```sh
python3 coursework/supplier_radar_kg/task2/build/04_select_top10.py
python3 -m pytest -q coursework/supplier_radar_kg/task1/tests coursework/supplier_radar_kg/task2/tests
```

The selector loads `coursework/supplier_radar_kg/task1/graph`, checks the committed manifest SHA-256 and graph SHA-256, and writes:

- `data/top10/top10_suppliers.csv`
- `data/top10/top10_manifest.json`

The manifest records the source graph hash, Gate 1 and Task 1 commits, the category, the selection criteria, the CSV SHA-256, and the reproducibility limits. It does not embed its own file hash. The same verified graph bytes produce byte-identical files. No database, network, search API, or language model is used.

## Limits

Lot participation does not prove that a supplier delivered every item. AIS_GZ and EM do not provide complete participant coverage. This sample is an evidence-volume freeze for the next gate, not a quality or suitability ranking.

Gate 3 stops at this frozen sample. Gate 4 reads it and does not recalculate it.

## Gate 4 — website discovery and identity resolution

Gate 4 asks whether each frozen supplier has a public website that belongs to the same legal entity or individual entrepreneur. It does not answer Q4 or Q5, classify supplier roles, or add graph relationships.

The search client is the existing `BraveSearchApi` parser and endpoint. Host classes come from `classify_host`. Visible INN checks reuse `_self_identified`. Page retrieval reuses `HttpFetcher`, including its timeout, one bounded retry, and robots policy. The credential is `BRAVE_SEARCH_API_KEY` in the environment. It is not stored in the repository.

```sh
python3 coursework/supplier_radar_kg/task2/build/05_discover_websites.py
python3 coursework/supplier_radar_kg/task2/build/06_verify_identities.py
python3 -m pytest -q coursework/supplier_radar_kg/task1/tests coursework/supplier_radar_kg/task2/tests
```

`05` is the only network stage. If the Brave credential is absent, it writes a blocker, zero search hits, and ten `UNRESOLVED` supplier rows. It does not invent sites or page text. `06` repeats the identity judgement from the cached hits and `snapshots/pages.jsonl` and does not open a connection.

A website is `VERIFIED` only when its visible text contains the exact frozen INN, or when it shows the same normalized public name together with an OGRN or KPP already read beside that INN on a fetched page. A matching name alone stays `CANDIDATE`. Registry, directory, marketplace, and procurement hosts are not official websites. Supplier outcomes are `VERIFIED_WEBSITE` or `UNRESOLVED`. All ten suppliers remain in the output.

The committed `data/web/` files are the live run: 58 Brave queries and 52 page fetches. The API credential is read from the environment and is not stored. No candidate passed as an official company website. Public names were kept only when a retrieved page showed that name beside the exact INN and was not a multi-company list. Fixture tests use synthetic pages and are not this sample's evidence.

Checksum-valid INNs are still not a registry lookup. Lot participation is not delivery. This gate stops before role or product extraction.
