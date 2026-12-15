#!/usr/bin/env python3
"""Gate 8A. Freeze held-out predictions for methods A–C and write a blind annotation package.

This script does not overwrite Gate 6B held-out files and does not score blank labels.
"""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extraction_lib import admit, load_passages, sha256, split_ids, verified_inns

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evaluation" / "v2"
LOCKED_PREDICTIONS = ROOT / "data" / "extraction_v2" / "holdout_predictions.jsonl"
LOCKED_LINKS = ROOT / "data" / "extraction_v2" / "holdout_category_links.jsonl"
LOCKED = {
    "holdout_predictions.jsonl": "d12e0bacd41ca6a104f3d7ade3e3d8e5962b9a2162f88e80c97d5fab79e6deb6",
    "holdout_category_links.jsonl": "7b6d327852dfd1694216fa9033b4c10df1be2db854113c960223409a03689de0",
}


def _gate6b():
    path = Path(__file__).resolve().parent / "14_run_extraction_v2.py"
    spec = importlib.util.spec_from_file_location("gate6b_eval", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _package(passages, claims, links, method: str) -> list[dict]:
    by_passage = {row["passage_id"]: {"passage_id": row["passage_id"], "supplier_node_id": row["supplier_node_id"],
                                      "inn": row["inn"], "method": method, "roles": [], "products": [], "links": []}
                  for row in passages}
    for claim in claims:
        bucket = by_passage[claim["passage_id"]]
        item = {"passage_id": claim["passage_id"], "fact_id": claim["fact_id"], "label": claim["label"], "span": claim["span"], "start": claim["start"],
                "end": claim["end"], "fact_state": claim["fact_state"], "status": claim["status"],
                "relation": claim.get("relation", ""), "relation_state": claim.get("relation_state", ""),
                "normalized": claim.get("normalized", claim["label"])}
        if claim["kind"] == "role":
            bucket["roles"].append(item)
        elif claim["kind"] == "product":
            bucket["products"].append(item)
    for link in links:
        by_passage[link["passage_id"]]["links"].append({
            "product_fact_id": link["product_fact_id"], "mention": link["mention"], "decision": link["decision"],
            "code": link.get("code", ""), "reason": link.get("reason", ""), "fact_state": link.get("fact_state", "")})
    return [by_passage[row["passage_id"]] for row in passages]


def _predict(passages: list[dict]) -> dict[str, list[dict]]:
    gate = _gate6b()
    config = gate._config()
    taxonomy = gate.load_taxonomy()
    enriched = gate.encode([row["enriched_text"] for row in taxonomy], "passage")
    by_id = {row["passage_id"]: row for row in passages}
    packages = {}
    prepared = {
        "baseline": gate._products(passages, "baseline"),
        "morphology": gate._products(passages, "improved"),
        "transformer": [dict(claim, method="transformer") for claim in gate._products(passages, "improved")],
    }
    for method, claims in prepared.items():
        products = [claim for claim in claims if claim["kind"] == "product"]
        queries = gate.encode([gate._query(claim) for claim in products], "query") if method == "transformer" and products else None
        links = []
        for index, claim in enumerate(products):
            context = gate.window(by_id[claim["passage_id"]]["text"], claim["start"], claim["end"])
            ranked = gate._rank(queries[index], enriched, taxonomy) if queries is not None else None
            links.append(gate.link_record(claim, gate.decide(claim["label"], context, taxonomy, config, ranked, method)))
        packages[method] = _package(passages, claims, links, method)
    return packages


def _agree(packages: dict) -> dict:
    locked_products = _read_jsonl(LOCKED_PREDICTIONS)
    locked_links = _read_jsonl(LOCKED_LINKS)
    fresh_products = [item for passage in packages["transformer"] for item in passage["products"]]
    fresh_links = [item | {"passage_id": passage["passage_id"]} for passage in packages["transformer"] for item in passage["links"]]
    locked_product_keys = {(row["passage_id"], row["label"], row["span"], row["fact_id"]) for row in locked_products}
    fresh_product_keys = {(row["passage_id"], row["label"], row["span"], row["fact_id"]) for row in fresh_products}
    locked_link_keys = {(row["passage_id"], row["product_fact_id"], row["decision"], row.get("code", "")) for row in locked_links}
    fresh_link_keys = {(row["passage_id"], row["product_fact_id"], row["decision"], row.get("code", "")) for row in fresh_links}
    return {"product_keys_match": locked_product_keys == fresh_product_keys,
            "link_keys_match": locked_link_keys == fresh_link_keys,
            "locked_products": len(locked_product_keys), "fresh_products": len(fresh_product_keys),
            "product_only_locked": len(locked_product_keys - fresh_product_keys),
            "product_only_fresh": len(fresh_product_keys - locked_product_keys),
            "link_only_locked": len(locked_link_keys - fresh_link_keys),
            "link_only_fresh": len(fresh_link_keys - locked_link_keys),
            "scoring_blocked_by_discrepancy": locked_product_keys != fresh_product_keys or locked_link_keys != fresh_link_keys}


def _human_work_exists() -> bool:
    gold = OUT / "gold_annotations.jsonl"
    if gold.exists() and "AWAITING_HUMAN_ANNOTATION" not in gold.read_text(encoding="utf-8"):
        return True
    template = OUT / "blind_annotation_template.csv"
    if template.exists() and "completed" in template.read_text(encoding="utf-8"):
        return True
    return False


def _blind(passages: list[dict]) -> None:
    if _human_work_exists():
        return
    columns = ["passage_id", "supplier_node_id", "inn", "source_url", "page_title", "russian_text",
               "annotation_status", "annotator", "annotation_date", "reviewer_notes"]
    with (OUT / "blind_annotation_template.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for row in passages:
            writer.writerow({"passage_id": row["passage_id"], "supplier_node_id": row["supplier_node_id"], "inn": row["inn"],
                             "source_url": row["final_url"], "page_title": row.get("title", ""), "russian_text": row["text"],
                             "annotation_status": "unannotated", "annotator": "", "annotation_date": "", "reviewer_notes": ""})
    records = [{"passage_id": row["passage_id"], "supplier_node_id": row["supplier_node_id"], "inn": row["inn"],
                "source_url": row["final_url"], "page_title": row.get("title", ""), "russian_text": row["text"],
                "annotation_status": "unannotated", "annotator": "", "annotation_date": "", "reviewer_notes": "", "facts": []}
               for row in passages]
    _write_jsonl(OUT / "blind_annotation_template.jsonl", records)
    (OUT / "gold_annotations.jsonl").write_text(json.dumps({
        "status": "AWAITING_HUMAN_ANNOTATION", "completed_passages": 0, "facts": [],
        "note": "This file does not contain human labels."}, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


def _audit_graph() -> dict:
    import csv as csvmod
    graph = ROOT / "graph"
    claims = {row["fact_id"]: row for row in _read_jsonl(graph / "evidence_claims.jsonl")}
    supports = list(csvmod.DictReader((graph / "relationships_supports.csv").open(encoding="utf-8")))
    broken_targets = [row["fact_id"] for row in supports if row["fact_id"] in claims and claims[row["fact_id"]]["node_id"] != row["target_id"]]
    roles = list(csvmod.DictReader((graph / "relationships_has_role.csv").open(encoding="utf-8")))
    products = list(csvmod.DictReader((graph / "relationships_has_product_evidence.csv").open(encoding="utf-8")))
    mapped = list(csvmod.DictReader((graph / "relationships_mapped_to.csv").open(encoding="utf-8")))
    missing = [row["fact_id"] for row in supports if row["fact_id"] not in claims]
    mismatched = [row["fact_id"] for row in supports if row["fact_id"] in claims and claims[row["fact_id"]]["supplier_node_id"] != row["supplier_node_id"]]
    shared_role_ok = all(claims[row["fact_id"]]["supplier_node_id"] == row["supplier_node_id"] for row in roles if row["fact_id"] in claims)
    shared_product_ok = all(claims[row["fact_id"]]["supplier_node_id"] == row["supplier_node_id"] for row in products if row["fact_id"] in claims)
    mention_only = all(row["relation"] == "MENTIONS_PRODUCT" and row["fact_state"] == "INFERRED" for row in mapped)
    return {"support_edges": len(supports), "missing_claim_ids": missing, "supplier_mismatches": mismatched,
            "support_targets_match_claim_nodes": not broken_targets,
            "shared_role_edges_keep_supplier": shared_role_ok, "shared_product_edges_keep_supplier": shared_product_ok,
            "accepted_category_edges_are_inferred_mentions": mention_only, "accepted_category_edges": len(mapped)}


def _source_review() -> None:
    destination = OUT / "source_review_results.csv"
    if destination.exists():
        existing = list(csv.DictReader(destination.open(encoding="utf-8")))
        if any((row.get("review_decision") or "").strip() for row in existing):
            return
    source = ROOT / "evaluation" / "source_review_template.csv"
    rows = list(csv.DictReader(source.open(encoding="utf-8")))
    columns = list(rows[0]) if rows else []
    seen = {row.get("fact_id") for row in rows}
    mapped = list(csv.DictReader((ROOT / "graph" / "relationships_mapped_to.csv").open(encoding="utf-8")))
    for edge in mapped:
        category_id = "category:" + edge["fact_id"]
        if category_id in seen:
            continue
        rows.append({"rank": "", "supplier_node_id": edge["supplier_node_id"], "inn": edge["inn"], "kind": "category_link",
                     "label": edge["okpd2_code"], "relation": edge["relation"], "relation_state": edge["relation_state"],
                     "fact_state": edge["fact_state"], "evidence_span": edge["evidence_span"], "source_url": edge["source_url"],
                     "passage_id": edge["passage_id"], "fact_id": category_id, "review_status": "PENDING_HUMAN_REVIEW",
                     "reviewer": "", "review_date": "", "review_decision": "", "notes": "Inferred category link, not a website-stated code"})
        seen.add(category_id)
    unresolved = _read_jsonl(ROOT / "graph" / "unresolved_claims.jsonl")
    if unresolved:
        sample = unresolved[0]
        rows.append({"rank": "", "supplier_node_id": sample["supplier_node_id"], "inn": sample["inn"], "kind": "unresolved",
                     "label": sample.get("mention", ""), "relation": sample.get("relation", ""), "relation_state": sample.get("relation_state", ""),
                     "fact_state": sample.get("fact_state", ""), "evidence_span": sample.get("evidence_span", ""),
                     "source_url": sample.get("source_url", ""), "passage_id": sample.get("passage_id", ""),
                     "fact_id": sample.get("fact_id", ""), "review_status": "PENDING_HUMAN_REVIEW",
                     "reviewer": "", "review_date": "", "review_decision": "", "notes": "Representative unresolved category decision"})
    q1 = ROOT.parents[0] / "task1" / "results" / "q1_results.csv"
    for wanted in ("7811756312", "7806301091"):
        match = next(row for row in csv.DictReader(q1.open(encoding="utf-8")) if row["supplier_inn"] == wanted)
        lots = json.loads(match["lot_ids"])
        codes = json.loads(match["okpd2_codes"])
        rows.append({"rank": "", "supplier_node_id": match["supplier_id"], "inn": wanted, "kind": "historical_path",
                     "label": codes[0] if codes else "", "relation": "", "relation_state": "", "fact_state": "HISTORICAL",
                     "evidence_span": "", "source_url": "", "passage_id": "", "fact_id": f"lot:{lots[0]}" if lots else "",
                     "review_status": "PENDING_HUMAN_REVIEW", "reviewer": "", "review_date": "", "review_decision": "",
                     "notes": "Task 1 path locator: supplier, lot " + (lots[0] if lots else "") + ", OKPD2 " + (codes[0] if codes else "")})
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    before = {path.name: _digest(path) for path in (LOCKED_PREDICTIONS, LOCKED_LINKS)}
    if before != LOCKED:
        raise SystemExit("Locked held-out files changed before the evaluation package was built")
    passages = [row for row in admit(load_passages(), verified_inns(), split_ids()) if row["split"] == "evaluation"]
    if len(passages) != 87:
        raise SystemExit(f"Expected 87 held-out passages, found {len(passages)}")
    OUT.mkdir(parents=True, exist_ok=True)
    packages = _predict(passages)
    names = {"baseline": "predictions_method_a.jsonl", "morphology": "predictions_method_b.jsonl", "transformer": "predictions_method_c.jsonl"}
    for method, filename in names.items():
        _write_jsonl(OUT / filename, packages[method])
    agreement = _agree(packages)
    after = {path.name: _digest(path) for path in (LOCKED_PREDICTIONS, LOCKED_LINKS)}
    if after != before:
        raise SystemExit("Locked held-out files changed while the evaluation package was built")
    _blind(passages)
    audit = _audit_graph()
    code_files = ["build/extraction_lib.py", "build/linking_v2.py", "build/relations_lib.py", "build/14_run_extraction_v2.py",
                  "build/semantic_encoder.py", "build/taxonomy_v2.py", "config/extraction_v2.yaml"]
    manifest = {"gate": "8A", "status": "AWAITING_HUMAN_ANNOTATION", "held_out_passages": len(passages),
                "methods": ["baseline", "morphology", "transformer"], "method_c_agreement": agreement,
                "locked_held_out_unchanged": True, "scoring_allowed": False,
                "code_sha256": {name: sha256((ROOT / name).read_bytes()) for name in code_files},
                "prediction_sha256": {name: _digest(OUT / name) for name in names.values()},
                "graph_audit": audit, "neo4j_executed": False,
                "model_revision": "614241f622f53c4eeff9890bdc4f31cfecc418b3"}
    (OUT / "evaluation_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if not _human_work_exists():
        (OUT / "annotation_progress.json").write_text(json.dumps({
            "status": "AWAITING_HUMAN_ANNOTATION", "annotated_passages": 0, "unannotated_passages": len(passages),
            "passages": len(passages)}, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (OUT / "metrics.json").write_text(json.dumps({"status": "AWAITING_HUMAN_ANNOTATION", "metrics": None}, indent=2) + "\n", encoding="utf-8")
        (OUT / "method_comparison.csv").write_text("status\nAWAITING_HUMAN_ANNOTATION\n", encoding="utf-8")
        (OUT / "error_analysis.jsonl").write_text(json.dumps({"status": "AWAITING_HUMAN_ANNOTATION"}) + "\n", encoding="utf-8")
    (OUT / "neo4j_parity_report.json").write_text(json.dumps({
        "neo4j_available": False, "cypher_executed": False, "python_q1_q3_previously_matched_frozen_files": True,
        "note": "cypher-shell and neo4j were not available. Cypher execution was not claimed."}, indent=2) + "\n", encoding="utf-8")
    _source_review()
    print(json.dumps({"passages": len(passages), "agreement": agreement["product_keys_match"] and agreement["link_keys_match"],
                      "audit_ok": not audit["missing_claim_ids"] and not audit["supplier_mismatches"]}, ensure_ascii=False))
    return 0 if agreement["product_keys_match"] and agreement["link_keys_match"] else 2


if __name__ == "__main__":
    sys.exit(main())
