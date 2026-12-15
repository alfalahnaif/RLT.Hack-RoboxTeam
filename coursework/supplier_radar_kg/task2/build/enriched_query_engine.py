"""Q4 and Q5 over the frozen Top 10 plus accepted web claims.

Historical lot evidence stays in the Task 1 graph. Web evidence is optional.
A company-role claim can satisfy Q5 without an accepted OKPD2 link.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from enriched_graph_lib import MENTION_RELATIONS, SERVICE_RELATIONS, SUPPLY_RELATIONS

TASK2 = Path(__file__).resolve().parents[1]
TOP10 = TASK2 / "data" / "top10" / "top10_suppliers.csv"
IDENTITY = TASK2 / "data" / "identity_final" / "supplier_outcomes.csv"


def load_top10(path=TOP10) -> list[dict]:
    return list(csv.DictReader(path.open(encoding="utf-8")))


def load_identity(path=IDENTITY) -> dict[str, dict]:
    return {row["inn"]: row for row in csv.DictReader(path.open(encoding="utf-8"))}


def q5_outcome(has_website: bool, roles: set[str], relations: set[str]) -> str:
    if not has_website:
        return "UNRESOLVED_WEB_EVIDENCE"
    product = bool(relations & (SUPPLY_RELATIONS | SERVICE_RELATIONS | MENTION_RELATIONS))
    if roles and product:
        return "HISTORICAL_AND_BOTH"
    if roles:
        return "HISTORICAL_AND_ROLE_EVIDENCE"
    if product:
        return "HISTORICAL_AND_PRODUCT_EVIDENCE"
    return "UNRESOLVED_WEB_EVIDENCE"


def answer(top10: list[dict], identity: dict[str, dict], claims: list[dict], links: list[dict]) -> dict:
    if len(top10) != 10:
        raise ValueError("Q4 and Q5 require the frozen ten suppliers")
    by_supplier_claims = {}
    for claim in claims:
        if claim.get("status") == "ACCEPTED" and claim.get("fact_state") == "STATED":
            by_supplier_claims.setdefault(claim["supplier_node_id"], []).append(claim)
    inferred = [link for link in links if link.get("decision") == "INFERRED" and link.get("code")]
    ambiguous = [link for link in links if link.get("decision") != "INFERRED"]
    q4, q5, q4_evidence, q5_evidence = [], [], [], []
    for supplier in top10:
        node = supplier["supplier_node_id"]
        info = identity.get(supplier["inn"], {})
        website = info.get("verified_website", "") if info.get("outcome") == "VERIFIED_WEBSITE" else ""
        own = by_supplier_claims.get(node, [])
        roles = [claim for claim in own if claim["kind"] == "role"]
        products = [claim for claim in own if claim["kind"] == "product"]
        role_labels = sorted({claim["label"] for claim in roles})
        relations = {claim.get("relation", "") for claim in products if claim.get("relation_state") == "STATED"}
        own_links = [link for link in inferred if link.get("supplier_node_id") == node]
        own_ambiguous = [link for link in ambiguous if link.get("supplier_node_id") == node]
        outcome = q5_outcome(bool(website), set(role_labels), relations)
        q4.append({
            "rank": supplier["rank"], "supplier_node_id": node, "inn": supplier["inn"],
            "legal_or_business_name": info.get("legal_or_business_name", ""),
            "historical_distinct_lot_count": supplier["distinct_relevant_lot_count"],
            "verified_website": website, "role_labels": "|".join(role_labels),
            "evidence_spans": " | ".join(claim.get("span", "") for claim in roles),
            "source_urls": " | ".join(sorted({claim.get("source_url", "") for claim in roles})),
            "fact_states": "|".join(sorted({claim.get("fact_state", "") for claim in roles})) or "UNRESOLVED",
            "review_status": "PENDING_HUMAN_REVIEW" if roles else "NOT_APPLICABLE",
            "identity_verification_method": info.get("verification_method", ""),
            "unresolved_reason": "" if roles else (info.get("unresolved_reason") or "NO_VERIFIED_WEBSITE_ROLE"),
        })
        q4_evidence.extend(_evidence_row(supplier, claim) for claim in roles)
        q5.append({
            "rank": supplier["rank"], "supplier_node_id": node, "inn": supplier["inn"],
            "legal_or_business_name": info.get("legal_or_business_name", ""),
            "historical_distinct_lot_count": supplier["distinct_relevant_lot_count"],
            "historical_category_evidence": "true", "verified_website": website,
            "company_role_evidence": "true" if role_labels else "false",
            "role_labels": "|".join(role_labels),
            "product_concepts": "|".join(sorted({claim["label"] for claim in products})),
            "product_supply_evidence": "true" if relations & SUPPLY_RELATIONS else "false",
            "product_service_evidence": "true" if relations & SERVICE_RELATIONS else "false",
            "product_mention_evidence": "true" if relations & MENTION_RELATIONS else "false",
            "accepted_category_codes": "|".join(sorted({link["code"] for link in own_links})),
            "ambiguous_category_count": len(own_ambiguous),
            "outcome": outcome, "review_status": "PENDING_HUMAN_REVIEW" if website else "NOT_APPLICABLE",
            "identity_verification_method": info.get("verification_method", ""),
        })
        q5_evidence.extend(_evidence_row(supplier, claim) for claim in own)
    qualifying = [row for row in q5 if row["outcome"] != "UNRESOLVED_WEB_EVIDENCE"]
    return {"q4": q4, "q5": q5, "q4_evidence": q4_evidence, "q5_evidence": q5_evidence, "qualifying": qualifying}


def _evidence_row(supplier: dict, claim: dict) -> dict:
    return {"rank": supplier["rank"], "supplier_node_id": supplier["supplier_node_id"], "inn": supplier["inn"],
            "kind": claim.get("kind", ""), "label": claim.get("label", ""), "relation": claim.get("relation", ""),
            "relation_state": claim.get("relation_state", ""), "fact_state": claim.get("fact_state", ""),
            "evidence_span": claim.get("span", ""), "source_url": claim.get("source_url", ""),
            "passage_id": claim.get("passage_id", ""), "fact_id": claim.get("fact_id", ""),
            "review_status": "PENDING_HUMAN_REVIEW", "reviewer": "", "review_date": "", "review_decision": "", "notes": ""}


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8")
