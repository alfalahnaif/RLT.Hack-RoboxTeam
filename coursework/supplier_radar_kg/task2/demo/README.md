# Gate 9 — Task 2 interactive catalogue

A separate, read-only Streamlit application using Task 1’s navy, warm paper, teal and editorial typography. Eight chapters cover the workflow, fixed sample, website identity and corpus, Russian NLP, bounded graph neighborhoods, Q4, Q5 and final results/evaluation.

## Launch

```sh
cd /Users/marwan/Projects/RLT.Hack-RoboxTeam
coursework/supplier_radar_kg/task2/.venv/bin/python -m pip install -r coursework/supplier_radar_kg/task2/demo/requirements.txt
coursework/supplier_radar_kg/task2/.venv/bin/python -m streamlit run coursework/supplier_radar_kg/task2/demo/app.py --server.address 127.0.0.1 --server.port 8503 --server.headless true --browser.gatherUsageStats false
```

Open <http://localhost:8503>. Port 8502 is reserved for the existing annotation workbench. Use 8502 instead only when that application is stopped. Task 1 is unchanged and remains independent.

No PostgreSQL, Brave credential, website fetch, running Neo4j, Transformer inference or model weights are required. Clicking a source link opens the original URL; the application itself renders saved text offline.

## Evidence and integrity

`data_loader.py` verifies pinned Top 10 and Task 1 manifests, Gate 7 payload hashes, source manifest hashes, graph counts, typed endpoints, supplier/claim attribution, exact evidence spans and Q1–Q3 recorded hashes. It caches the verified artifact snapshot, with file metadata invalidating the cache when saved inputs change. Identifiers remain strings; CSV parsing handles quoted fields.

`visualization.py` builds small neighborhoods from real nodes and edges. Solid arrows are stored relationships, dashed arrows are inferred MAPPED_TO, and dotted arrows are explicitly labelled fact_id/page_id references. The stored CSV graph does not have direct ProductConcept→EvidenceClaim or TextPassage→WebPage edges. Reference arrows do not invent those relationships. Supplier and fact IDs constrain every web path, including category mappings.

The full saved Q4/Q5 supplier outcomes are loaded without rerunning extraction. Q4 catalogue exports omit raw aggregated evidence spans/URLs, which can contain held-out model answers. Interactive evidence, corpus examples, graph neighborhoods, candidate scores and development downloads use development passage IDs until a validated human gold freeze exists. The old prediction files are only checksum-checked for availability; they are never parsed into the display. Counts describing the full frozen experiment are kept separate from displayed development examples.

The evaluation panel rereads annotation state every ten seconds. Metrics are shown only when a human gold freeze hash matches a READY metrics artifact; otherwise it explicitly displays AWAITING_HUMAN_ANNOTATION. No accuracy values are synthesized from blank references. The gold workspace and all experiments are read-only to this app.

The saved answers use the Python engine. A later Neo4j parity artifact may update the recorded status; the catalogue never connects to Neo4j. Old unexecuted Cypher files are not treated as proof of execution.

## Verify

```sh
coursework/supplier_radar_kg/task2/.venv/bin/python -m pytest -q coursework/supplier_radar_kg/task2/tests/test_demo_catalogue.py
HF_HUB_OFFLINE=1 coursework/supplier_radar_kg/task2/.venv/bin/python -m pytest -q -rs coursework/supplier_radar_kg/task1/tests coursework/supplier_radar_kg/task2/tests
```

The [demonstration guide](DEMONSTRATION_GUIDE.md) provides a six-minute route. Actual test and browser results are recorded in VALIDATION.md after execution. No automatic commit or push is performed.
