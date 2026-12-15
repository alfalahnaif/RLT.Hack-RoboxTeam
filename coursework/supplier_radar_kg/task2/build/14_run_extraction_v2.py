#!/usr/bin/env python3
"""Gate 6B extraction. Development passages are processed before any held-out file is written.

Pass --holdout only after the development run has been reviewed. The flag does not
read Gate 6 held-out predictions and does not change thresholds.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from extraction_lib import (
    admit, claims_for, dedupe, load_passages, sha256, split_ids, verified_inns, write_jsonl,
)
from linking_v2 import decide, link_record
from relations_lib import attach, window
from semantic_encoder import DIM, MODEL_ID, REVISION, cosine, encode, smoke_test
from taxonomy_v2 import load_taxonomy, taxonomy_manifest

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "extraction_v2.yaml"
OUT = ROOT / "data" / "extraction_v2"
BUILD = Path(__file__).resolve().parent


def _config() -> dict:
    import yaml
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))


def _query(claim: dict) -> str:
    snippet = (claim.get("relation_window") or "")[:160]
    return f"{claim['span']}. {claim.get('normalized', claim['label'])}. {snippet}"


def _tfidf(query: str, documents: list[str]) -> list[float]:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    matrix = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5)).fit_transform(documents + [query])
    return [float(value) for value in cosine_similarity(matrix[-1], matrix[:-1]).ravel()]


def _rank(query_vector: np.ndarray, document_vectors: np.ndarray, rows: list[dict]) -> list[dict]:
    scores = cosine(query_vector.reshape(1, -1), document_vectors).ravel()
    ranked = [{"code": row["code"], "cosine": float(score)} for row, score in zip(rows, scores)]
    ranked.sort(key=lambda item: (-item["cosine"], item["code"]))
    return ranked


def _products(passages: list[dict], method: str) -> list[dict]:
    claims = dedupe([claim for row in passages for claim in claims_for(row, method)])
    text = {row["passage_id"]: row["text"] for row in passages}
    attached = []
    for claim in claims:
        if claim["kind"] != "product":
            attached.append(claim)
            continue
        attached.append(attach(claim, text[claim["passage_id"]]))
    return attached


def run(holdout: bool) -> dict:
    config = _config()
    smoke = smoke_test()
    if smoke["dimension"] != DIM or smoke["revision"] != REVISION:
        raise RuntimeError(f"E5 smoke test did not match the pinned model: {smoke}")
    taxonomy = load_taxonomy()
    official_vectors = encode([row["official_text"] for row in taxonomy], "passage")
    enriched_vectors = encode([row["enriched_text"] for row in taxonomy], "passage")
    allowed = verified_inns()
    passages = admit(load_passages(), allowed, split_ids())
    development = [row for row in passages if row["split"] == "development"]
    evaluation = [row for row in passages if row["split"] == "evaluation"]
    selected = development + (evaluation if holdout else [])
    by_id = {row["passage_id"]: row for row in selected}
    baseline = _products(development, "baseline")
    morphology = _products(development, "improved")
    transformer_claims = [dict(claim, method="transformer") for claim in morphology]
    results = {"baseline": [], "morphology": [], "transformer": []}
    for label, claims, method in (
        ("baseline", baseline, "baseline"),
        ("morphology", morphology, "morphology"),
        ("transformer", transformer_claims, "transformer"),
    ):
        product_claims = [claim for claim in claims if claim["kind"] == "product"]
        if method == "transformer" and product_claims:
            queries = encode([_query(claim) for claim in product_claims], "query")
        else:
            queries = None
        for index, claim in enumerate(product_claims):
            context = window(by_id[claim["passage_id"]]["text"], claim["start"], claim["end"])
            e5_ranked = None
            official_top = None
            tfidf_top = None
            if queries is not None:
                e5_ranked = _rank(queries[index], enriched_vectors, taxonomy)
                official_top = _rank(queries[index], official_vectors, taxonomy)[:5]
                tfidf_scores = _tfidf(_query(claim), [row["enriched_text"] for row in taxonomy])
                best = max(range(len(taxonomy)), key=lambda item: tfidf_scores[item])
                tfidf_top = {"code": taxonomy[best]["code"], "score": round(tfidf_scores[best], 4)}
            decision = decide(claim["label"], context, taxonomy, config, e5_ranked, method if method != "morphology" else "morphology")
            record = link_record(claim, decision)
            lexical = set(decision["official_hits"] + decision["historical_hits"])
            record["e5_lexical_top"] = [
                {"code": item["code"], "cosine": round(float(item["cosine"]), 4)}
                for item in (e5_ranked or []) if item["code"] in lexical
            ][:5]
            record["e5_official_top"] = [{"code": item["code"], "cosine": round(item["cosine"], 4)} for item in (official_top or [])]
            record["tfidf_top"] = tfidf_top
            record["tfidf_used_for_acceptance"] = False
            results[label].append(record)
    _write(results, baseline, morphology, development, evaluation, taxonomy, smoke, config)
    if holdout:
        _write_holdout(evaluation, taxonomy, enriched_vectors, config)
    return _summary(results, smoke)


def _write(results, baseline, morphology, development, evaluation, taxonomy, smoke, config) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    write_jsonl(OUT / "baseline_predictions.jsonl", baseline)
    write_jsonl(OUT / "morphology_predictions.jsonl", morphology)
    write_jsonl(OUT / "transformer_predictions.jsonl", [row for row in morphology if row["kind"] == "product"])
    write_jsonl(OUT / "category_links.jsonl", results["baseline"] + results["morphology"] + results["transformer"])
    write_jsonl(OUT / "semantic_candidates.jsonl", results["transformer"])
    products = [row for row in morphology if row["kind"] == "product"]
    roles = [row for row in morphology if row["kind"] == "role" and row["status"] == "ACCEPTED"]
    write_jsonl(OUT / "product_facts.jsonl", products)
    write_jsonl(OUT / "product_relations.jsonl", products)
    write_jsonl(OUT / "role_facts.jsonl", roles)
    rejected = [row for row in morphology if row["status"] == "REJECTED"]
    unresolved = [row for row in results["transformer"] if row["decision"] != "INFERRED"]
    write_jsonl(OUT / "rejected_claims.jsonl", rejected)
    write_jsonl(OUT / "unresolved_links.jsonl", unresolved)
    import torch
    import sentence_transformers
    model_manifest = {**smoke, "torch": torch.__version__, "sentence_transformers": sentence_transformers.__version__,
                      "encoded_taxonomy_texts": len(taxonomy) * 2, "encoded_queries": len(results["transformer"])}
    (OUT / "model_manifest.json").write_text(json.dumps(model_manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (OUT / "taxonomy_manifest.json").write_text(json.dumps(taxonomy_manifest(taxonomy), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    comparison = _summary(results, smoke)
    comparison["development_passages"] = len(development)
    comparison["evaluation_passages_reserved"] = len(evaluation)
    comparison["held_out_generated"] = False
    (OUT / "development_comparison.json").write_text(json.dumps(comparison, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    freeze = {
        "gate": "6B",
        "model": MODEL_ID,
        "revision": REVISION,
        "dimension": DIM,
        "device": "cpu",
        "semantic_executed": True,
        "linking": config["linking"],
        "development_sha256": sha256("".join(sorted(row["passage_id"] for row in development)).encode()),
        "evaluation_sha256": sha256("".join(sorted(row["passage_id"] for row in evaluation)).encode()),
        "config_sha256": sha256(CONFIG.read_bytes()),
        "code_sha256": {name: sha256((BUILD / name).read_bytes()) for name in (
            "semantic_encoder.py", "taxonomy_v2.py", "relations_lib.py", "linking_v2.py")},
        "held_out_used_for_tuning": False,
        "gate6_outputs_unchanged": True,
    }
    freeze_path = ROOT / "evaluation" / "method_freeze_manifest_v2.json"
    freeze_path.write_text(json.dumps(freeze, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (OUT / "method_freeze_manifest.json").write_text(freeze_path.read_text(encoding="utf-8"), encoding="utf-8")


def _write_holdout(evaluation, taxonomy, enriched_vectors, config) -> None:
    holdout_claims = _products(evaluation, "improved")
    product_claims = [dict(claim, method="transformer") for claim in holdout_claims if claim["kind"] == "product"]
    queries = encode([_query(claim) for claim in product_claims], "query") if product_claims else None
    by_id = {row["passage_id"]: row for row in evaluation}
    locked = []
    for index, claim in enumerate(product_claims):
        context = window(by_id[claim["passage_id"]]["text"], claim["start"], claim["end"])
        ranked = _rank(queries[index], enriched_vectors, taxonomy) if queries is not None else None
        locked.append(link_record(claim, decide(claim["label"], context, taxonomy, config, ranked, "transformer")))
    write_jsonl(OUT / "holdout_predictions.jsonl", product_claims)
    write_jsonl(OUT / "holdout_category_links.jsonl", locked)
    comparison_path = OUT / "development_comparison.json"
    comparison = json.loads(comparison_path.read_text(encoding="utf-8"))
    comparison["held_out_generated"] = True
    comparison["holdout_product_claims"] = len(product_claims)
    comparison_path.write_text(json.dumps(comparison, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _summary(results: dict, smoke: dict) -> dict:
    def counts(rows: list[dict]) -> dict:
        return {
            "links": len(rows),
            "inferred": sum(row["decision"] == "INFERRED" for row in rows),
            "ambiguous": sum(row["decision"] == "AMBIGUOUS" for row in rows),
            "unresolved": sum(row["decision"] == "UNRESOLVED" for row in rows),
        }
    return {
        "model": smoke,
        "baseline": counts(results["baseline"]),
        "morphology": counts(results["morphology"]),
        "transformer": counts(results["transformer"]),
    }


def main() -> int:
    summary = run("--holdout" in sys.argv)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
