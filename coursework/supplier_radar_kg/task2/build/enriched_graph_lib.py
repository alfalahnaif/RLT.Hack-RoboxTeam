"""Task 2 graph tables. The frozen Task 1 CSVs are referenced, not rewritten.

Accepted web facts come from Gate 6B Method C. Ambiguous category links stay
in the diagnostic file and do not become MAPPED_TO edges.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from extraction_lib import fact_id, sha256

SUPPLY_RELATIONS = {"SELLS_PRODUCT", "SUPPLIES_PRODUCT", "OFFERS_PRODUCT"}
SERVICE_RELATIONS = {"SERVICES_PRODUCT", "REFILLS_PRODUCT"}
MENTION_RELATIONS = {"MENTIONS_PRODUCT"}


def role_node_id(label: str) -> str:
    return fact_id("SupplierRole", label)


def product_node_id(label: str) -> str:
    return fact_id("ProductConcept", label)


def claim_node_id(fact: str) -> str:
    return fact_id("EvidenceClaim", fact)


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def build_tables(passages: list[dict], claims: list[dict], links: list[dict], category_ids: dict[str, str]) -> dict:
    by_passage = {row["passage_id"]: row for row in passages}
    by_claim = {row["fact_id"]: row for row in claims}
    roles, products, passage_rows, pages, claims_out = {}, {}, {}, {}, []
    has_role, has_product, supports, mapped = [], [], [], []
    accepted_links, unresolved = [], []
    for claim in claims:
        if claim.get("status") != "ACCEPTED":
            unresolved.append({**_public(claim), "reason": claim.get("fact_state") or claim.get("status")})
            continue
        passage = by_passage[claim["passage_id"]]
        if claim["inn"] != passage["inn"] or claim["supplier_node_id"] != passage["supplier_node_id"]:
            raise ValueError("Claim supplier does not match the passage")
        if claim["span"] not in passage["text"]:
            raise ValueError("Claim span is not in the passage")
        passage_rows[passage["passage_id"]] = _passage(passage)
        pages[passage["page_id"]] = _page(passage)
        evidence = _evidence(claim, passage)
        if claim["kind"] == "role" and claim.get("fact_state") == "STATED":
            roles[claim["label"]] = {"node_id": role_node_id(claim["label"]), "node_type": "SupplierRole", "role_label": claim["label"]}
            has_role.append(_edge("HAS_ROLE", claim["supplier_node_id"], "Supplier", role_node_id(claim["label"]), "SupplierRole", evidence))
            claims_out.append(evidence)
        elif claim["kind"] == "product" and claim.get("fact_state") == "STATED":
            products[claim["label"]] = {"node_id": product_node_id(claim["label"]), "node_type": "ProductConcept",
                                         "concept_label": claim["label"], "normalized_label": claim.get("normalized") or claim["label"]}
            has_product.append(_edge("HAS_PRODUCT_EVIDENCE", claim["supplier_node_id"], "Supplier", product_node_id(claim["label"]), "ProductConcept", evidence))
            claims_out.append(evidence)
        else:
            unresolved.append({**_public(claim), "reason": "NOT_AN_ACCEPTED_STATED_FACT"})
    for link in links:
        claim = by_claim.get(link["product_fact_id"])
        if claim is None:
            raise ValueError("Category link has no product claim")
        if link.get("decision") == "INFERRED" and link.get("code"):
            if link["code"] not in category_ids:
                unresolved.append({**link, "reason": "CODE_NOT_IN_FROZEN_GRAPH"})
                continue
            accepted_links.append(link)
            mapped.append(_edge("MAPPED_TO", product_node_id(claim["label"]), "ProductConcept", category_ids[link["code"]], "OKPD2Category",
                                {**_evidence(claim, by_passage[claim["passage_id"]]), "okpd2_code": link["code"], "fact_state": "INFERRED",
                                 "category_reason": link.get("reason", "")}))
        else:
            unresolved.append({**link, "reason": link.get("reason") or link.get("decision")})
    supports = [_edge("SUPPORTS", row["passage_id"], "TextPassage", claim_node_id(row["fact_id"]), "EvidenceClaim", row) for row in claims_out]
    return {"roles": list(roles.values()), "products": list(products.values()), "passages": list(passage_rows.values()),
            "pages": list(pages.values()), "claims": claims_out, "has_role": _unique(has_role), "has_product": _unique(has_product),
            "supports": _unique(supports), "mapped": _unique(mapped), "unresolved": unresolved, "accepted_links": accepted_links}


def _passage(row: dict) -> dict:
    return {"node_id": row["passage_id"], "node_type": "TextPassage", "passage_id": row["passage_id"], "page_id": row["page_id"],
            "supplier_node_id": row["supplier_node_id"], "inn": row["inn"], "source_url": row["final_url"], "title": row.get("title", ""),
            "passage_sha256": row["passage_sha256"], "page_sha256": row["page_sha256"], "text": row["text"]}


def _page(row: dict) -> dict:
    return {"node_id": row["page_id"], "node_type": "WebPage", "page_id": row["page_id"], "source_url": row["final_url"],
            "title": row.get("title", ""), "retrieval_timestamp_utc": row.get("retrieval_timestamp_utc", ""),
            "page_sha256": row["page_sha256"], "supplier_node_id": row["supplier_node_id"], "inn": row["inn"]}


def _evidence(claim: dict, passage: dict) -> dict:
    return {"fact_id": claim["fact_id"], "node_id": claim_node_id(claim["fact_id"]), "node_type": "EvidenceClaim",
            "supplier_node_id": claim["supplier_node_id"], "inn": claim["inn"], "kind": claim["kind"], "label": claim.get("label", ""),
            "relation": claim.get("relation", ""), "relation_state": claim.get("relation_state", ""), "relation_reason": claim.get("relation_reason", ""),
            "fact_state": claim.get("fact_state", ""), "method": "transformer", "rule_id": claim.get("rule_id", ""),
            "passage_id": claim["passage_id"], "page_id": passage["page_id"], "source_url": passage["final_url"], "title": passage.get("title", ""),
            "retrieval_timestamp_utc": passage.get("retrieval_timestamp_utc", ""), "evidence_span": claim.get("span", ""),
            "start": claim.get("start", ""), "end": claim.get("end", ""), "page_sha256": passage["page_sha256"],
            "passage_sha256": passage["passage_sha256"], "verification_method": passage.get("verification_method", ""),
            "review_status": "PENDING_HUMAN_REVIEW"}


def _public(claim: dict) -> dict:
    return {key: claim.get(key, "") for key in ("fact_id", "supplier_node_id", "inn", "passage_id", "label", "kind", "fact_state", "source_url")}


def _edge(kind: str, source: str, source_type: str, target: str, target_type: str, evidence: dict) -> dict:
    edge_id = fact_id(kind, source, target, evidence.get("fact_id", ""))
    return {"edge_id": edge_id, "relationship_type": kind, "source_id": source, "source_type": source_type,
            "target_id": target, "target_type": target_type, "fact_id": evidence.get("fact_id", ""),
            "supplier_node_id": evidence.get("supplier_node_id", ""), "inn": evidence.get("inn", ""),
            "fact_state": evidence.get("fact_state", ""), "relation": evidence.get("relation", ""),
            "relation_state": evidence.get("relation_state", ""), "passage_id": evidence.get("passage_id", ""),
            "evidence_span": evidence.get("evidence_span", ""), "source_url": evidence.get("source_url", ""),
            "okpd2_code": evidence.get("okpd2_code", ""), "category_reason": evidence.get("category_reason", ""),
            "review_status": "PENDING_HUMAN_REVIEW"}


def _unique(rows: list[dict]) -> list[dict]:
    seen, kept = set(), []
    for row in sorted(rows, key=lambda item: item["edge_id"]):
        if row["edge_id"] in seen:
            continue
        seen.add(row["edge_id"])
        kept.append(row)
    return kept


def file_sha256(path: Path) -> str:
    return sha256(path.read_bytes())
