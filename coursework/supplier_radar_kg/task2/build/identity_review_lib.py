"""Final identity review over a fixed URL list.

Decisions are computed from retrieved page text. A listed URL is a lead, not
an accepted result. Gate 4 and Gate 4B files are read and never rewritten.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import re

from discovery_v2_lib import (
    exact_inn_in_text, fetch_page, load_config, load_frozen_suppliers, name_on_page, page_id, sha256,
)

TASK2 = Path(__file__).resolve().parents[1]
FINAL = TASK2 / "data" / "identity_final"
GATE4_MANIFEST = TASK2 / "data" / "web" / "discovery_manifest.json"
GATE4B_MANIFEST = TASK2 / "data" / "web_v2" / "discovery_manifest.json"
GATE4B_SUPPLIERS = TASK2 / "data" / "web_v2" / "supplier_identity_results.csv"
CHANNEL = "INDEPENDENT_REVIEW"
_INN = re.compile(r"ИНН\D{0,12}(\d{10}|\d{12})(?!\d)")
_PHONE = re.compile(r"(?:\+7|8|7)[\s\-(]*\d{3}[\s\-)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}")
_STREET_BEFORE = re.compile(r"(?:улица|ул\.|проспект|пр-кт|шоссе|набережная)\s+([А-ЯЁа-яё-]{5,})", re.I)
_STREET_AFTER = re.compile(r"([А-ЯЁа-яё-]{5,})\s+(?:улица|ул\.|проспект|пр-кт)", re.I)

# Leads to retrieve. None of these fields is an accepted identity decision.
REVIEW_LEADS = [
    {"rank": "7", "inn": "7811756312", "domain": "pro100snab.ru", "ogrn": "1217800028445", "role": "multi_source",
     "urls": ["https://pro100snab.ru/", "https://pro100snab.ru/offerta/", "https://pro100snab.clients.site/",
              "https://saby.ru/profile/7811756312-781101001", "https://otc.ru/organization/all/1217800028445/"]},
    {"rank": "4", "inn": "7813645960", "domain": "mks.ru", "ogrn": "", "role": "conflict_check",
     "urls": ["https://mks.ru/ru/contacts"]},
    {"rank": "8", "inn": "7802693360", "domain": "caros.ru", "ogrn": "1197847159971", "role": "warning_check",
     "urls": ["https://caros.ru/", "https://caros.ru/contacts/", "https://caros.ru/policy/"]},
    {"rank": "6", "inn": "7806603021", "domain": "complife.su", "ogrn": "1227800123737", "role": "warning_check",
     "urls": ["https://complife.su/"]},
    {"rank": "9", "inn": "7806301091", "domain": "officeconnect.ru", "ogrn": "1047855016670", "role": "preserve_exact_inn",
     "urls": ["https://officeconnect.ru/"]},
]


def phones(text: str) -> set[str]:
    found = set()
    for raw in _PHONE.findall(text or ""):
        digits = re.sub(r"\D", "", raw)
        if len(digits) == 11 and digits[0] in "78":
            found.add(digits[1:])
    return found


def streets(text: str) -> set[str]:
    found = set()
    for pattern in (_STREET_BEFORE, _STREET_AFTER):
        for match in pattern.finditer(text or ""):
            found.add(match.group(1).casefold().replace("ё", "е"))
    return found


def labeled_inns(text: str) -> set[str]:
    return set(_INN.findall(text or ""))


def associates_domain(text: str, inn: str, domain: str) -> bool:
    """The same retrieved page contains the frozen INN and the candidate domain."""
    if not text or not exact_inn_in_text(text, inn) or domain.lower() not in text.lower():
        return False
    others = {item for item in labeled_inns(text) if len(item) == len(inn)} - {inn}
    if not others:
        return True
    for match in re.finditer(rf"(?<!\d){re.escape(inn)}(?!\d)", text):
        window = text[max(0, match.start() - 400):match.end() + 400].lower()
        if domain.lower() in window:
            return True
    return False


def operator_conflict(text: str, inn: str) -> str:
    """Another labeled INN of the same length presented as the page operator."""
    others = {item for item in labeled_inns(text) if len(item) == len(inn)} - {inn}
    if not others:
        return ""
    if exact_inn_in_text(text, inn):
        return ""
    return sorted(others)[0]


def multi_source_chain(pages: list[dict], inn: str, ogrn: str, domain: str, legal_name: str) -> dict:
    """All listed checks must be true on retrieved pages. Missing pages fail the chain."""
    def texts(predicate):
        return [page.get("text") or "" for page in pages if page.get("text") and not page.get("error") and predicate(page)]

    saby = texts(lambda page: "saby.ru" in (page.get("final_url") or ""))
    otc = texts(lambda page: "otc.ru" in (page.get("final_url") or ""))
    site = texts(lambda page: domain in (page.get("final_url") or ""))
    hosted = texts(lambda page: "clients.site" in (page.get("final_url") or ""))
    policy = [text for page in pages if domain in (page.get("final_url") or "")
              and re.search(r"offerta|privacy|policy|politika|oferta", page.get("final_url") or "", re.I)
              for text in [page.get("text") or ""] if text]
    site_phones = set().union(*(phones(text) for text in site))
    hosted_phones = set().union(*(phones(text) for text in hosted))
    site_streets = set().union(*(streets(text) for text in site))
    hosted_streets = set().union(*(streets(text) for text in hosted))
    conflicts = [operator_conflict(text, inn) for text in site if operator_conflict(text, inn)]
    checks = {
        "saby_associates_inn_and_domain": any(associates_domain(text, inn, domain) for text in saby),
        "otc_associates_inn_and_domain": any(associates_domain(text, inn, domain) for text in otc),
        "policy_names_operator": any(name_on_page(legal_name, text) and re.search(r"оператор", text, re.I) for text in policy),
        "hosted_page_publishes_inn_and_ogrn": any(exact_inn_in_text(text, inn) and exact_inn_in_text(text, ogrn) for text in hosted),
        "matching_phone": bool(site_phones & hosted_phones),
        "matching_street": bool(site_streets & hosted_streets),
        "no_conflicting_operator": not conflicts,
    }
    return {"accepted": all(checks.values()), "checks": checks, "conflicting_inn": conflicts[0] if conflicts else ""}


def judge_lead(lead: dict, pages: list[dict], legal_name: str) -> dict:
    own = [page for page in pages if page.get("inn") == lead["inn"]]
    if lead["role"] == "multi_source":
        chain = multi_source_chain(own, lead["inn"], lead["ogrn"], lead["domain"], legal_name)
        if chain["accepted"]:
            support = [page.get("final_url") or "" for page in own if page.get("text") and not page.get("error")]
            hosted = next((page for page in own if "clients.site" in (page.get("final_url") or "")), None)
            return {"domain_status": "VERIFIED", "method": "VERIFIED_MULTI_SOURCE_IDENTITY",
                    "outcome": "VERIFIED_WEBSITE", "reason": "", "checks": chain["checks"],
                    "evidence_url": f"https://{lead['domain']}/",
                    "evidence_urls": " | ".join(dict.fromkeys(item for item in support if item)),
                    "evidence_passage": _around((hosted or {}).get("text") or "", lead["inn"])}
        return {"domain_status": "CANDIDATE", "method": "", "outcome": "UNRESOLVED",
                "reason": "MULTI_SOURCE_CHAIN_INCOMPLETE", "checks": chain["checks"], "evidence_url": ""}
    if lead["role"] == "conflict_check":
        for page in own:
            other = operator_conflict(page.get("text") or "", lead["inn"])
            if other:
                return {"domain_status": "REJECTED", "method": "CONFLICTING_OPERATOR_INN", "outcome": "UNRESOLVED",
                        "reason": "CONFLICTING_OPERATOR_INN", "conflicting_inn": other,
                        "evidence_url": page.get("final_url") or page.get("requested_url") or "",
                        "evidence_passage": _around(page.get("text") or "", other)}
        return {"domain_status": "CANDIDATE", "method": "", "outcome": "UNRESOLVED",
                "reason": "NO_VERIFIED_OFFICIAL_WEBSITE", "evidence_url": ""}
    if lead["role"] == "preserve_exact_inn":
        for page in own:
            if exact_inn_in_text(page.get("text") or "", lead["inn"]) and lead["domain"] in (page.get("final_url") or ""):
                return {"domain_status": "VERIFIED", "method": "EXACT_OPERATOR_INN", "outcome": "VERIFIED_WEBSITE",
                        "reason": "", "evidence_url": page.get("final_url") or "",
                        "evidence_passage": _around(page.get("text") or "", lead["inn"])}
        return {"domain_status": "CANDIDATE", "method": "", "outcome": "UNRESOLVED",
                "reason": "EXACT_INN_NOT_ON_RETRIEVED_PAGE", "evidence_url": ""}
    # Name, city, or activity differences stay warnings. A different operator INN rejects.
    for page in own:
        if lead["domain"] not in (page.get("final_url") or page.get("requested_url") or ""):
            continue
        other = operator_conflict(page.get("text") or "", lead["inn"])
        if other:
            return {"domain_status": "REJECTED", "method": "CONFLICTING_OPERATOR_INN", "outcome": "UNRESOLVED",
                    "reason": "CONFLICTING_OPERATOR_INN", "conflicting_inn": other,
                    "evidence_url": page.get("final_url") or "", "evidence_passage": _around(page.get("text") or "", other)}
    warning = ""
    blob = " ".join(page.get("text") or "" for page in own)
    if re.search(r"москв", blob, re.I) and not re.search(r"санкт-петербург|петербург", blob, re.I):
        warning = "ADDRESS_ACTIVITY_WARNING"
    return {"domain_status": "CANDIDATE", "method": "", "outcome": "UNRESOLVED",
            "reason": "NO_VERIFIED_OFFICIAL_WEBSITE", "warning": warning, "evidence_url": ""}


def _around(text: str, needle: str) -> str:
    at = text.find(needle)
    if at < 0:
        return ""
    return re.sub(r"\s+", " ", text[max(0, at - 160):at + 180]).strip()[:400]


def stamp(supplier, url, fetched, when) -> dict:
    record = {"supplier_node_id": supplier["supplier_node_id"], "inn": supplier["inn"], "rank": str(supplier["rank"]),
              "discovery_channel": CHANNEL, "requested_url": url, "final_url": fetched["final_url"],
              "title": fetched["title"], "retrieval_timestamp_utc": when, "http_status": fetched["http_status"],
              "content_sha256": fetched["content_sha256"], "text": fetched["text"], "error": fetched["error"]}
    record["page_id"] = page_id(record)
    record["html"] = fetched.get("html") or ""
    return record


def collect_leads(suppliers, fetcher, clock) -> list[dict]:
    by_inn = {row["inn"]: row for row in suppliers}
    pages = []
    for lead in REVIEW_LEADS:
        supplier = by_inn[lead["inn"]]
        for url in lead["urls"]:
            fetched = fetch_page(fetcher, url)
            pages.append(stamp(supplier, url, fetched, clock()))
    for page in pages:
        page.pop("html", None)
    return pages


def review(suppliers, baseline_rows, pages) -> dict:
    by_inn = {row["inn"]: row for row in suppliers}
    names = {row["inn"]: row.get("legal_or_business_name", "") for row in baseline_rows}
    decisions = {lead["inn"]: judge_lead(lead, pages, names.get(lead["inn"], "")) for lead in REVIEW_LEADS}
    rows = []
    for supplier in suppliers:
        base = next(row for row in baseline_rows if row["inn"] == supplier["inn"])
        decision = decisions.get(supplier["inn"])
        if decision is None:
            rows.append({**base, "review_decision": "UNCHANGED", "verification_method": base.get("verification_method", ""),
                         "outcome": base.get("outcome") or "UNRESOLVED",
                         "unresolved_reason": base.get("unresolved_reason") or "NO_VERIFIED_OFFICIAL_WEBSITE"})
            continue
        verified = decision["outcome"] == "VERIFIED_WEBSITE"
        rows.append({
            "rank": supplier["rank"], "inn": supplier["inn"], "supplier_node_id": supplier["supplier_node_id"],
            "distinct_relevant_lot_count": supplier["distinct_relevant_lot_count"],
            "legal_or_business_name": base.get("legal_or_business_name", ""),
            "candidate_domains": decision.get("evidence_url") and _domain(decision["evidence_url"]) or base.get("candidate_domains", ""),
            "verified_website": decision["evidence_url"] if verified else "",
            "identity_evidence": decision["method"] or base.get("identity_evidence", ""),
            "evidence_urls": decision.get("evidence_urls") or decision.get("evidence_url", ""),
            "verification_method": decision["method"],
            "outcome": decision["outcome"],
            "unresolved_reason": "" if verified else decision["reason"],
            "review_decision": decision["domain_status"],
            "warning": decision.get("warning", ""),
            "conflicting_inn": decision.get("conflicting_inn", ""),
            "evidence_passage": decision.get("evidence_passage", ""),
        })
    return {"rows": rows, "decisions": decisions}


def _domain(url: str) -> str:
    host = url.split("/")[2] if "://" in url else url
    return host[4:] if host.startswith("www.") else host


def render_review(suppliers, pages, decisions_doc, gate4, gate4b) -> dict[str, bytes]:
    files = {}
    columns = ["rank", "inn", "supplier_node_id", "distinct_relevant_lot_count", "legal_or_business_name",
               "candidate_domains", "verified_website", "identity_evidence", "evidence_urls", "verification_method",
               "outcome", "unresolved_reason", "review_decision", "warning", "conflicting_inn"]
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(decisions_doc["rows"])
    files["supplier_outcomes.csv"] = buf.getvalue().encode()
    evidence = []
    for row in decisions_doc["rows"]:
        if row.get("evidence_passage") or row.get("verification_method"):
            evidence.append({"supplier_node_id": row["supplier_node_id"], "inn": row["inn"],
                             "method": row.get("verification_method", ""), "source_url": row.get("evidence_urls", ""),
                             "passage": row.get("evidence_passage", ""), "outcome": row["outcome"],
                             "conflicting_inn": row.get("conflicting_inn", "")})
    files["identity_evidence.jsonl"] = "".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in evidence).encode()
    lines = []
    for page in pages:
        record = {key: page.get(key, "") for key in ("page_id", "supplier_node_id", "inn", "discovery_channel", "requested_url", "final_url", "title", "retrieval_timestamp_utc", "http_status", "content_sha256", "error")}
        record["text"] = page.get("text") or ""
        lines.append(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        if record["page_id"] and record["text"]:
            files[f"snapshots/{record['page_id']}.txt"] = record["text"].encode()
    files["snapshots/pages.jsonl"] = "".join(lines).encode()
    manifest = {
        "gate": "identity_final",
        "references": {"gate4_manifest_sha256": sha256(json.dumps(gate4, sort_keys=True).encode()),
                       "gate4b_api_calls": gate4b.get("api_calls"), "gate4b_verified_official_websites": gate4b.get("verified_official_websites")},
        "suppliers": len(decisions_doc["rows"]),
        "verified_suppliers": sum(row["outcome"] == "VERIFIED_WEBSITE" for row in decisions_doc["rows"]),
        "decisions": {row["inn"]: {"outcome": row["outcome"], "method": row.get("verification_method", ""),
                                   "reason": row.get("unresolved_reason", ""), "review": row.get("review_decision", "")}
                      for row in decisions_doc["rows"]},
        "synthetic_results": False,
    }
    files["identity_manifest.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    return files


def load_baseline(path=GATE4B_SUPPLIERS):
    return list(csv.DictReader(Path(path).open(encoding="utf-8")))


def load_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
