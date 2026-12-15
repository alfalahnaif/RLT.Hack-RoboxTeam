"""Category decisions for Gate 6B.

Method A uses official titles only.
Method B adds morphology, fuzzy scores, and historical phrases.
Method C adds E5 cosine similarity and still requires lexical support.
"""
from __future__ import annotations

import re

from rapidfuzz import fuzz

from extraction_lib import fact_id, lemma, normalize_text

LASER = re.compile(r"лазерн|тонер|электрографическ", re.I)
INK = re.compile(r"струйн|чернил", re.I)


def _fuzzy(mention: str, rows: list[dict], field: str) -> list[dict]:
    scored = []
    for row in rows:
        score = float(fuzz.token_set_ratio(mention, row[field]))
        scored.append({"code": row["code"], "name": row["name"], "score": round(score, 2), "field": field})
    scored.sort(key=lambda item: (-item["score"], item["code"]))
    return scored


def lexical_hits(mention: str, rows: list[dict]) -> dict[str, list[str]]:
    token = lemma(mention.split()[0]) if mention else ""
    official, historical = [], []
    for row in rows:
        if token and token in row["official_lemmas"]:
            official.append(row["code"])
        if token and token in row["historical_lexemes"]:
            historical.append(row["code"])
    return {"token": token, "official": official, "historical": historical}


def _most_specific(codes: list[str], rows: list[dict]) -> list[str]:
    by_code = {row["code"]: row for row in rows}
    ancestors = set()
    for code in codes:
        parent = by_code.get(code, {}).get("parent")
        while parent:
            ancestors.add(parent)
            parent = by_code.get(parent, {}).get("parent")
    specific = [code for code in codes if code not in ancestors]
    return specific or codes


def _attribute_codes(context: str, hits: list[str], rows: list[dict]) -> list[str]:
    by_code = {row["code"]: row for row in rows}
    laser = bool(LASER.search(context or ""))
    ink = bool(INK.search(context or ""))
    if laser == ink:
        return hits
    kept = []
    for code in hits:
        blob = by_code[code]["name"] + " " + " ".join(by_code[code]["historical_phrases"])
        if laser and LASER.search(blob):
            kept.append(code)
        elif ink and INK.search(blob):
            kept.append(code)
    return kept or hits


def decide(mention: str, context: str, rows: list[dict], config: dict, e5_ranked: list[dict] | None, method: str) -> dict:
    """e5_ranked items are {code, cosine} sorted best first. None means E5 was not used."""
    hits = lexical_hits(mention, rows)
    fuzzy_official = _fuzzy(normalize_text(mention), rows, "normalized")[:5]
    settings = config["linking"]
    if re.search(r"мыл|туалетн|гигиен", context or "", re.I):
        return _decision(mention, hits, "", "UNRESOLVED", "OUT_OF_SCOPE_CONTEXT", fuzzy_official, e5_ranked, method)
    if method == "baseline":
        codes = hits["official"]
        reason = "EXACT_OFFICIAL_TITLE"
    else:
        raw_codes = sorted(set(hits["official"] + hits["historical"]))
        codes = _most_specific(_attribute_codes(context, raw_codes, rows), rows)
        narrowed = len(codes) < len(raw_codes)
        if narrowed and (LASER.search(context or "") or INK.search(context or "")):
            reason = "ATTRIBUTE_IN_CONTEXT"
        elif hits["historical"] and not hits["official"]:
            reason = "HISTORICAL_PHRASE"
        else:
            reason = "EXACT_OFFICIAL_TITLE"
    if not codes:
        fuzzy_top = fuzzy_official[0]
        if method != "baseline" and fuzzy_top["score"] >= settings["fuzzy_accept"]:
            second = fuzzy_official[1]["score"] if len(fuzzy_official) > 1 else 0
            if fuzzy_top["score"] - second >= settings["fuzzy_margin"]:
                return _decision(mention, hits, fuzzy_top["code"], "INFERRED", "FUZZY_OFFICIAL_TITLE", fuzzy_official, e5_ranked, method)
            return _decision(mention, hits, "", "AMBIGUOUS", "FUZZY_MARGIN", fuzzy_official, e5_ranked, method)
        return _decision(mention, hits, "", "UNRESOLVED", "NO_LEXICAL_SUPPORT", fuzzy_official, e5_ranked, method)
    if len(codes) > 1 and method != "transformer":
        return _decision(mention, hits, "", "AMBIGUOUS", "MULTIPLE_LEXICAL_CODES", fuzzy_official, e5_ranked, method)
    if method != "transformer":
        return _decision(mention, hits, codes[0], "INFERRED", reason, fuzzy_official, e5_ranked, method)
    if not e5_ranked:
        return _decision(mention, hits, "", "UNRESOLVED", "E5_NOT_EXECUTED", fuzzy_official, e5_ranked, method)
    ranked = [item for item in e5_ranked if item["code"] in set(codes)]
    if not ranked:
        return _decision(mention, hits, "", "UNRESOLVED", "E5_MISSED_LEXICAL_CANDIDATES", fuzzy_official, e5_ranked, method)
    top = ranked[0]
    if len(ranked) == 1:
        attribute = bool(LASER.search(context or "") or INK.search(context or ""))
        if top["cosine"] >= settings["semantic_accept"] and (attribute or hits["official"]):
            unique_reason = "E5_ATTRIBUTE_CANDIDATE" if attribute else "E5_UNIQUE_LEXICAL_CANDIDATE"
            return _decision(mention, hits, top["code"], "INFERRED", unique_reason, fuzzy_official, e5_ranked, method, None)
        return _decision(mention, hits, "", "AMBIGUOUS", "UNIQUE_CANDIDATE_WITHOUT_SUPPORT", fuzzy_official, e5_ranked, method, None)
    margin = top["cosine"] - ranked[1]["cosine"]
    if top["cosine"] >= settings["semantic_accept"] and margin >= settings["semantic_margin"]:
        return _decision(mention, hits, top["code"], "INFERRED", "E5_WITH_LEXICAL_SUPPORT", fuzzy_official, e5_ranked, method, margin)
    return _decision(mention, hits, "", "AMBIGUOUS", "E5_MARGIN_OR_THRESHOLD", fuzzy_official, e5_ranked, method, margin)


def _decision(mention, hits, code, state, reason, fuzzy, e5, method, margin=None) -> dict:
    top_e5 = (e5 or [])[:5]
    return {
        "mention": mention,
        "method": method,
        "token": hits["token"],
        "official_hits": hits["official"],
        "historical_hits": hits["historical"],
        "code": code,
        "decision": state if state != "INFERRED" else "INFERRED",
        "fact_state": "INFERRED" if state == "INFERRED" else state,
        "reason": reason,
        "fuzzy_top": fuzzy,
        "e5_top": [{"code": item["code"], "cosine": round(float(item["cosine"]), 4)} for item in top_e5],
        "e5_margin": None if margin is None else round(float(margin), 4),
        "semantic_executed": e5 is not None,
    }


def link_record(claim: dict, decision: dict) -> dict:
    decision = dict(decision)
    decision.update({
        "fact_id": fact_id(claim["fact_id"], decision["method"], decision["code"], decision["decision"]),
        "product_fact_id": claim["fact_id"],
        "supplier_node_id": claim["supplier_node_id"],
        "inn": claim["inn"],
        "passage_id": claim["passage_id"],
        "source_url": claim["source_url"],
        "evidence_span": claim["span"],
        "relation": claim.get("relation", ""),
        "relation_state": claim.get("relation_state", ""),
        "split": claim["split"],
    })
    return decision
