#!/usr/bin/env python3
"""Run Q4 and Q5, and check that Q1–Q3 still match the frozen Task 1 files."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
TASK1_DEMO = Path(__file__).resolve().parents[2] / "task1" / "demo"
sys.path.insert(0, str(TASK1_DEMO))
from data_loader import load_graph, sha256
from enriched_graph_lib import write_csv
from enriched_query_engine import answer, load_identity, load_top10, write_json, write_jsonl
from query_engine import csv_bytes, QueryEngine

ROOT = Path(__file__).resolve().parents[1]
GRAPH = ROOT / "graph"
RESULTS = ROOT / "results"
TASK1_RESULTS = ROOT.parent / "task1" / "results"
FROZEN = {"q1": "d5c0534b8c910c4bea181df4f200af9a3a581ab1e438ca7828d923b56b519646",
          "q2": "a80d250405f2ce6e30474555953f7a0bd434da21dcdb45ab01673ad6038e64cb",
          "q3": "e53b4e89ab3fa2fd3d275e11f6f2be72f989aa08333e76c9d88bdde8b20764d3"}


def _rows(name: str) -> list[dict]:
    return [json.loads(line) for line in (GRAPH / name).read_text(encoding="utf-8").splitlines() if line.strip()]


def _regression() -> dict:
    graph = load_graph()
    engine = QueryEngine(graph)
    frames = {"q1": engine.suppliers_by_category(), "q2": engine.supplier_customer_category(), "q3": engine.repeated_supplier_evidence()}
    report = {}
    for name, frame in frames.items():
        digest = sha256(csv_bytes(frame))
        saved = sha256((TASK1_RESULTS / f"{name}_results.csv").read_bytes())
        report[name] = {"rows": len(frame), "recomputed_sha256": digest, "saved_sha256": saved, "matches_frozen_file": digest == saved == FROZEN[name]}
        if digest != saved:
            raise SystemExit(f"{name} no longer matches the frozen Task 1 result")
    return report


def main() -> int:
    regression = _regression()
    claims = _rows("method_c_claims.jsonl")
    links = _rows("method_c_links.jsonl")
    result = answer(load_top10(), load_identity(), claims, links)
    RESULTS.mkdir(parents=True, exist_ok=True)
    q4_columns = list(result["q4"][0])
    q5_columns = list(result["q5"][0])
    write_csv(RESULTS / "q4_results.csv", result["q4"], q4_columns)
    write_csv(RESULTS / "q5_results.csv", result["q5"], q5_columns)
    write_csv(RESULTS / "q5_qualifying.csv", result["qualifying"], q5_columns)
    write_jsonl(RESULTS / "q4_evidence.jsonl", result["q4_evidence"])
    write_jsonl(RESULTS / "q5_evidence.jsonl", result["q5_evidence"])
    review = result["q4_evidence"] + [row for row in result["q5_evidence"] if row["supplier_node_id"] in {item["supplier_node_id"] for item in result["qualifying"]}]
    review_path = ROOT / "evaluation" / "source_review_template.csv"
    write_csv(review_path, review, list(review[0]) if review else ["fact_id"])
    comparison = {
        "task1": {"historical_procurement": True, "verified_website_roles": False, "q1_q3_unchanged": all(item["matches_frozen_file"] for item in regression.values())},
        "task2": {"verified_supplier_roles": True, "product_relations": True, "inferred_category_links_are_not_stated": True,
                  "human_review": "pending", "h2_confirmed": False, "h3_query_supported": True},
        "q1_q3": regression, "q4_rows": len(result["q4"]), "q5_rows": len(result["q5"]), "q5_qualifying": len(result["qualifying"]),
        "engine": "python QueryEngine for Q1-Q3; Python tables for Q4-Q5", "neo4j_executed": False,
        "raw_procurement_files": "not in this workspace; lot IDs in the frozen Top 10 are the traceable locators",
    }
    write_json(RESULTS / "before_after_comparison.json", comparison)
    write_json(RESULTS / "query_summary.json", {"q1_q3": regression, "q4": result["q4"], "q5": result["q5"], "qualifying": result["qualifying"]})
    print(json.dumps({"q4": len(result["q4"]), "q5": len(result["q5"]), "qualifying": len(result["qualifying"]),
                      "q1_match": regression["q1"]["matches_frozen_file"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
