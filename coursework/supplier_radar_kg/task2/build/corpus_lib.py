"""Gate 5 corpus from verified company websites only.

Registry pages are not admitted. Passage text stays the original Russian
retrieved from one page. Machine relevance flags are not human labels.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import re
from urllib.parse import urljoin

from discovery_v2_lib import fetch_page, page_id, sha256
from identity_review_lib import FINAL

TASK2 = Path(__file__).resolve().parents[1]
CORPUS = TASK2 / "data" / "corpus"
EVAL = TASK2 / "evaluation"
_WS = re.compile(r"\s+")
_LINK = re.compile(r"""href=["']([^"'#]+)["']""", re.I)
_CATALOGUE = re.compile(r"catalog|katalog|categor|product|tovar|kartrid|printer|komp", re.I)
_PREFERRED = re.compile(r"orgtehn|kartrid|printer|komp|noutbuk|perifer|mfu|ofisn|компьютер|картридж|принтер", re.I)
_WEAK = re.compile(r"bumaga|mebel|kanct|hoztovar|podark|knig|himiy|bytov|mylo|tualet", re.I)
_RELEVANT = re.compile(
    r"компьютер|ноутбук|монитор|перифер|принтер|мфу|картридж|комплектующ|сервер|оргтехник|"
    r"дистриб|производител|поставщик|заправк", re.I)
OFFICE_URLS = [
    "https://officeconnect.ru/", "https://officeconnect.ru/about/", "https://officeconnect.ru/products/",
    "https://officeconnect.ru/products/cartridges/", "https://officeconnect.ru/products/service/",
    "https://officeconnect.ru/price/",
]
CORPUS_COLUMNS = ["passage_id", "supplier_node_id", "inn", "source_url", "russian_text", "role_label",
                 "product_concept_label", "entity_link_label", "evidence_valid", "annotator", "notes"]


def verified_suppliers(outcome_rows: list[dict]) -> list[dict]:
    return [row for row in outcome_rows if row.get("outcome") == "VERIFIED_WEBSITE" and row.get("verified_website")]


def page_type(url: str) -> str:
    path = url.lower()
    if re.search(r"about|o-kompan", path):
        return "about"
    if re.search(r"price|prajs|ceny", path):
        return "price"
    if re.search(r"cartridge|kartrid|product|catalog|katalog", path):
        return "catalogue"
    if re.search(r"service|uslug", path):
        return "service"
    if path.rstrip("/").endswith(".ru") or path.endswith(".ru/"):
        return "home"
    return "other"


def catalogue_links(base_url: str, html: str, limit: int = 6) -> list[str]:
    found = []
    host = base_url.split("/")[2]
    for href in _LINK.findall(html or ""):
        if not _CATALOGUE.search(href):
            continue
        url = urljoin(base_url, href).split("#")[0]
        if host not in url or any(item[1] == url for item in found):
            continue
        if _WEAK.search(href):
            rank = 2
        elif _PREFERRED.search(href):
            rank = 0
        else:
            rank = 1
        found.append((rank, url))
    found.sort(key=lambda item: (item[0], item[1]))
    return [url for _rank, url in found[:limit]]


def planned_urls(verified_row: dict, homepage_html: str = "") -> list[str]:
    site = verified_row["verified_website"].rstrip("/")
    if "officeconnect.ru" in site:
        return list(OFFICE_URLS)
    urls = [site + "/"]
    urls.extend(catalogue_links(site + "/", homepage_html))
    return urls


def collect_pages(verified_rows, fetcher, clock) -> list[dict]:
    pages = []
    for row in verified_rows:
        home = fetch_page(fetcher, row["verified_website"])
        first = _stamp(row, row["verified_website"], home, clock())
        pages.append(first)
        for url in planned_urls(row, first.get("html") or "")[1:]:
            pages.append(_stamp(row, url, fetch_page(fetcher, url), clock()))
    for page in pages:
        page.pop("html", None)
    return pages


def _stamp(row, url, fetched, when) -> dict:
    record = {"supplier_node_id": row["supplier_node_id"], "inn": row["inn"],
              "verification_method": row.get("verification_method", ""), "requested_url": url,
              "final_url": fetched["final_url"], "title": fetched["title"], "retrieval_timestamp_utc": when,
              "http_status": fetched["http_status"], "content_sha256": fetched["content_sha256"],
              "text": fetched["text"], "error": fetched["error"], "page_type": page_type(fetched["final_url"] or url),
              "collection_method": "TARGETED_VERIFIED_SITE"}
    record["page_id"] = page_id({"inn": row["inn"], "requested_url": url, "content_sha256": fetched["content_sha256"], "error": fetched["error"]})
    record["html"] = fetched.get("html") or ""
    return record


def iter_passages(text: str):
    """Group sentences from one page into passages of roughly 320 characters."""
    cursor = 0
    buffer, start, end = [], None, 0
    for part in re.split(r"(?<=[.!?])\s+", text or ""):
        at = text.find(part, cursor)
        if at < 0:
            at = cursor
        cursor = at + len(part)
        cleaned = _WS.sub(" ", part).strip()
        if len(cleaned) < 40:
            continue
        if start is None:
            start = at
        buffer.append(cleaned)
        end = cursor
        if sum(len(item) for item in buffer) >= 320:
            yield start, end, " ".join(buffer)
            buffer, start = [], None
    if buffer and sum(len(item) for item in buffer) >= 80:
        yield start, end, " ".join(buffer)


def build_passages(pages: list[dict]) -> list[dict]:
    raw = []
    for page in pages:
        if page.get("error") or not page.get("text"):
            continue
        if page.get("http_status") not in (200, "200"):
            continue
        for start, end, text in iter_passages(page["text"]):
            digest = sha256(text.encode())
            raw.append({
                "passage_id": sha256(f"{page['inn']}|{page['final_url']}|{start}|{digest}".encode())[:16],
                "supplier_node_id": page["supplier_node_id"], "inn": page["inn"],
                "verification_method": page.get("verification_method", ""), "page_id": page["page_id"],
                "requested_url": page["requested_url"], "final_url": page["final_url"], "title": page.get("title", ""),
                "retrieval_timestamp_utc": page.get("retrieval_timestamp_utc", ""), "text": text,
                "start": start, "end": end, "page_sha256": page["content_sha256"], "passage_sha256": digest,
                "page_type": page.get("page_type", ""), "collection_method": page.get("collection_method", ""),
                "relevant": bool(_RELEVANT.search(text)),
            })
    counts: dict[str, int] = {}
    for item in raw:
        key = _WS.sub(" ", item["text"].casefold())
        counts[key] = counts.get(key, 0) + 1
    seen = set()
    kept = []
    for item in raw:
        key = _WS.sub(" ", item["text"].casefold())
        boilerplate = counts[key] >= 3 and len(item["text"]) < 220
        duplicate = item["passage_sha256"] in seen
        seen.add(item["passage_sha256"])
        if boilerplate or duplicate:
            continue
        kept.append(item)
    kept.sort(key=lambda item: (item["inn"], item["final_url"], item["start"], item["passage_id"]))
    return kept


def tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-zа-яё0-9-]{3,}", text.casefold().replace("ё", "е")))


def near_duplicate(left: str, right: str) -> bool:
    a, b = tokens(left), tokens(right)
    if not a or not b:
        return False
    return len(a & b) / len(a | b) >= 0.8


def split_passages(passages: list[dict]) -> dict:
    """Passage split inside the verified companies. It is not a company hold-out."""
    dev, evaluation, assigned = [], [], []
    for item in passages:
        if any(near_duplicate(item["text"], other["text"]) for other in dev):
            dest, name = dev, "development"
        elif any(near_duplicate(item["text"], other["text"]) for other in evaluation):
            dest, name = evaluation, "evaluation"
        elif len(evaluation) <= len(dev):
            dest, name = evaluation, "evaluation"
        else:
            dest, name = dev, "development"
        dest.append(item)
        assigned.append({"passage_id": item["passage_id"], "split": name})
    def summary(group):
        return {"passages": len(group), "suppliers": sorted({item["inn"] for item in group}),
                "domains": sorted({item["final_url"].split("/")[2] for item in group})}
    return {"development": summary(dev), "evaluation": summary(evaluation),
            "assignment": assigned, "company_holdout": False,
            "note": "Both splits may contain the same suppliers. This is not evidence of generalization to unseen companies."}


def annotation_rows(passages: list[dict]) -> list[dict]:
    return [{"passage_id": item["passage_id"], "supplier_node_id": item["supplier_node_id"], "inn": item["inn"],
             "source_url": item["final_url"], "russian_text": item["text"], "role_label": "",
             "product_concept_label": "", "entity_link_label": "", "evidence_valid": "", "annotator": "", "notes": ""}
            for item in passages]


def render_corpus(pages, passages, split) -> dict[str, bytes]:
    files = {}
    files["pages.jsonl"] = "".join(json.dumps({key: page.get(key, "") for key in (
        "page_id", "supplier_node_id", "inn", "verification_method", "requested_url", "final_url", "title",
        "retrieval_timestamp_utc", "http_status", "content_sha256", "error", "page_type", "collection_method", "text")},
        ensure_ascii=False, sort_keys=True) + "\n" for page in pages).encode()
    files["passages.jsonl"] = "".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in passages).encode()
    stats = {"pages": len(pages), "pages_with_text": sum(bool(page.get("text")) for page in pages),
             "unique_passages": len(passages), "relevant_passages": sum(item["relevant"] for item in passages),
             "annotation_candidates": len(passages), "suppliers": sorted({page["inn"] for page in pages}),
             "domains": sorted({(page.get("final_url") or "").split("/")[2] for page in pages if page.get("final_url")})}
    files["corpus_statistics.json"] = (json.dumps(stats, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    files["corpus_manifest.json"] = (json.dumps({"gate": 5, "admission": "VERIFIED_COMPANY_WEBSITE_ONLY",
                                                "registry_pages_admitted": False, **stats},
                                               ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=CORPUS_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(annotation_rows(passages))
    files["annotation_template.csv"] = buf.getvalue().encode()
    public_split = {key: split[key] for key in ("development", "evaluation", "company_holdout", "note")}
    public_split["passages"] = split["assignment"]
    files["split_manifest.json"] = (json.dumps(public_split, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    return files


def assert_only_verified(pages, verified_inns: set[str]) -> None:
    offenders = [page["inn"] for page in pages if page["inn"] not in verified_inns]
    if offenders:
        raise ValueError("Corpus page is not from a verified supplier")
