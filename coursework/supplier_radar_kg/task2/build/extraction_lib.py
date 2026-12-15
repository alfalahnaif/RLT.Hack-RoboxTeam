"""Gate 6 role and product extraction from verified website passages.

Development passages may inform rules. Held-out passages are scored only after
the configuration is frozen. Missing evidence stays unresolved.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

TASK2 = Path(__file__).resolve().parents[1]
CORPUS = TASK2 / "data" / "corpus" / "passages.jsonl"
SPLIT = TASK2 / "evaluation" / "split_manifest.json"
IDENTITY = TASK2 / "data" / "identity_final" / "supplier_outcomes.csv"
CONFIG = TASK2 / "config" / "extraction.yaml"
_WS = re.compile(r"\s+")

try:
    import pymorphy3
    _MORPH = pymorphy3.MorphAnalyzer()
except Exception:
    _MORPH = None

ROLE_PATTERNS = {
    "MANUFACTURER": re.compile(r"производим|изготавливаем|являемся производител|собственно\w* производств", re.I),
    "DISTRIBUTOR": re.compile(r"дистрибьютор", re.I),
    "GENERAL_SUPPLIER": re.compile(r"оптовый поставщик|являемся поставщиком|поставляем|поставляет|осуществляем поставк|продажа оборудования|купить .{0,80}оптом|оптовая цена", re.I),
}
SERVICE_NOT_MANUFACTURING = re.compile(r"заправк|восстановлен\w* картридж|ремонт|обслужива|монтаж|установк", re.I)
NEGATION = re.compile(r"не явля|не производ|не поставл|не занима", re.I)
AUTHORIZED = re.compile(r"официальн\w* дистрибьютор|авторизованн\w* (?:дистрибьютор|партн)", re.I)
THIRD_PARTY_MAKER = re.compile(r"производител[ья]\s+[A-ZА-ЯЁ][\w-]{2,}", re.I)
PRODUCTS = [
    ("компьютер", re.compile(r"компьютер\w*", re.I)),
    ("сервер", re.compile(r"сервер\w*", re.I)),
    ("принтер", re.compile(r"принтер\w*", re.I)),
    ("монитор", re.compile(r"монитор\w*", re.I)),
    ("картридж", re.compile(r"картридж\w*", re.I)),
    ("периферийное оборудование", re.compile(r"периферийн\w+ оборудован\w*", re.I)),
    ("комплектующие", re.compile(r"комплектующ\w*", re.I)),
]


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def fact_id(*parts) -> str:
    return sha256("|".join(str(part) for part in parts).encode())[:16]


def lemma(token: str) -> str:
    word = token.casefold().replace("ё", "е")
    if _MORPH is None:
        return word
    parsed = _MORPH.parse(word)
    return parsed[0].normal_form if parsed else word


def normalize_text(text: str) -> str:
    tokens = re.findall(r"[0-9A-Za-zА-Яа-яЁё-]+", text or "")
    return " ".join(lemma(token) for token in tokens)


def load_config(path=CONFIG) -> dict:
    import yaml
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def load_passages(path=CORPUS) -> list[dict]:
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if sha256(row["text"].encode()) != row["passage_sha256"]:
            raise ValueError(f"Passage hash mismatch: {row['passage_id']}")
        rows.append(row)
    return rows


def verified_inns(path=IDENTITY) -> dict[str, dict]:
    import csv
    rows = list(csv.DictReader(Path(path).open(encoding="utf-8")))
    return {row["inn"]: row for row in rows if row.get("outcome") == "VERIFIED_WEBSITE"}


def split_ids(path=SPLIT) -> dict[str, str]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {item["passage_id"]: item["split"] for item in data["passages"]}


def admit(passages, allowed, splits) -> list[dict]:
    kept = []
    for row in passages:
        if row["inn"] not in allowed:
            continue
        if row["passage_id"] not in splits:
            raise ValueError(f"Passage is not in the frozen split: {row['passage_id']}")
        row = dict(row)
        row["split"] = splits[row["passage_id"]]
        kept.append(row)
    return kept


def _window(text: str, start: int, end: int, radius: int = 80) -> str:
    return text[max(0, start - radius):min(len(text), end + radius)]


def extract_roles(text: str, method: str) -> list[dict]:
    claims = []
    searchable = normalize_text(text) if method == "improved" else text
    # Patterns stay on the original text so the evidence span is exact.
    source = text or ""
    for label, pattern in ROLE_PATTERNS.items():
        match = pattern.search(source)
        if not match:
            continue
        window = _window(source, match.start(), match.end())
        if NEGATION.search(window):
            claims.append(_role(label, "REJECTED", "NEGATED", match, source, method))
            continue
        if label == "MANUFACTURER" and SERVICE_NOT_MANUFACTURING.search(window):
            claims.append(_role(label, "REJECTED", "SERVICE_IS_NOT_MANUFACTURING", match, source, method))
            continue
        if label == "MANUFACTURER" and THIRD_PARTY_MAKER.search(window) and not re.search(r"\bмы\b|наша компания", window, re.I):
            claims.append(_role(label, "REJECTED", "THIRD_PARTY_MANUFACTURER", match, source, method))
            continue
        state = "STATED"
        extra = ""
        if label == "DISTRIBUTOR" and AUTHORIZED.search(window):
            extra = "AUTHORIZED"
        elif label == "DISTRIBUTOR":
            extra = "NOT_AUTHORIZED"
        claims.append(_role(label, "ACCEPTED", state, match, source, method, extra))
    if method == "improved" and not any(item["label"] == "GENERAL_SUPPLIER" and item["status"] == "ACCEPTED" for item in claims):
        supply = re.search(r"поставк\w+(?:\s+\w+){0,4}\s+оборудован", searchable, re.I)
        if supply and not NEGATION.search(source):
            # The span is recovered from the original text when the lemma form differs.
            original = re.search(r"поставк\w+.{0,40}оборудован\w*", source, re.I)
            if original:
                claims.append(_role("GENERAL_SUPPLIER", "ACCEPTED", "STATED", original, source, method, "LEMMA_SUPPLY"))
    return claims


def _role(label, status, state, match, source, method, note="") -> dict:
    return {"kind": "role", "label": label, "status": status, "fact_state": state, "method": method,
            "rule_id": f"{method}:{label}:{state}", "note": note, "start": match.start(), "end": match.end(),
            "span": source[match.start():match.end()]}


def extract_products(text: str, method: str) -> list[dict]:
    found = []
    seen = set()
    for concept, pattern in PRODUCTS:
        for match in pattern.finditer(text or ""):
            key = lemma(match.group(0)) if method == "improved" else concept
            if key in seen:
                continue
            seen.add(key)
            window = _window(text, match.start(), match.end(), 50)
            service = bool(SERVICE_NOT_MANUFACTURING.search(window))
            found.append({"kind": "product", "label": concept, "normalized": lemma(match.group(0)) if method == "improved" else concept,
                          "status": "ACCEPTED", "fact_state": "STATED", "method": method,
                          "rule_id": f"{method}:product:{concept}", "service_context": service,
                          "start": match.start(), "end": match.end(), "span": match.group(0)})
    return found


def claims_for(passage: dict, method: str) -> list[dict]:
    text = passage["text"]
    rows = []
    for claim in extract_roles(text, method) + extract_products(text, method):
        claim = dict(claim)
        claim.update({"fact_id": fact_id(passage["inn"], passage["passage_id"], claim["label"], claim["start"], claim["status"], method),
                      "supplier_node_id": passage["supplier_node_id"], "inn": passage["inn"],
                      "passage_id": passage["passage_id"], "page_id": passage["page_id"],
                      "source_url": passage["final_url"], "title": passage.get("title", ""),
                      "retrieval_timestamp_utc": passage.get("retrieval_timestamp_utc", ""),
                      "page_sha256": passage["page_sha256"], "passage_sha256": passage["passage_sha256"],
                      "verification_method": passage.get("verification_method", ""),
                      "evidence": text, "split": passage.get("split", "")})
        if claim["span"] not in text:
            raise ValueError("Evidence span is not in the source passage")
        rows.append(claim)
    return rows


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


def dedupe(claims: list[dict]) -> list[dict]:
    seen, kept = set(), []
    for claim in claims:
        key = (claim["inn"], claim["passage_id"], claim["label"], claim["status"], claim["method"])
        if key in seen:
            continue
        seen.add(key)
        kept.append(claim)
    return kept
