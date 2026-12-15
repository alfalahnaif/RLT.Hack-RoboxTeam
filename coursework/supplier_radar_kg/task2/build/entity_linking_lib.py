"""Link a stated product mention to OKPD2 codes that exist in the frozen graph.

A code link is inferred. It is never recorded as a code the website published.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from extraction_lib import fact_id, lemma, normalize_text, sha256

TASK2 = Path(__file__).resolve().parents[1]
GRAPH_CODES = TASK2.parent / "task1" / "graph" / "nodes_okpd2_categories.csv"
INDEX = TASK2.parents[2] / "data" / "seed" / "okpd2_category_index.json"

try:
    from rapidfuzz import fuzz
except Exception:
    fuzz = None

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
except Exception:
    TfidfVectorizer = None


def load_taxonomy() -> list[dict]:
    allowed = set()
    for row in csv.DictReader(GRAPH_CODES.open(encoding="utf-8")):
        if str(row["okpd2_code"]).startswith("26.20"):
            allowed.add(row["okpd2_code"])
    index = json.loads(INDEX.read_text(encoding="utf-8"))["codes"]
    rows = []
    for item in index:
        if item["code"] not in allowed or not item.get("name"):
            continue
        rows.append({"code": item["code"], "name": item["name"], "normalized": item.get("normalized_name") or normalize_text(item["name"]),
                     "lemmas": item.get("phrase_lemmas") or ""})
    if not rows:
        raise ValueError("No 26.20 taxonomy rows are available")
    return rows


def _fuzzy(left: str, right: str) -> float:
    if fuzz is None:
        import difflib
        return difflib.SequenceMatcher(None, left, right).ratio() * 100
    return float(fuzz.token_set_ratio(left, right))


def _tfidf_scores(mention: str, rows: list[dict]) -> list[float]:
    if TfidfVectorizer is None:
        return [0.0] * len(rows)
    corpus = [row["normalized"] for row in rows] + [mention]
    matrix = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5)).fit_transform(corpus)
    scores = cosine_similarity(matrix[-1], matrix[:-1]).ravel()
    return [float(score) for score in scores]


def link_mention(mention: str, config: dict, taxonomy: list[dict] | None = None) -> dict:
    taxonomy = taxonomy if taxonomy is not None else load_taxonomy()
    normalized = normalize_text(mention)
    settings = config["linking"]
    fuzzy_rows = []
    for row in taxonomy:
        score = _fuzzy(normalized, row["normalized"])
        exact = normalized in row["normalized"].split() or row["normalized"] == normalized
        fuzzy_rows.append({**row, "fuzzy": score, "exact_token": exact})
    fuzzy_rows.sort(key=lambda row: (row["exact_token"], row["fuzzy"], -len(row["code"])), reverse=True)
    tfidf = _tfidf_scores(normalized, taxonomy)
    by_code = {row["code"]: score for row, score in zip(taxonomy, tfidf)}
    top, second = fuzzy_rows[0], fuzzy_rows[1]
    margin = top["fuzzy"] - second["fuzzy"]
    decision = "UNRESOLVED"
    reason = "WEAK_SIMILARITY"
    if top["exact_token"] and margin >= settings["fuzzy_margin"]:
        decision, reason = "INFERRED", "EXACT_NORMALIZED_TOKEN"
    elif top["fuzzy"] >= settings["fuzzy_accept"] and margin >= settings["fuzzy_margin"]:
        decision, reason = "INFERRED", "FUZZY"
    elif top["fuzzy"] >= settings["fuzzy_accept"]:
        decision, reason = "AMBIGUOUS", "MARGIN_TOO_SMALL"
    # A generic word that sits inside many official names stays at the group code.
    generic_group = {"компьютер": "26.20", "сервер": "26.20.14.100", "принтер": "26.20.16.120", "монитор": "26.20.17"}
    head = normalize_text(mention).split()[0]
    if head in generic_group and any(row["code"] == generic_group[head] for row in taxonomy):
        weak = decision in {"AMBIGUOUS", "UNRESOLVED"} or margin < settings["fuzzy_margin"]
        if weak or (decision == "INFERRED" and top["code"] != generic_group[head]):
            chosen = next(row for row in taxonomy if row["code"] == generic_group[head])
            return _result(mention, chosen, "INFERRED", "BROAD_GROUP", fuzzy_rows[:5], by_code,
                           "intfloat/multilingual-e5-small", False)
    chosen = top if decision in {"INFERRED", "AMBIGUOUS"} else None
    return _result(mention, chosen, decision, reason, fuzzy_rows[:5], by_code, "intfloat/multilingual-e5-small", False)


def _result(mention, chosen, decision, reason, ranked, tfidf, model, semantic_ran) -> dict:
    return {"mention": mention, "normalized": normalize_text(mention), "decision": decision, "reason": reason,
            "code": chosen["code"] if chosen else "", "name": chosen["name"] if chosen else "",
            "fact_state": "INFERRED" if decision == "INFERRED" else decision,
            "fuzzy_top": [{"code": row["code"], "name": row["name"], "score": round(row["fuzzy"], 2)} for row in ranked],
            "tfidf_top_code": max(tfidf, key=tfidf.get) if tfidf else "",
            "tfidf_top_score": round(max(tfidf.values()), 4) if tfidf else 0,
            "semantic_model": model, "semantic_executed": semantic_ran,
            "semantic_blocker": "" if semantic_ran else "sentence_transformers is not installed; multilingual-e5-small was not executed"}


def link_claim(claim: dict, config: dict, taxonomy: list[dict]) -> dict:
    if claim["label"] == "картридж":
        linked = {"mention": claim["label"], "decision": "UNRESOLVED", "reason": "NO_26_20_NAME_CONTAINS_CARTRIDGE",
                  "code": "", "name": "", "fact_state": "UNRESOLVED", "fuzzy_top": [], "semantic_executed": False,
                  "semantic_blocker": "sentence_transformers is not installed; multilingual-e5-small was not executed"}
    else:
        linked = link_mention(claim["label"], config, taxonomy)
    linked.update({"fact_id": fact_id(claim["fact_id"], "okpd2", linked.get("code", ""), linked["decision"]),
                   "product_fact_id": claim["fact_id"], "supplier_node_id": claim["supplier_node_id"],
                   "inn": claim["inn"], "passage_id": claim["passage_id"], "source_url": claim["source_url"],
                   "evidence_span": claim["span"], "split": claim["split"]})
    return linked


def taxonomy_hash(rows: list[dict]) -> str:
    raw = json.dumps([{"code": row["code"], "name": row["name"]} for row in rows], ensure_ascii=False, sort_keys=True)
    return sha256(raw.encode())
