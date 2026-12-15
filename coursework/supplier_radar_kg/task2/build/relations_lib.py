"""Supplier-product relations from the words around a stated product mention.

A mention can be stated while the commercial relation stays unresolved.
Refilling and servicing do not become supply or manufacturing.
"""
from __future__ import annotations

import re

from extraction_lib import fact_id

REFILL = re.compile(r"заправ", re.I)
SERVICE = re.compile(r"обслужив|ремонт|монтаж|установк", re.I)
SUPPLY = re.compile(r"поставля", re.I)
SELL = re.compile(r"купить|в корзину|оптовая цена|оптом", re.I)
MANUFACTURE = re.compile(r"производим|изготавливаем|собственно\w* производств", re.I)
OWN = re.compile(r"\bмы\b|наша компания", re.I)
DISTRIBUTE = re.compile(r"дистрибьют", re.I)
NEGATION = re.compile(r"не явля|не производ|не поставл|не прода", re.I)
THIRD_PARTY = re.compile(r"производител[ья]\s+[A-ZА-ЯЁ][\w-]{1,}", re.I)
OUT_OF_SCOPE = re.compile(r"мыл|туалетн|гигиен", re.I)


def window(text: str, start: int, end: int, radius: int = 140) -> str:
    return text[max(0, start - radius):min(len(text), end + radius)]


def relation_for(text: str, start: int, end: int) -> dict:
    local = window(text, start, end)
    if OUT_OF_SCOPE.search(local):
        return _relation("MENTIONS_PRODUCT", "OUT_OF_SCOPE_CONTEXT", "UNRESOLVED", local)
    if NEGATION.search(local) and (SUPPLY.search(local) or SELL.search(local) or MANUFACTURE.search(local)):
        return _relation("MENTIONS_PRODUCT", "NEGATED_RELATION", "UNRESOLVED", local)
    if THIRD_PARTY.search(local) and not OWN.search(local):
        return _relation("MENTIONS_PRODUCT", "THIRD_PARTY_MANUFACTURER", "STATED", local)
    if REFILL.search(local):
        return _relation("REFILLS_PRODUCT", "REFILL_WINDOW", "STATED", local)
    if MANUFACTURE.search(local) and OWN.search(local):
        return _relation("MANUFACTURES_PRODUCT", "EXPLICIT_OWN_PRODUCTION", "STATED", local)
    if SERVICE.search(local) and not SELL.search(local) and not SUPPLY.search(local):
        return _relation("SERVICES_PRODUCT", "SERVICE_WINDOW", "STATED", local)
    before = text[max(0, start - 40):start]
    if re.search(r"для\s+(?:\w+\s+){0,3}$", before, re.I):
        return _relation("MENTIONS_PRODUCT", "COMPATIBILITY_MENTION", "STATED", local)
    if DISTRIBUTE.search(local):
        return _relation("DISTRIBUTES_PRODUCT", "DISTRIBUTOR_WINDOW", "STATED", local)
    if SUPPLY.search(local):
        return _relation("SUPPLIES_PRODUCT", "SUPPLY_WINDOW", "STATED", local)
    if SELL.search(local):
        return _relation("SELLS_PRODUCT", "COMMERCIAL_WINDOW", "STATED", local)
    return _relation("MENTIONS_PRODUCT", "NO_RELATION_CUE", "UNRESOLVED", local)


def _relation(kind: str, reason: str, state: str, evidence: str) -> dict:
    return {"relation": kind, "relation_reason": reason, "relation_state": state, "relation_window": evidence}


def attach(claim: dict, passage_text: str) -> dict:
    relation = relation_for(passage_text, claim["start"], claim["end"])
    claim = dict(claim)
    claim.update(relation)
    claim["relation_fact_id"] = fact_id(claim["fact_id"], relation["relation"], relation["relation_reason"])
    if relation["relation_window"] and relation["relation_window"] not in (" " + passage_text + " ") and relation["relation_window"] not in passage_text:
        raise ValueError("Relation window is not taken from the source passage")
    return claim
