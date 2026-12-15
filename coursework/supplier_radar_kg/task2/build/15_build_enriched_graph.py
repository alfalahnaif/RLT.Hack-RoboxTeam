#!/usr/bin/env python3
"""Build the Task 2 graph delta from frozen Method C. Task 1 files are not rewritten."""
from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from enriched_graph_lib import build_tables, file_sha256, write_csv
from extraction_lib import admit, load_passages, sha256, split_ids, verified_inns, write_jsonl

ROOT = Path(__file__).resolve().parents[1]
TASK1 = ROOT.parent / "task1"
GRAPH = ROOT / "graph"
HOLDOUT = [
    ROOT / "data" / "extraction_v2" / "holdout_predictions.jsonl",
    ROOT / "data" / "extraction_v2" / "holdout_category_links.jsonl",
]
EXPECTED_HOLDOUT = {
    "holdout_predictions.jsonl": "d12e0bacd41ca6a104f3d7ade3e3d8e5962b9a2162f88e80c97d5fab79e6deb6",
    "holdout_category_links.jsonl": "7b6d327852dfd1694216fa9033b4c10df1be2db854113c960223409a03689de0",
}


def _gate6b():
    path = Path(__file__).resolve().parent / "14_run_extraction_v2.py"
    spec = importlib.util.spec_from_file_location("gate6b", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _csv_rows(path: Path) -> int:
    with path.open(encoding="utf-8") as handle:
        return max(sum(1 for _ in handle) - 1, 0)


def _categories() -> dict[str, str]:
    rows = csv.DictReader((TASK1 / "graph" / "nodes_okpd2_categories.csv").open(encoding="utf-8"))
    return {row["okpd2_code"]: row["node_id"] for row in rows}


def _method_c(passages: list[dict]) -> tuple[list[dict], list[dict]]:
    gate = _gate6b()
    config = gate._config()
    taxonomy = gate.load_taxonomy()
    enriched = gate.encode([row["enriched_text"] for row in taxonomy], "passage")
    claims = gate._products(passages, "improved")
    products = [dict(claim, method="transformer") for claim in claims if claim["kind"] == "product" and claim["status"] == "ACCEPTED"]
    queries = gate.encode([gate._query(claim) for claim in products], "query") if products else None
    by_id = {row["passage_id"]: row for row in passages}
    links = []
    for index, claim in enumerate(products):
        context = gate.window(by_id[claim["passage_id"]]["text"], claim["start"], claim["end"])
        ranked = gate._rank(queries[index], enriched, taxonomy) if queries is not None else None
        links.append(gate.link_record(claim, gate.decide(claim["label"], context, taxonomy, config, ranked, "transformer")))
    return claims, links


def main() -> int:
    before = {path.name: file_sha256(path) for path in HOLDOUT}
    if before != EXPECTED_HOLDOUT:
        raise SystemExit("Held-out prediction files do not match the frozen hashes")
    passages = admit(load_passages(), verified_inns(), split_ids())
    claims, links = _method_c(passages)
    tables = build_tables(passages, claims, links, _categories())
    GRAPH.mkdir(parents=True, exist_ok=True)
    write_jsonl(GRAPH / "method_c_claims.jsonl", claims)
    write_jsonl(GRAPH / "method_c_links.jsonl", links)
    write_csv(GRAPH / "nodes_supplier_roles.csv", tables["roles"], ["node_id", "node_type", "role_label"])
    write_csv(GRAPH / "nodes_product_concepts.csv", tables["products"], ["node_id", "node_type", "concept_label", "normalized_label"])
    write_csv(GRAPH / "nodes_text_passages.csv", tables["passages"],
              ["node_id", "node_type", "passage_id", "page_id", "supplier_node_id", "inn", "source_url", "title", "passage_sha256", "page_sha256"])
    write_csv(GRAPH / "nodes_web_pages.csv", tables["pages"],
              ["node_id", "node_type", "page_id", "source_url", "title", "retrieval_timestamp_utc", "page_sha256", "supplier_node_id", "inn"])
    edge_columns = ["edge_id", "relationship_type", "source_id", "source_type", "target_id", "target_type", "fact_id",
                    "supplier_node_id", "inn", "fact_state", "relation", "relation_state", "passage_id", "evidence_span",
                    "source_url", "okpd2_code", "category_reason", "review_status"]
    write_csv(GRAPH / "relationships_has_role.csv", tables["has_role"], edge_columns)
    write_csv(GRAPH / "relationships_has_product_evidence.csv", tables["has_product"], edge_columns)
    write_csv(GRAPH / "relationships_supports.csv", tables["supports"], edge_columns)
    write_csv(GRAPH / "relationships_mapped_to.csv", tables["mapped"], edge_columns)
    write_jsonl(GRAPH / "evidence_claims.jsonl", tables["claims"])
    write_jsonl(GRAPH / "unresolved_claims.jsonl", tables["unresolved"])
    after = {path.name: file_sha256(path) for path in HOLDOUT}
    if after != before:
        raise SystemExit("Held-out prediction files changed during the graph build")
    task1_nodes = sum(_csv_rows(path) for path in (TASK1 / "graph").glob("nodes_*.csv"))
    task1_edges = sum(_csv_rows(path) for path in (TASK1 / "graph").glob("edges_*.csv"))
    added_nodes = len(tables["roles"]) + len(tables["products"]) + len(tables["passages"]) + len(tables["pages"]) + len(tables["claims"])
    added_edges = len(tables["has_role"]) + len(tables["has_product"]) + len(tables["supports"]) + len(tables["mapped"])
    statistics = {
        "task1_nodes": task1_nodes, "task1_relationships": task1_edges, "added_nodes": added_nodes, "added_relationships": added_edges,
        "nodes_by_type": {"SupplierRole": len(tables["roles"]), "ProductConcept": len(tables["products"]),
                          "TextPassage": len(tables["passages"]), "WebPage": len(tables["pages"]), "EvidenceClaim": len(tables["claims"])},
        "relationships_by_type": {"HAS_ROLE": len(tables["has_role"]), "HAS_PRODUCT_EVIDENCE": len(tables["has_product"]),
                                  "SUPPORTS": len(tables["supports"]), "MAPPED_TO": len(tables["mapped"])},
        "enriched_nodes": task1_nodes + added_nodes, "enriched_relationships": task1_edges + added_edges,
        "accepted_role_claims": len(tables["has_role"]), "accepted_product_claims": len(tables["has_product"]),
        "accepted_category_links": len(tables["mapped"]), "unresolved_or_ambiguous_records": len(tables["unresolved"]),
        "passages_used": len(passages), "engine": "python", "neo4j_executed": False,
    }
    (GRAPH / "graph_statistics.json").write_text(json.dumps(statistics, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest = {"schema_version": "task2-graph-1", "method": "gate6b-method-c", "model_revision": "614241f622f53c4eeff9890bdc4f31cfecc418b3",
                "task1_graph_manifest_sha256": file_sha256(TASK1 / "graph" / "graph_manifest.json"),
                "task1_graph_content_sha256": "34421f191566be599d1528769e434f3b583250cbed9265c23462a8862e9fe1e7",
                "top10_sha256": file_sha256(ROOT / "data" / "top10" / "top10_suppliers.csv"),
                "identity_manifest_sha256": file_sha256(ROOT / "data" / "identity_final" / "identity_manifest.json"),
                "corpus_manifest_sha256": file_sha256(ROOT / "data" / "corpus" / "corpus_manifest.json"),
                "method_freeze_sha256": file_sha256(ROOT / "evaluation" / "method_freeze_manifest_v2.json"),
                "held_out_unchanged": True, "statistics": statistics,
                "outputs": {path.name: file_sha256(path) for path in sorted(GRAPH.glob("*")) if path.name != "graph_manifest.json"}}
    (GRAPH / "graph_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    manifest["outputs"]["graph_manifest.json"] = sha256((GRAPH / "graph_manifest.json").read_bytes())
    print(json.dumps(statistics, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
