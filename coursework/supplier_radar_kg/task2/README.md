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

## Gate 4B — identity-aware website recovery

Gate 4B keeps the Gate 4 files in `data/web/` as the first experiment and writes a second run to `data/web_v2/`. It does not replace a supplier, change the frozen sample, or answer Q4 or Q5.

The recovery has four stages. Stage A searches by the frozen INN and reads up to three distinct registry or directory pages. Stage B searches by a legal name only after that name was read from a fetched page, and those queries do not have to contain the INN. Stage C keeps an explicit website link only when it appears in the same passage as the exact INN. Stage D fetches each candidate page separately. A directory page is not an official website. KPP, a similar name, or a search snippet cannot verify one.

A website is verified only when its own page publishes the frozen INN as the operator's identifier, when it publishes the OGRN already tied to that INN and the same legal name, or when a resolved registry passage names the domain and the website shows that same legal name. Conflicting operator identifiers stay unresolved. Review seeds in `config/discovery_v2.yaml` are fetched leads with channel `INDEPENDENT_REVIEW_SEED`. They are not accepted results.

The Brave credential is `BRAVE_SEARCH_API_KEY`. It is not stored. If it is missing, a completed `data/web_v2/` collection is left unchanged.

```sh
python3 coursework/supplier_radar_kg/task2/build/07_recover_websites.py
python3 coursework/supplier_radar_kg/task2/build/08_verify_recovered_identities.py
python3 -m pytest -q coursework/supplier_radar_kg/task1/tests coursework/supplier_radar_kg/task2/tests
```

`07` is the only Gate 4B network stage. `08` repeats the judgement from `data/web_v2/snapshots/pages.jsonl` and does not open a connection. `comparison.json` keeps search hits, unique URLs, unique domains, and verified websites as separate counts.

## Final identity review and Gate 5 corpus

The review reads the frozen sample and the Gate 4B outcomes, then fetches only the URLs listed in `identity_review_lib.REVIEW_LEADS`. It does not run another web search and does not rewrite `data/web/` or `data/web_v2/`. A website is accepted only when the saved pages satisfy the check. For ООО «ПРО100СНАБ» that check is `VERIFIED_MULTI_SOURCE_IDENTITY`: Saby and OTC associate the frozen INN with the domain, the site policy names the operator, the Yandex-hosted page publishes the INN and OGRN, and the site and that page share a telephone number and a street. A different operator INN rejects the domain.

```sh
python3 coursework/supplier_radar_kg/task2/build/09_review_identities.py
python3 coursework/supplier_radar_kg/task2/build/10_build_corpus.py
python3 -m pytest -q coursework/supplier_radar_kg/task1/tests coursework/supplier_radar_kg/task2/tests
```

`10` collects pages only from websites the review accepted. Registry pages stay in the identity record and are not corpus evidence for Q4 or Q5. Passage text is the original Russian from one page. The annotation file leaves the human fields blank. The development and evaluation split can contain the same companies, so it is not a test of unseen suppliers.

## Gate 6 — extraction and entity linking

Gate 6 reads the verified corpus and writes evidence-backed claims. It does not change the Task 1 graph, answer Q4 or Q5, or fill the human annotation fields.

Rules and thresholds come from `config/extraction.yaml`. The baseline uses exact expressions. The improved method adds pymorphy3 lemmas and RapidFuzz scores, and it keeps the original Russian span. A role is rejected when the same window is a negation, a refill or repair service, or a third-party manufacturer. An OKPD2 code is an inferred link to a code that exists in the frozen 26.20 graph and the official index. A cartridge mention stays unresolved because no 26.20 name states that word. Cosine similarity from TF-IDF is recorded separately and is not a probability.

`intfloat/multilingual-e5-small` was not executed. `sentence_transformers` is not installed, and the manifest records that blocker. Morphology and fuzzy scores are not a substitute for that model.

Development passages are the only passages used to adjust rules. `evaluation/method_freeze_manifest.json` is written before the locked held-out files. Those held-out files are not an accuracy result.

```sh
python3 coursework/supplier_radar_kg/task2/build/11_extract_baseline.py
python3 coursework/supplier_radar_kg/task2/build/12_extract_improved.py
python3 coursework/supplier_radar_kg/task2/build/13_link_entities.py
python3 -m pytest -q coursework/supplier_radar_kg/task1/tests coursework/supplier_radar_kg/task2/tests
```

Packages for this gate are listed in `requirements-extraction.txt`. The extraction does not use PostgreSQL.

## Gate 6B — Transformer linking

Gate 6B leaves `data/extraction/` and `evaluation/method_freeze_manifest.json` as the Gate 6 record. The new run is `data/extraction_v2/`. It uses the same verified passages and the same development split.

The encoder is the pinned `intfloat/multilingual-e5-small` revision `614241f622f53c4eeff9890bdc4f31cfecc418b3` from `backend/semantic_model.lock.json`. Queries use `query: ` and taxonomy texts use `passage: `. Vectors are L2-normalized 384-dimensional cosine scores on CPU. Weights stay in `coursework/supplier_radar_kg/task2/.cache/`, which is gitignored.

Official category titles and historical procurement phrases are stored separately. The seed index does not contain official inclusion or exclusion notes, so a cartridge is not assigned to `26.20.40.120` merely because that code’s historical phrases contain the word. A code is accepted only with lexical support, a cosine of at least 0.78, and a margin of at least 0.03 over the next eligible code. TF-IDF is recorded and is not an acceptance score.

```sh
python3 -m venv coursework/supplier_radar_kg/task2/.venv
coursework/supplier_radar_kg/task2/.venv/bin/pip install -r coursework/supplier_radar_kg/task2/requirements-extraction.txt
HF_HUB_OFFLINE=1 coursework/supplier_radar_kg/task2/.venv/bin/python coursework/supplier_radar_kg/task2/build/14_run_extraction_v2.py
HF_HUB_OFFLINE=1 coursework/supplier_radar_kg/task2/.venv/bin/python coursework/supplier_radar_kg/task2/build/14_run_extraction_v2.py --holdout
python3 -m pytest -q coursework/supplier_radar_kg/task1/tests coursework/supplier_radar_kg/task2/tests
```

The first command writes the development comparison. `--holdout` writes locked predictions after the freeze file and does not change thresholds. `RUN_E5=1` runs the model smoke test.

## Gate 7 — enriched graph and Q4–Q5

Gate 7 does not rewrite the Task 1 CSVs. It adds `graph/` and `results/` beside them. Web facts are the frozen Method C decisions applied to every verified passage. Thresholds are not changed, and the Gate 6B held-out files are checked before and after the build.

A shared role or product node can be used by more than one supplier. Each accepted fact has its own evidence claim and edge. An inferred OKPD2 link is a `MAPPED_TO` edge with fact state `INFERRED`. Ambiguous and unresolved candidates stay in `graph/unresolved_claims.jsonl`. Refill and service relations are not supply. A compatibility mention is not a sale.

Q1–Q3 run on the Task 1 graph only. Q4 and Q5 run in Python. The Cypher files are saved and were not executed. Human review fields stay blank.

```sh
HF_HUB_OFFLINE=1 coursework/supplier_radar_kg/task2/.venv/bin/python coursework/supplier_radar_kg/task2/build/15_build_enriched_graph.py
python3 coursework/supplier_radar_kg/task2/build/16_run_enriched_queries.py
python3 -m pytest -q coursework/supplier_radar_kg/task1/tests coursework/supplier_radar_kg/task2/tests
```

## Gate 8A — blinded evaluation package

Gate 8A freezes held-out predictions for the existing baseline, morphology, and E5 methods. It writes them under `evaluation/v2/` and does not replace the Gate 6B held-out files. The annotation sheets contain the passage text and source URL only. Scientific scores stay `AWAITING_HUMAN_ANNOTATION` until a person completes those sheets. Neo4j was not running, so the saved Cypher queries remain unexecuted.

```sh
HF_HUB_OFFLINE=1 coursework/supplier_radar_kg/task2/.venv/bin/python coursework/supplier_radar_kg/task2/build/17_prepare_evaluation.py
python3 coursework/supplier_radar_kg/task2/build/18_validate_annotations.py
python3 coursework/supplier_radar_kg/task2/build/19_score_evaluation.py
python3 coursework/supplier_radar_kg/task2/build/20_analyze_results.py
```

The blind annotation screen is separate from the Task 1 catalogue:

```sh
coursework/supplier_radar_kg/task2/.venv/bin/python -m streamlit run coursework/supplier_radar_kg/task2/evaluation/annotation_app/app.py --server.headless true --server.address 127.0.0.1 --server.port 8502 --browser.gatherUsageStats false
```

It writes drafts under `evaluation/annotation_workspace/`. It does not fill the 87 passages and it does not calculate scores.

## Gate 9 — Task 2 interactive catalogue

The separate [eight-chapter Task 2 catalogue](demo/README.md) presents saved discovery, verified identities, development NLP/E5 scores, bounded graph paths and the actual Q4/Q5 outcomes. It does not modify Task 1, rerun experiments, invoke a model or use a live external API. Held-out model evidence stays hidden until validated human gold is frozen. Pending evaluation is explicit.

```sh
coursework/supplier_radar_kg/task2/.venv/bin/python -m streamlit run coursework/supplier_radar_kg/task2/demo/app.py --server.address 127.0.0.1 --server.port 8503
```

Port 8503 keeps the existing annotation workbench on 8502 independent. See the [supervisor demonstration guide](demo/DEMONSTRATION_GUIDE.md) and [actual validation report](demo/VALIDATION.md). Changes are left uncommitted for the repository owner.
